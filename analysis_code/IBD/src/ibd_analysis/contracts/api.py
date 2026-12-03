"""Small structural interfaces for S01/S02/S05. No pipeline implementations."""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from .config import AnalysisConfig
from .events import EventFeatures, SourceRecord, VetoTag, WaveformLookup
from .manifest import DatasetManifest, Segment
from .results import CandidatePair

# ROOT column names are preserved; entry_index/local_ns are added by S01.
SCALAR_DTYPES = {
    "entry_index": "int64",
    "local_ns": "int64",
    "EventID": "uint64",
    "SyncTime_TTT": "uint64",
    "ChannelMask": "uint16",
    "RecordLength": "uint32",
    "BoardEventCounter": "uint32",
    **{
        f"{branch}_CH{channel}": "float64"
        for channel in range(4)
        for branch in ("Charge", "ShortCharge", "PulseHeight", "Baseline", "PulseStart_T0")
    },
}
FEATURE_DTYPES = {
    "qsum_adc_sample": "float64",
    "asymmetry": "float64",
    "main_peak_difference_ns": "float64",
    "main_quality_mask": "uint32",
    "signal_ch2": "uint8",
    "signal_ch3": "uint8",
    "energy_value": "float64",
    "energy_status": "uint8",
    "energy_calibration_index": "int32",
}
PULSE_DTYPES = {
    **{
        f"{name}_ch{ch}": "float64"
        for ch in (0, 1)
        for name in ("charge220", "charge40", "psd", "baseline100", "baseline_rms100")
    },
    "charge_adc_sample": "float64",
    "psd_mean": "float64",
    "source_score": "float64",
    "prompt_psd_pass": "bool",
    "delayed_psd_pass": "bool",
}
SIGNAL_CODES = {"no_signal": 0, "signal": 1, "unobserved": 2, "invalid": 3}
ENERGY_STATUS_CODES = {"valid": 0, "invalid": 1, "unavailable": 2, "uncalibrated": 3}


@dataclass(frozen=True)
class ColumnBatch:
    """One contiguous entry range in one segment; arrays are read-only snapshots.

    NaN/Inf raw DSP values are retained here, with invalid status added by S02.
    Batch construction validates layout, not acquisition quality or physics.
    """

    segment: Segment
    entry_start: int
    entry_stop: int
    columns: Mapping[str, NDArray]

    def __post_init__(self) -> None:
        if (
            type(self.entry_start) is not int
            or type(self.entry_stop) is not int
            or not (
                self.segment.entry_start
                <= self.entry_start
                < self.entry_stop
                <= self.segment.entry_stop
            )
        ):
            raise ValueError("batch requires a non-empty contiguous entry range inside one segment")
        if not set(SCALAR_DTYPES).issubset(self.columns):
            raise ValueError("scalar batch is missing mandatory columns")
        feature_columns = set(FEATURE_DTYPES).intersection(self.columns)
        if feature_columns and feature_columns != set(FEATURE_DTYPES):
            raise ValueError("feature batches must include every FEATURE_DTYPES column")
        arrays = {}
        for name, value in self.columns.items():
            if not isinstance(value, np.ndarray) or value.shape != (
                self.entry_stop - self.entry_start,
            ):
                raise ValueError(f"{name}: expected one-dimensional batch length")
            dtype = (SCALAR_DTYPES | FEATURE_DTYPES | PULSE_DTYPES).get(name)
            if dtype is None or value.dtype != np.dtype(dtype):
                raise ValueError(f"{name}: unsupported column or incorrect dtype; expected {dtype}")
            array = value.copy()
            array.setflags(write=False)
            arrays[name] = array
        if not np.array_equal(
            arrays["entry_index"], np.arange(self.entry_start, self.entry_stop, dtype=np.int64)
        ):
            raise ValueError("batch must retain every source entry in order")
        if np.any(arrays["local_ns"] < 0):
            raise ValueError("local_ns must be non-negative; diagnose/split invalid timing in S01")
        for key in ("signal_ch2", "signal_ch3", "energy_status"):
            if key in arrays and np.any(arrays[key] > 3):
                raise ValueError("invalid signal state code")
        if "energy_calibration_index" in arrays and np.any(arrays["energy_calibration_index"] < -1):
            raise ValueError(
                "energy calibration index is -1 or an AnalysisConfig.calibrations index"
            )
        if feature_columns and np.any(
            (arrays["energy_status"] == 0) & ~np.isfinite(arrays["energy_value"])
        ):
            raise ValueError("valid batch energy must be finite")
        object.__setattr__(self, "columns", MappingProxyType(arrays))


class RecordReader(Protocol):
    def iter_batches(
        self,
        manifest: DatasetManifest,
        *,
        segment_ids: Sequence[str] | None = None,
        chunk_entries: int = 100_000,
    ) -> Iterator[ColumnBatch]: ...

    def read_record(self, manifest: DatasetManifest, source_id: str) -> SourceRecord: ...


class FeatureBuilder(Protocol):
    def build_batch(self, batch: ColumnBatch, config: AnalysisConfig) -> ColumnBatch: ...

    def build_record(self, record: SourceRecord, config: AnalysisConfig) -> EventFeatures: ...


class WaveformProvider(Protocol):
    def locate(self, source_id: str) -> WaveformLookup: ...

    def read(self, lookup: WaveformLookup) -> NDArray[np.uint16]:
        """Return ch0..3 x samples, after verification; missing lookup raises LookupError."""
        ...


class CandidateRows(Protocol):
    """S05 view model takes this interface; S06 supplies the actual store/controller."""

    def row_count(self) -> int: ...

    def get_rows(self, offset: int, limit: int) -> Sequence[CandidatePair]: ...

    def find_row(self, pair_id: str) -> int | None: ...


def validate_event_context(event: SourceRecord, segment: Segment) -> None:
    ref = event.source
    if (
        event.segment_id != segment.segment_id
        or ref.file_id != segment.file_id
        or (ref.tree_name, ref.tree_cycle) != (segment.tree_name, segment.tree_cycle)
        or not (segment.entry_start <= ref.entry_index < segment.entry_stop)
    ):
        raise ValueError("source event does not belong to segment")
    if not segment.first_ttt <= event.ttt <= segment.last_ttt or (
        event.local_ns != (event.ttt - segment.first_ttt) * 8
    ):
        raise ValueError("event local_ns must be integer (ttt-first_ttt)*8 within the segment")


def validate_config_for_manifest(config: AnalysisConfig, manifest: DatasetManifest) -> None:
    from ibd_analysis.campaign.models import validate_calibration_context

    manifest.require_analysis_ready()
    validate_calibration_context(config, manifest)
    caps = manifest.capabilities
    if caps.scalar_analysis.status != "available":
        raise ValueError("scalar analysis is unavailable")
    if config.waveform is not None:
        required = {f"Waveform_CH{ch}" for ch in range(4)}
        if any(not required.issubset(f.branches) for f in manifest.files):
            raise ValueError("waveform profile requires ROOT waveforms CH0..3 in every file")
    if config.prompt.unit == "calibrated_MeV" and caps.mev_calibration.status != "available":
        raise ValueError("MeV cuts require a validated, available calibration")
    if config.veto.mode == "recorded_pulse_or" and caps.waveforms.status != "available":
        raise ValueError(
            "RAW pulse mode requires waveforms for the entire selected record population"
        )
    if config.veto.mode == "legacy_inband_veto" and (caps.legacy_inband_tags.status != "available"):
        raise ValueError("legacy mode requires provenance-matched in-band tag coverage")
    if config.prompt.unit != "ADC_sample":
        for seg in manifest.segments:
            refs = [c for c in config.calibrations if seg.segment_id in c.valid_segment_ids]
            units = {c.output_unit for c in refs if c.input_unit == "ADC_sample"}
            if "calibrated_NPE" in units:
                units.update(c.output_unit for c in refs if c.input_unit == "calibrated_NPE")
            if config.prompt.unit not in units:
                raise ValueError("calibration chain does not cover every selected segment")


def validate_tag_config(tag: VetoTag, config: AnalysisConfig) -> None:
    if (
        tag.veto_config_hash != config.veto.fingerprint()
        or tag.mode != config.veto.mode
        or tag.ch2.threshold_adc != config.veto.ch2_threshold_adc
        or tag.ch3.threshold_adc != config.veto.ch3_threshold_adc
    ):
        raise ValueError("veto tag threshold/mode/config provenance mismatch")
