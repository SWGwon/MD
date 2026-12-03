"""Verified ROOT inventory and per-part integer-time manifest construction.

build_manifest follows the S00 public signature. ManifestBuilder exposes optional
hash memoization, progress and diagnostics without extending the shared contracts.
"""

import re
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path

import uproot

from ibd_analysis.contracts import (
    Capabilities,
    Capability,
    DatasetManifest,
    FileFingerprint,
    Segment,
    SourceFile,
    TimeInterval,
    UserSetup,
    WallClockAnchor,
    dataset_content_id,
    file_id,
    segment_id,
)
from ibd_analysis.timebase import TimingScanner

from .cache import FileHashCache, sha256_file, stat_signature, validate_chunk_entries
from .root_metadata import (
    READER_VERSION,
    TIMING_BRANCHES,
    RootInputError,
    latest_tree,
    read_metadata,
    validate_timing_metadata,
)


class ManifestBuildError(ValueError):
    """All inputs were examined; report lists failures and no partial analysis manifest."""

    def __init__(self, report: dict):
        self.report = report
        super().__init__(f"ROOT inventory failed: {report['error_counts']}")


def build_manifest(
    paths: Iterable[str | Path], *, dataset_label: str | None = None
) -> DatasetManifest:
    return ManifestBuilder().build(paths, dataset_label=dataset_label)


class ManifestBuilder:
    def __init__(
        self,
        *,
        chunk_entries: int = 100_000,
        hash_cache: FileHashCache | None = None,
        gap_threshold_ns: int | None = None,
        progress: Callable[[dict], None] | None = None,
    ):
        validate_chunk_entries(chunk_entries)
        self.chunk_entries = chunk_entries
        self.hash_cache = hash_cache
        self.gap_threshold_ns = gap_threshold_ns
        self.progress = progress
        self.report: dict = {}

    def build(
        self,
        paths: Iterable[str | Path],
        *,
        dataset_label: str | None = None,
        parts: dict[str, int] | None = None,
        user_setup: UserSetup | None = None,
        measurement_context=None,
        sidecar_directory=None,
    ) -> DatasetManifest:
        if isinstance(paths, (str, Path)):
            raise TypeError("paths must be an iterable of ROOT paths, not a single string")
        requested = list(paths)
        if parts is not None:
            parts = {str(Path(p).resolve()): number for p, number in parts.items()}
            if set(parts) != {str(Path(p).resolve()) for p in requested}:
                raise ValueError("explicit part mapping must cover exactly the requested files")
            if any(type(v) is not int or v <= 0 for v in parts.values()):
                raise ValueError("explicit parts must be positive integers")
        errors, rows, sources, segments, warnings = [], [], [], [], []
        seen_paths, seen_parts, seen_hashes = {}, {}, {}
        ordered = []
        for raw in requested:
            path = Path(raw).resolve()
            match = re.search(r"(?:^|_)part(\d+)(?:_|\.|$)", path.name, re.IGNORECASE)
            part = parts[str(path)] if parts is not None else (int(match.group(1)) if match else 0)
            if part <= 0:
                errors.append(
                    {
                        "path": str(path),
                        "code": "part_number",
                        "message": "filename needs a positive part number",
                    }
                )
                continue
            ordered.append((part, path))
        for part, path in sorted(ordered):
            row = {"path": str(path), "part": part, "status": "pending"}
            rows.append(row)
            try:
                duplicate = False
                for seen, key, code in (
                    (seen_paths, str(path), "duplicate_path"),
                    (seen_parts, part, "duplicate_part"),
                ):
                    if key in seen:
                        errors.append(
                            {
                                "path": str(path),
                                "code": code,
                                "message": f"also supplied: {seen[key]}",
                            }
                        )
                        duplicate = True
                    else:
                        seen[key] = str(path)
                if duplicate:
                    row["status"] = "error"
                    continue
                if self.hash_cache:
                    sha, before, hash_method = self.hash_cache.fingerprint(path)
                else:
                    before = stat_signature(path)
                    sha, hash_method = sha256_file(path), "full_byte_scan"
                    if stat_signature(path) != before:
                        raise RootInputError("source_changed", "file changed while hashing")
                row.update(sha256=sha, hash_method=hash_method, size_bytes=before["size_bytes"])
                if sha in seen_hashes:
                    raise RootInputError(
                        "duplicate_content", f"same full SHA256 as {seen_hashes[sha]}"
                    )
                seen_hashes[sha] = str(path)
                with uproot.open(path, array_cache=None, object_cache=None) as root:
                    tree, cycles = latest_tree(root)
                    metadata = read_metadata(
                        root,
                        sidecar_directory=(
                            sidecar_directory.get(str(path))
                            if isinstance(sidecar_directory, dict)
                            else sidecar_directory
                        ),
                    )
                    scan = TimingScanner(
                        event_id_bits=tree["EventID"].interpretation.numpy_dtype.itemsize * 8,
                        gap_threshold_ns=self.gap_threshold_ns,
                    )
                    for columns in tree.iterate(
                        TIMING_BRANCHES, step_size=self.chunk_entries, library="np"
                    ):
                        scan.feed(columns)
                    timing = scan.finish()
                    validate_timing_metadata(metadata, timing)
                    strings, run = metadata["strings"], metadata["run_metadata"]
                    metadata["s01_timing"] = timing
                    metadata["s01_reader_version"] = READER_VERSION
                    raw_path = strings.get("ResolvedRawInputPath")
                    metadata["s01_raw_path_exists"] = bool(raw_path and Path(raw_path).is_file())
                    source = SourceFile(
                        input_fingerprint=FileFingerprint(
                            path=str(path),
                            size_bytes=before["size_bytes"],
                            mtime_ns=before["mtime_ns"],
                            verification="full_sha256",
                            sha256=sha,
                        ),
                        file_id=file_id(sha),
                        part=part,
                        run_number=run.get("run_number"),
                        tree_cycle=cycles[-1],
                        available_tree_cycles=cycles,
                        entry_count=int(tree.num_entries),
                        branches=tree.typenames(),
                        producer_revision=strings.get("ExecutableGitCommit"),
                        producer_binary_sha256=strings.get("ExecutableSha256"),
                        config_snapshot=strings.get("RunConfigExact"),
                        embedded_config_sha256=strings.get("RunConfigSha256"),
                        config_hash_verification=metadata["config_hash_verification"],
                        metadata=metadata,
                        resolved_raw_path=raw_path,
                    )
                if stat_signature(path) != before:
                    raise RootInputError(
                        "source_changed", "file changed during metadata/timing scan"
                    )
                row.update(
                    status="verified",
                    entry_count=source.entry_count,
                    tree_cycles=list(cycles),
                    config_hash_verification=source.config_hash_verification,
                    metadata_hash_verification=metadata["metadata_hash_verification"],
                    timing=timing,
                )
                if source.config_hash_verification == "mismatch":
                    raise RootInputError(
                        "config_hash_mismatch", "exact RunConfigExact SHA256 mismatch"
                    )
                if source.config_hash_verification != "verified":
                    warnings.append(
                        f"part{part:02d}: embedded config {source.config_hash_verification}; "
                        "full source SHA verified separately"
                    )
                if timing["ttt_equal"]:
                    warnings.append(
                        f"part{part:02d}: {timing['ttt_equal']} equal TTTs; preserve entry order"
                    )
                if timing["boundaries"]:
                    warnings.append(
                        f"part{part:02d}: {len(timing['boundaries'])} stream boundaries; "
                        "no cross-boundary pairing"
                    )
                new_segments = self._segments(source, sources[-1] if sources else None, timing)
                sources.append(source)
                segments.extend(new_segments)
            except Exception as error:
                row["status"] = "error"
                code = (
                    error.code
                    if isinstance(error, RootInputError)
                    else "read_or_validation_failure"
                )
                errors.append({"path": str(path), "code": code, "message": str(error)})
            finally:
                if self.progress:
                    self.progress(dict(row))
        if not requested:
            errors.append({"path": None, "code": "no_inputs", "message": "no ROOT files supplied"})
        self.report = {
            "reader_version": READER_VERSION,
            "requested_files": len(requested),
            "verified_files": len(sources),
            "files": rows,
            "errors": errors,
            "error_counts": dict(Counter(e["code"] for e in errors)),
            "warnings": warnings,
        }
        if errors:
            self.report["status"] = "failed"
            raise ManifestBuildError(self.report)
        missing = [
            (a.part + 1, b.part - 1) for a, b in zip(sources, sources[1:]) if b.part > a.part + 1
        ]
        if missing:
            warnings.append(f"not supplied between selected part endpoints: {missing}")
        files = tuple(sources)
        self.report.update(
            status="complete",
            missing_part_ranges=missing,
            total_entries=sum(f.entry_count for f in files),
            total_bytes=sum(f.input_fingerprint.size_bytes for f in files),
            segments=len(segments),
            elapsed_ns=sum(s.elapsed_ns for s in segments),
            boundary_ttt_decreases=sum(
                b.metadata["s01_timing"]["first_ttt"] < a.metadata["s01_timing"]["last_ttt"]
                for a, b in zip(files, files[1:])
            ),
            interpart_wall_gaps_s=[
                s.gap_before_wall_s for s in segments if s.boundary_reason == "part_restart"
            ],
        )
        raw_exists = sum(f.metadata["s01_raw_path_exists"] for f in files)
        caps = Capabilities(
            waveforms=Capability(
                status="unknown" if raw_exists else "unavailable",
                reason=f"{raw_exists}/{len(files)} RAW paths exist; "
                "waveform mapping/content not verified by ingestion",
            )
        )
        if measurement_context is not None:
            from ibd_analysis.campaign.models import CONTEXT_KEY, MeasurementContext

            context = MeasurementContext.model_validate(measurement_context)
            if user_setup is not None and user_setup != context.detector.user_setup():
                raise ValueError("explicit setup conflicts with campaign context")
            user_setup = context.detector.user_setup()
            files = tuple(
                f.validated_replace(
                    metadata={
                        **f.metadata,
                        CONTEXT_KEY: context.model_dump(mode="json"),
                    }
                )
                for f in files
            )
        manifest = DatasetManifest(
            dataset_id=dataset_label if dataset_label is not None else dataset_content_id(files),
            kind="observed",
            files=files,
            segments=tuple(segments),
            capabilities=caps,
            user_setup=user_setup
            or UserSetup(
                provenance="unknown",
                gd_concentration_percent=None,
                hdpe_mm=None,
                lead_mm=None,
                veto_placement="unknown",
                evidence=("No explicit detector configuration supplied during ingestion",),
            ),
            warnings=tuple(warnings),
        )
        manifest.require_analysis_ready()
        return manifest

    @staticmethod
    def _segments(source: SourceFile, previous: SourceFile | None, timing: dict) -> list[Segment]:
        result = []
        run = source.metadata["run_metadata"]
        start = run.get("acquisition_start_unix_time")
        gap = None
        if previous and start is not None:
            end = previous.metadata["run_metadata"].get("acquisition_end_unix_time")
            if end is not None:
                if start < end:
                    raise RootInputError(
                        "wall_clock_overlap", "part metadata acquisition ranges overlap"
                    )
                gap = float(start - end)
        for index, span in enumerate(timing["spans"]):
            elapsed = (span["last_ttt"] - span["first_ttt"]) * 8
            reason = (
                span["boundary_reason"]
                if index
                else ("part_restart" if previous else "dataset_start")
            )
            anchor = (
                WallClockAnchor(
                    unix_s=start,
                    source="RunMetadata acquisition_start_unix_time; first record correspondence "
                    "is coarse (1 s), not synchronized trigger time",
                )
                if index == 0 and start is not None
                else None
            )
            result.append(
                Segment(
                    segment_id=segment_id(
                        source.input_fingerprint.sha256,
                        source.tree_name,
                        source.tree_cycle,
                        span["entry_start"],
                        span["entry_stop"],
                    ),
                    file_sha256=source.input_fingerprint.sha256,
                    file_id=source.file_id,
                    tree_name=source.tree_name,
                    tree_cycle=source.tree_cycle,
                    entry_start=span["entry_start"],
                    entry_stop=span["entry_stop"],
                    first_ttt=span["first_ttt"],
                    last_ttt=span["last_ttt"],
                    elapsed_ns=elapsed,
                    boundary_reason=reason,
                    wall_clock_anchor=anchor,
                    gap_before_wall_s=gap if index == 0 else None,
                    good_intervals=(
                        TimeInterval(
                            start_ns=0,
                            stop_ns=elapsed,
                            reason="continuous observed record stream; DAQ live time unmeasured",
                        ),
                    )
                    if elapsed
                    else (),
                )
            )
        return result
