"""Cold reopen, source details and waveform bindings, executed outside Qt."""

from contextlib import closing
from pathlib import Path
from typing import Literal

import numpy as np
import pyarrow.parquet as pq

from ibd_analysis.contracts import (
    AnalysisConfig,
    AnalysisResult,
    ArtifactRef,
    CandidatePair,
    DatasetManifest,
    SourceEventRef,
    VetoTag,
    observed_or,
)
from ibd_analysis.contracts.base import ContractModel, NonNegativeInt
from ibd_analysis.io.cache import stat_signature
from ibd_analysis.io.raw import RawIndex, VerifiedFiles, WaveformProvider
from ibd_analysis.io.root import RootReader
from ibd_analysis.selection.artifacts import PAIR_SCHEMA
from ibd_analysis.selection.inputs import VERSION as SELECTOR_VERSION

from .rows import read_connection
from .spec import RunSpec, input_provenance, make_builder
from .storage import checked_file, inspect, read_json


class WaveformBinding(ContractModel):
    source: SourceEventRef
    artifact: ArtifactRef
    row: NonNegativeInt
    side: Literal[0, 1] | None = None
    waveform_key: str = "waveform"


class WaveformLinks(ContractModel):
    caches: tuple[WaveformBinding, ...] = ()
    raw_indexes: tuple[RawIndex, ...] = ()


def open_result(directory):
    root = Path(directory).resolve()
    if root.name.endswith(".work"):
        state = read_json(root / "state.json")
        raise ValueError(
            f"partial result: {state['state']}; resume checkpoint {root / 'checkpoint.json'}"
        )
    index = inspect(root)
    spec = RunSpec.read_json(root / "job.json")
    if index["key"] != spec.identity():
        raise ValueError("result execution identity mismatch")
    manifest = DatasetManifest.read_json(root / "manifest.json")
    result = AnalysisResult.read_json(root / "result.json")
    result.validate_manifest(manifest)
    if (
        manifest != spec.selected_manifest()
        or result.config != spec.config
        or (AnalysisConfig.read_json(root / "config.json") != result.config)
    ):
        raise ValueError("result manifest/config differs from saved job")
    if read_json(root / "state.json")["state"] != "complete" or result.status not in (
        "preview",
        "complete",
    ):
        raise ValueError("result is not atomically completed")
    if result.candidate_table.path != "candidates.parquet":
        raise ValueError("unsupported candidate artifact path")
    checked_file(root / "candidates.parquet", result.candidate_table.sha256)
    with pq.ParquetFile(root / "candidates.parquet") as data:
        if data.metadata.num_rows != result.candidate_count or not data.schema_arrow.equals(
            PAIR_SCHEMA
        ):
            raise ValueError("candidate count/schema mismatch")
    with closing(read_connection(root / "candidates.sqlite")) as db:
        if db.execute("SELECT count(*) FROM candidates").fetchone()[0] != result.candidate_count:
            raise ValueError("candidate index row count mismatch")
    background = read_json(root / "background.json")
    for summary in result.backgrounds:
        checked_file(root / summary.artifact.path, summary.artifact.sha256)
    notices = []
    verified_sources = VerifiedFiles()
    for source in manifest.files:
        if not Path(source.input_fingerprint.path).is_file():
            notices.append(
                f"source missing for part {source.part}; saved candidates remain readable, "
                "live scalar lookup unavailable"
            )
        else:
            try:
                verified_sources.check(
                    source.input_fingerprint.path, source.input_fingerprint.sha256
                )
            except (ValueError, OSError) as exc:
                notices.append(f"source changed for part {source.part}; saved snapshot only: {exc}")
    checkpoint = read_json(root / "checkpoint.json")
    if len(checkpoint["segments"]) != len(manifest.segments):
        raise ValueError("partial stage checkpoint")
    for stage in checkpoint["segments"]:
        binding = read_json(root / stage["directory"] / "binding.json")
        feature = Path(binding["feature_cache"])
        try:
            inspect(feature, binding["keys"]["features"])
        except (ValueError, OSError) as exc:
            notices.append(
                f"external feature cache unavailable/changed; saved result preserved: {exc}"
            )
    return {
        "directory": str(root),
        "manifest": manifest.model_dump(mode="json"),
        "result": result.model_dump(mode="json"),
        "spec": spec.model_dump(mode="json"),
        "background": background,
        "notices": notices,
        "metadata": index["metadata"],
        "database_signature": stat_signature(root / "candidates.sqlite"),
    }


def event_detail(spec, ref, *, links=None, expected_provenance=None):
    spec = RunSpec.model_validate(spec) if isinstance(spec, dict) else spec
    ref = SourceEventRef.model_validate(ref) if isinstance(ref, dict) else ref
    source = next(s for s in spec.manifest.files if s.file_id == ref.file_id)
    segment = next(
        s
        for s in spec.manifest.segments
        if s.file_id == ref.file_id and s.entry_start <= ref.entry_index < s.entry_stop
    )
    builder = make_builder(spec, source)
    provenance = input_provenance(spec, source, segment, builder)
    if expected_provenance is not None and provenance != expected_provenance:
        raise ValueError("scalar detail dependencies differ from saved analysis")
    reader = RootReader()
    record = reader.read_source(spec.manifest, ref)
    event = builder.build_record(record, spec.config)
    ch2, ch3 = event.veto_signals
    unknown = any(
        i.start_ns <= record.local_ns < i.stop_ns for i in segment.stream_unknown_intervals
    )
    bad = any(i.start_ns <= record.local_ns < i.stop_ns for i in segment.bad_intervals)
    tag = VetoTag(
        source=ref,
        segment_id=segment.segment_id,
        local_ns=record.local_ns,
        ch2=ch2,
        ch3=ch3,
        state=observed_or(ch2.state, ch3.state),
        mode=spec.config.veto.mode,
        algorithm_version=SELECTOR_VERSION,
        veto_config_hash=spec.config.veto.fingerprint(),
        context="unknown" if unknown else "truncated" if bad else "complete",
    )
    if spec.config.waveform is not None:
        from ibd_analysis.io.raw import make_lookup

        waveform = reader.read_waveforms(source, np.array([ref.entry_index]))[0]
        lookup = make_lookup(
            ref,
            "available",
            kind="root_waveform",
            artifact=ArtifactRef(
                path=source.input_fingerprint.path,
                sha256=source.input_fingerprint.sha256,
                format="root",
            ),
            row=ref.entry_index,
            reason="source SHA/tree/entry verified ROOT waveform",
            evidence=("RootReader.read_waveforms",),
        )
        return {
            "event": event.model_dump(mode="json"),
            "tag": tag.model_dump(mode="json"),
            "lookup": lookup.model_dump(mode="json"),
            "waveform": waveform,
        }
    links = WaveformLinks.model_validate(links or {})
    provider = WaveformProvider(
        lambda sid: record if sid == ref.source_id else reader.read_record(spec.manifest, sid),
        (source,),
        builder.acquisition,
        raw_indexes=tuple(i for i in links.raw_indexes if i.source_file_sha256 == ref.file_sha256),
    )
    waveform_error = None
    for binding in links.caches:
        if binding.source == ref:
            try:
                provider.register_cache(
                    binding.artifact,
                    (record,),
                    entries=[binding.row],
                    sides=[binding.side] if binding.side is not None else None,
                    waveform_key=binding.waveform_key,
                    historical_source_sha256=ref.file_sha256,
                )
            except (ValueError, OSError) as exc:
                waveform_error = str(exc)
    lookup = provider.locate(ref.source_id)
    if waveform_error:
        from ibd_analysis.io.raw import make_lookup

        lookup = make_lookup(ref, "mismatch", reason=waveform_error)
    waveform = provider.read(lookup) if lookup.status == "available" else None
    return {
        "event": event.model_dump(mode="json"),
        "tag": tag.model_dump(mode="json"),
        "lookup": lookup.model_dump(mode="json"),
        "waveform": waveform,
    }


def pair_details(directory, pair_id, *, links=None):
    root = Path(directory)
    index = read_json(root / "index.json")
    for name in ("job.json", "result.json", "checkpoint.json", "candidates.sqlite"):
        checked_file(root / name, index["files"][name])
    if links is None and "waveform_links.json" in index["files"]:
        checked_file(root / "waveform_links.json", index["files"]["waveform_links.json"])
        links = read_json(root / "waveform_links.json")
    # Validate mutable on-disk bindings for each cold detail request.
    spec = RunSpec.read_json(root / "job.json")
    result = AnalysisResult.read_json(root / "result.json")
    if spec.config != result.config:
        raise ValueError("detail config is stale")
    with closing(read_connection(root / "candidates.sqlite")) as db:
        row = db.execute("SELECT payload FROM candidates WHERE pair_id=?", (pair_id,)).fetchone()
    if row is None:
        raise LookupError("stable pair ID not present in result")
    pair = CandidatePair.from_json(row[0])
    if pair.config_hash != result.config_hash:
        raise ValueError("candidate detail config mismatch")
    checkpoint = read_json(root / "checkpoint.json")
    bindings = []
    for stage in checkpoint["segments"]:
        name = stage["directory"] + "/binding.json"
        checked_file(root / name, index["files"][name])
        bindings.append(read_json(root / name))
    provenance = next(b["provenance"] for b in bindings if b["segment_id"] == pair.segment_id)
    details = [
        event_detail(spec, ref, links=links, expected_provenance=provenance)
        for ref in (pair.prompt, pair.delayed)
    ]
    for detail, local, energy, state in zip(
        details,
        (pair.prompt_local_ns, pair.delayed_local_ns),
        (pair.prompt_energy, pair.delayed_energy),
        (pair.prompt_tag, pair.delayed_tag),
        strict=True,
    ):
        if (
            detail["event"]["local_ns"] != local
            or detail["event"]["energy"] != energy.model_dump(mode="json")
            or detail["tag"]["state"] != state
        ):
            raise ValueError("recomputed source scalar/tag differs from saved candidate")
    return details


def chart_payload(directory):
    """Only bounded binned/series data goes to Qt; no event thinning for analysis."""
    root = Path(directory)
    background = read_json(root / "background.json")
    table = pq.read_table(root / "candidates.parquet", columns=["dt_ns"], use_threads=False)
    counts, edges = np.histogram(table["dt_ns"].to_numpy() / 1000, bins=80)
    return {
        "dt_x": ((edges[:-1] + edges[1:]) / 2).tolist(),
        "dt_y": counts.tolist(),
        "blocks": background["blocks"],
    }
