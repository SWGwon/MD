from typing import Literal, Self

from pydantic import JsonValue, model_validator

from .base import (
    ContractModel,
    FileID,
    NonNegative,
    NonNegativeInt,
    PositiveInt,
    SegmentID,
    Sha256,
    Text,
    UInt64,
    content_hash,
)
from .capabilities import Capabilities, Capability
from .config import DspDefinition
from .ids import file_id, segment_id


class ArtifactRef(ContractModel):
    path: Text
    sha256: Sha256
    format: Literal["json", "parquet", "npz", "raw", "root", "other"]
    rows: NonNegativeInt | None = None


class FileFingerprint(ContractModel):
    path: Text
    size_bytes: NonNegativeInt
    mtime_ns: NonNegativeInt | None = None
    verification: Literal["full_sha256", "metadata_only"]
    sha256: Sha256 | None = None

    @model_validator(mode="after")
    def hash_status(self) -> Self:
        if (self.verification == "full_sha256") != (self.sha256 is not None):
            raise ValueError("metadata preview is not a verified full-file fingerprint")
        return self


class SourceFile(ContractModel):
    input_fingerprint: FileFingerprint
    file_id: FileID | None
    part: PositiveInt
    run_number: NonNegativeInt | None = None
    tree_name: Text = "phys_tree"
    tree_cycle: PositiveInt
    available_tree_cycles: tuple[PositiveInt, ...]
    entry_count: PositiveInt
    branches: dict[str, Text]
    dsp: DspDefinition = DspDefinition()
    producer_revision: Text | None = None
    producer_binary_sha256: Sha256 | None = None
    config_snapshot: str | None = None
    embedded_config_sha256: Sha256 | None = None
    config_hash_verification: Literal["verified", "mismatch", "unverified", "absent"] = "unverified"
    metadata: dict[str, JsonValue] = {}
    resolved_raw_path: Text | None = None
    waveform_indexes: tuple[ArtifactRef, ...] = ()
    legacy_tag_indexes: tuple[ArtifactRef, ...] = ()

    @model_validator(mode="after")
    def input_identity(self) -> Self:
        sha = self.input_fingerprint.sha256
        expected = file_id(sha) if sha else None
        if self.file_id != expected:
            raise ValueError("file_id requires the verified full-file hash")
        if ";" in self.tree_name:
            raise ValueError("tree cycle must be a separate integer")
        if not self.available_tree_cycles or self.tree_cycle != max(self.available_tree_cycles):
            raise ValueError("only the latest tree cycle is an analysis input")
        if len(set(self.available_tree_cycles)) != len(self.available_tree_cycles):
            raise ValueError("duplicate tree cycle")
        if self.config_hash_verification in ("verified", "mismatch"):
            if self.config_snapshot is None or self.embedded_config_sha256 is None:
                raise ValueError("config verification requires exact snapshot and embedded digest")
            import hashlib

            matches = hashlib.sha256(self.config_snapshot.encode()).hexdigest() == (
                self.embedded_config_sha256
            )
            if matches != (self.config_hash_verification == "verified"):
                raise ValueError("embedded config hash verification contradicts exact snapshot")
        return self


class TimeInterval(ContractModel):
    start_ns: NonNegativeInt
    stop_ns: NonNegativeInt
    reason: Text

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.stop_ns <= self.start_ns:
            raise ValueError("time interval must be non-empty: start_ns ≤ time_ns < stop_ns")
        return self


class WallClockAnchor(ContractModel):
    unix_s: NonNegativeInt
    precision_ns: PositiveInt = 1_000_000_000
    local_ns: NonNegativeInt = 0
    timezone: Literal["Asia/Seoul"] = "Asia/Seoul"
    source: Text


class Segment(ContractModel):
    segment_id: SegmentID
    file_sha256: Sha256
    file_id: FileID
    tree_name: Text = "phys_tree"
    tree_cycle: PositiveInt
    entry_start: NonNegativeInt
    entry_stop: PositiveInt
    first_ttt: UInt64
    last_ttt: UInt64
    ttt_tick_ns: Literal[8] = 8
    observable_resolution_ns: Literal[16] = 16
    elapsed_ns: NonNegativeInt
    boundary_reason: Literal["dataset_start", "part_restart", "time_reset", "stream_gap"]
    wall_clock_anchor: WallClockAnchor | None = None
    gap_before_wall_s: NonNegative | None = None
    good_intervals: tuple[TimeInterval, ...] = ()
    bad_intervals: tuple[TimeInterval, ...] = ()
    stream_unknown_intervals: tuple[TimeInterval, ...] = ()
    daq_live_time: Capability = Capability(status="unknown", reason="not measured")
    daq_live_time_s: NonNegative | None = None

    @model_validator(mode="after")
    def coherent_segment(self) -> Self:
        if self.file_id != file_id(self.file_sha256):
            raise ValueError("segment file ID mismatch")
        if self.segment_id != segment_id(
            self.file_sha256, self.tree_name, self.tree_cycle, self.entry_start, self.entry_stop
        ):
            raise ValueError("segment ID mismatch")
        if (
            self.last_ttt < self.first_ttt
            or self.elapsed_ns != (self.last_ttt - self.first_ttt) * 8
        ):
            raise ValueError("segment elapsed_ns must be integer (last_ttt-first_ttt)*8")
        for intervals in (self.good_intervals, self.bad_intervals, self.stream_unknown_intervals):
            previous_stop = 0
            for interval in intervals:
                if interval.start_ns < previous_stop or interval.stop_ns > self.elapsed_ns:
                    raise ValueError(
                        "intervals must be sorted, disjoint and inside the segment span"
                    )
                previous_stop = interval.stop_ns
        for good in self.good_intervals:
            for bad in self.bad_intervals + self.stream_unknown_intervals:
                if max(good.start_ns, bad.start_ns) < min(good.stop_ns, bad.stop_ns):
                    raise ValueError("good intervals cannot overlap excluded or unknown intervals")
        if (self.daq_live_time.status == "available") != (self.daq_live_time_s is not None):
            raise ValueError("DAQ live time needs measured capability; unknown is null")
        if self.daq_live_time_s is not None and self.daq_live_time_s > self.elapsed_ns / 1e9:
            raise ValueError("DAQ live time cannot exceed elapsed observed span")
        return self


class UserSetup(ContractModel):
    provenance: Literal["user_reported", "synthetic", "unknown"]
    gd_concentration_percent: NonNegative | None = 0.1
    gd_concentration_basis: Literal["unknown", "mass", "volume"] = "unknown"
    hdpe_mm: NonNegative | None = 100
    lead_mm: NonNegative | None = 50
    fill_litres: NonNegative | None = None
    veto_placement: Text = "side by side behind shielding; surveyed dimensions unknown"
    channel_side_mapping: Text | None = None
    evidence: tuple[Text, ...]


class SimulationReference(ContractModel):
    artifacts: tuple[ArtifactRef, ...]
    gd_mass_fraction: NonNegative = 0.00499250
    full_fill_litres: NonNegative = 28.964242428
    veto_geometry_present: Literal[False] = False
    neutron_enabled: Literal[False] = False
    differences: tuple[Text, ...]


class DatasetManifest(ContractModel):
    dataset_id: Text
    kind: Literal["observed", "synthetic"]
    files: tuple[SourceFile, ...]
    segments: tuple[Segment, ...]
    capabilities: Capabilities = Capabilities()
    user_setup: UserSetup
    simulation_reference: SimulationReference | None = None
    warnings: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def references(self) -> Self:
        from ibd_analysis.campaign.models import manifest_context

        manifest_context(self)
        if not self.files:
            raise ValueError("manifest requires at least one input")
        for values, label in (
            ([f.input_fingerprint.path for f in self.files], "path"),
            ([f.part for f in self.files], "part"),
            ([f.file_id for f in self.files if f.file_id], "file hash"),
            ([s.segment_id for s in self.segments], "segment"),
        ):
            if len(set(values)) != len(values):
                raise ValueError(f"duplicate {label} in manifest")
        if [f.part for f in self.files] != sorted(f.part for f in self.files):
            raise ValueError("manifest inputs must use numeric part order")
        files = {f.file_id: f for f in self.files if f.file_id}
        ranges: dict[str, list[tuple[int, int]]] = {}
        for seg in self.segments:
            f = files.get(seg.file_id)
            if f is None or (seg.tree_name, seg.tree_cycle) != (f.tree_name, f.tree_cycle):
                raise ValueError("segment must reference a verified manifest file/tree")
            if seg.entry_stop > f.entry_count:
                raise ValueError("segment entry range exceeds input tree")
            existing = ranges.setdefault(seg.file_id, [])
            if any(max(a, seg.entry_start) < min(b, seg.entry_stop) for a, b in existing):
                raise ValueError("overlapping segment entry ranges")
            existing.append((seg.entry_start, seg.entry_stop))
        return self

    def require_analysis_ready(self) -> None:
        """Structural readiness only: this does not re-read or verify source bytes."""
        if any(f.file_id is None or f.config_hash_verification == "mismatch" for f in self.files):
            raise ValueError("analysis needs full hashes and no embedded config mismatch")
        for source in self.files:
            segments = sorted(
                (s for s in self.segments if s.file_id == source.file_id),
                key=lambda s: s.entry_start,
            )
            cursor = 0
            for segment in segments:
                if segment.entry_start != cursor:
                    raise ValueError("segments must cover every source record before main cuts")
                cursor = segment.entry_stop
            if cursor != source.entry_count:
                raise ValueError("segments must cover every source record before main cuts")


Manifest = DatasetManifest


def dataset_content_id(files: tuple[SourceFile, ...]) -> str:
    if any(f.file_id is None for f in files):
        raise ValueError("dataset content ID requires verified source hashes")
    return "dataset:v1:" + content_hash([[f.file_id, f.tree_name, f.tree_cycle] for f in files])
