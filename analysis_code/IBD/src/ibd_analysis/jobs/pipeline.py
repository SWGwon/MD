"""One shared, durable pipeline for CLI and GUI worker processes."""

import fcntl
import os
import resource
import shutil
import time
from pathlib import Path

import pyarrow.parquet as pq

from ibd_analysis.background import summarize
from ibd_analysis.background.core import SegmentBackground
from ibd_analysis.background.models import VERSION as BACKGROUND_VERSION
from ibd_analysis.contracts import (
    AnalysisResult,
    ArtifactRef,
    BackgroundSummary,
    Capability,
    CutflowRow,
    ExposureSummary,
    content_hash,
)
from ibd_analysis.features.provenance import FEATURE_VERSION
from ibd_analysis.io.cache import ScalarCache, atomic_json, sha256_file
from ibd_analysis.io.raw import VerifiedFiles
from ibd_analysis.io.root import RootReader
from ibd_analysis.selection.artifacts import PAIR_SCHEMA
from ibd_analysis.selection.inputs import VERSION as SELECTOR_VERSION

from .rows import build_index
from .spec import VERSION, RunSpec, input_provenance, make_builder, stage_keys
from .stages import background_stage, features_stage, read_records, selection_stage
from .storage import inspect, read_json, seal, sync_directory, transaction


class Cancelled(Exception):
    pass


def work_path(output):
    output = Path(output).resolve()
    return output.with_name(output.name + ".work")


def run_pipeline(spec: RunSpec, output, *, resume=False, cancel=None, progress=None):
    output = Path(output).resolve()
    work = work_path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    completed, total = 0, len(spec.selected_manifest().segments)
    checkpoint = {"execution_id": spec.identity(), "segments": [], "attempts": []}
    state = {}

    def check():
        if cancel is not None and cancel.is_set():
            raise Cancelled("cancel requested; only sealed stages are reusable")

    def emit(stage, *, message="", status="running"):
        nonlocal state
        state = {
            "state": status,
            "stage": stage,
            "completed": completed,
            "total": total,
            "config_hash": spec.config.fingerprint(),
            "execution_id": spec.identity(),
            "message": message,
            "output_path": str(output),
            "checkpoint_path": str(work / "checkpoint.json"),
            "worker_pid": os.getpid(),
        }
        atomic_json(work / "state.json", state)
        if progress:
            progress(dict(state))

    # flock is released by the OS even after a killed worker. Never steal an active job.
    with (output.parent / ("." + output.name + ".lock")).open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if output.exists():
            raise FileExistsError(f"completed output already exists: {output}")
        if resume:
            saved = RunSpec.read_json(work / "job.json")
            if saved.identity() != spec.identity():
                raise ValueError(
                    "stale checkpoint: dataset/config/feature/calibration/algorithm changed"
                )
            checkpoint = read_json(work / "checkpoint.json")
            if checkpoint["execution_id"] != spec.identity():
                raise ValueError("checkpoint execution ID mismatch")
        else:
            work.mkdir(exist_ok=False)
            atomic_json(work / "job.json", spec.model_dump(mode="json"))
            atomic_json(work / "checkpoint.json", checkpoint)
        try:
            emit("validation", message="validating source, settings and algorithm snapshots")
            spec.validate_runtime()
            check()
            files = VerifiedFiles()
            reader = RootReader(cache=ScalarCache(spec.scalar_cache) if spec.scalar_cache else None)
            manifest = spec.selected_manifest()
            sources = {f.file_id: f for f in manifest.files}
            cached = []
            for number, segment in enumerate(manifest.segments):
                check()
                source = sources[segment.file_id]
                emit("source", message=f"part {source.part}: verifying ROOT content SHA256")
                files.check(source.input_fingerprint.path, segment.file_sha256)
                builder = make_builder(spec, source)
                provenance = input_provenance(spec, source, segment, builder)
                keys = stage_keys(spec, provenance)
                directories = {
                    stage: Path(spec.cache_directory) / stage / key for stage, key in keys.items()
                }
                # Inspect a supplied existing scalar cache even when feature reuse skips decoding.
                if reader.cache is not None and reader.cache.has(source, segment):
                    reader.cache.inspect(source, segment)
                tick = time.monotonic()
                emit("features", message=f"part {source.part}: read / feature preparation")
                features_stage(
                    spec,
                    source,
                    segment,
                    builder,
                    provenance,
                    directories["features"],
                    keys["features"],
                    reader,
                    check,
                    emit,
                )
                check()
                records = read_records(directories["features"] / "records.parquet", segment)
                emit(
                    "selection",
                    message=f"part {source.part}: S03 ordered pairing / veto / multiplicity",
                )
                sel = selection_stage(
                    spec,
                    segment,
                    records,
                    provenance,
                    directories["selection"],
                    keys["selection"],
                    check,
                )
                check()
                emit(
                    "background",
                    message=f"part {source.part}: S04 shifts / reverse / observed-muon controls",
                )
                bg = background_stage(
                    spec,
                    segment,
                    records,
                    provenance,
                    directories["background"],
                    keys["background"],
                    check,
                )
                if (
                    sel["metadata"]["candidate_count"]
                    != bg["metadata"]["summary"]["full_s03_forward_count"]
                ):
                    raise ValueError("S03 forward and S04 full forward disagree")
                del records
                check()
                bound = {
                    "segment_id": segment.segment_id,
                    "part": source.part,
                    "keys": keys,
                    "provenance": provenance,
                    "feature_cache": str(directories["features"].resolve()),
                }
                target = work / "segments" / f"{number:03d}"
                if target.exists():
                    stored = inspect(target, content_hash(bound))
                else:
                    with transaction(target) as temp:
                        for name in ("selection", "background"):
                            shutil.copytree(directories[name], temp / name)
                        atomic_json(temp / "binding.json", bound)
                        stored = seal(temp, key=content_hash(bound), metadata=bound)
                cached.append(
                    {
                        "directory": str(target.relative_to(work)),
                        "key": stored["key"],
                        "seconds_this_attempt": time.monotonic() - tick,
                    }
                )
                completed += 1
                checkpoint["segments"] = cached.copy()
                atomic_json(work / "checkpoint.json", checkpoint)
                emit(
                    "checkpoint",
                    message=f"part {source.part}: sealed; {completed}/{total} segments",
                )
                check()

            emit("summary", message="S04 joint block bootstrap; assembling saved candidate index")
            segment_results, flows, provenance = [], {}, []
            parquet = work / "candidates.parquet"
            with pq.ParquetWriter(parquet, PAIR_SCHEMA, compression="zstd") as writer:
                for item in cached:
                    check()
                    directory = work / item["directory"]
                    report = read_json(directory / "background/controls/segment.json")
                    segment_results.append(
                        SegmentBackground(
                            report["summary"],
                            ExposureSummary.model_validate(report["exposure"]),
                            report["blocks"],
                            {},
                        )
                    )
                    selection = read_json(directory / "selection/selection.json")
                    for row in selection["cutflow"]:
                        key = row["stage"]
                        if key not in flows:
                            flows[key] = row.copy()
                        else:
                            for field in ("entered", "passed", "rejected", "unknown"):
                                flows[key][field] += row[field]
                    provenance.append(read_json(directory / "binding.json"))
                    with pq.ParquetFile(directory / "selection/candidates.parquet") as source:
                        for batch in source.iter_batches(batch_size=4096, use_threads=False):
                            writer.write_batch(batch)
            bg = summarize(
                segment_results,
                spec.config,
                spec.background,
                provenance={
                    "run_execution_id": spec.identity(),
                    "manifest_hash": manifest.fingerprint(),
                    "segments": provenance,
                    "code": spec.code,
                },
            )
            atomic_json(work / "background.json", bg)
            check()
            database = work / "candidates.sqlite"
            database.unlink(missing_ok=True)  # only this job's uncommitted index, safe on resume
            count = build_index(
                parquet, database, {f.file_id: f.part for f in manifest.files}, check
            )
            bg_ref = ArtifactRef(
                path="background.json", sha256=sha256_file(work / "background.json"), format="json"
            )
            synthetic = manifest.kind == "synthetic"
            capabilities = manifest.capabilities
            if spec.waveform_links:
                from .access import WaveformLinks, event_detail

                links = WaveformLinks.read_json(spec.waveform_links.path)
                atomic_json(work / "waveform_links.json", links.model_dump(mode="json"))
                verified = []
                selected_files = {f.file_id for f in manifest.files}
                # A bounded set of supplied cache bindings; no waveform duplication.
                if len(links.caches) > 4096:
                    raise ValueError("at most 4096 explicit waveform cache bindings per run")
                for binding in links.caches:
                    check()
                    if binding.source.file_id in selected_files:
                        card = event_detail(
                            spec, binding.source, links=links.model_dump(mode="json")
                        )
                        verified.append(card["lookup"])
                atomic_json(work / "waveform_verification.json", {"lookups": verified})
                if any(v["status"] == "available" for v in verified):
                    capabilities = capabilities.validated_replace(
                        waveforms=Capability(
                            status="partial",
                            reason=(
                                "bounded cache bindings verified; per-event availability required"
                            ),
                            evidence=("waveform_verification.json",),
                        )
                    )
            if spec.config.waveform is not None:
                capabilities = capabilities.validated_replace(
                    waveforms=Capability(
                        status="available",
                        reason="ROOT CH0..3 waveforms verified for every selected record",
                    ),
                    psd=Capability(
                        status="available",
                        reason="Q40/Q220 recomputed from verified waveforms; "
                        "source selection is empirical",
                    ),
                )
            warnings = tuple(bg["unvalidated_reasons"]) + (
                (
                    "Waveform PSD available; source score is not IBD probability"
                    if spec.config.waveform
                    else "PSD unavailable"
                )
                + "; DAQ live time unknown; complete muon history unavailable",
                "Thresholds are explicit exploratory settings; physics efficiency is unvalidated",
                "Candidate table contains accepted S03 forward pairs; "
                "S04 matched forward may differ at block boundaries",
            )
            result = AnalysisResult(
                result_kind="synthetic_fixture" if synthetic else "exploratory_candidates",
                result_label="synthetic development fixture"
                if synthetic
                else "prompt–delayed 후보",
                status="preview" if spec.mode == "preview" else "complete",
                manifest_hash=manifest.fingerprint(),
                config_hash=spec.config.fingerprint(),
                config=spec.config,
                code_revision=content_hash(spec.code),
                algorithm_versions={
                    "jobs": VERSION,
                    "features": FEATURE_VERSION,
                    "selection": SELECTOR_VERSION,
                    "background": BACKGROUND_VERSION,
                },
                candidate_count=count,
                candidate_table=ArtifactRef(
                    path="candidates.parquet",
                    sha256=sha256_file(parquet),
                    format="parquet",
                    rows=count,
                ),
                cutflow=tuple(CutflowRow.model_validate(r) for r in flows.values()),
                exposure=ExposureSummary.model_validate(bg["exposure"]),
                backgrounds=tuple(
                    BackgroundSummary.model_validate(b).validated_replace(artifact=bg_ref)
                    for b in bg["backgrounds"]
                ),
                capabilities=capabilities,
                warnings=warnings,
                completed_stages=("source", "features", "selection", "background", "summary"),
                calibration_artifacts=tuple(
                    ArtifactRef(
                        path=str((Path(spec.calibration_base) / c.artifact_path).resolve()),
                        sha256=c.artifact_sha256,
                        format="json",
                    )
                    for c in spec.config.calibrations
                ),
            )
            result.validate_manifest(manifest)
            atomic_json(work / "manifest.json", manifest.model_dump(mode="json"))
            atomic_json(work / "config.json", spec.config.model_dump(mode="json"))
            atomic_json(work / "result.json", result.model_dump(mode="json"))
            benchmark = {
                "seconds": time.monotonic() - started,
                "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
                "worker_pid": os.getpid(),
                "resumed": resume,
                "segments": cached,
                "parts": list(spec.parts),
                "source_records": sum(s.entry_stop - s.entry_start for s in manifest.segments),
            }
            checkpoint["attempts"].append(benchmark)
            atomic_json(work / "checkpoint.json", checkpoint)
            atomic_json(work / "benchmark.json", benchmark)
            check()
            emit("finalizing", message="all stages complete; atomic result publication")
            # The result is visible at output only after the directory rename.
            final_state = dict(state, state="complete", stage="complete", checkpoint_path=None)
            atomic_json(work / "state.json", final_state)
            seal(
                work,
                key=spec.identity(),
                metadata={
                    "kind": "analysis_result",
                    "mode": spec.mode,
                    "full_dataset": set(spec.parts) == {f.part for f in spec.manifest.files},
                },
            )
            check()
            os.rename(work, output)
            sync_directory(output.parent)
            if progress:
                progress(final_state)
            return final_state
        except BaseException as exc:
            if work.exists():
                checkpoint["attempts"].append(
                    {
                        "seconds": time.monotonic() - started,
                        "state": "cancelled" if isinstance(exc, Cancelled) else "failed",
                        "error": str(exc),
                    }
                )
                atomic_json(work / "checkpoint.json", checkpoint)
                (work / "index.json").unlink(missing_ok=True)
                (work / "result.json").unlink(missing_ok=True)
                emit(
                    state.get("stage", "failure"),
                    message=str(exc),
                    status="cancelled" if isinstance(exc, Cancelled) else "failed",
                )
            if isinstance(exc, Cancelled):
                return state
            raise
