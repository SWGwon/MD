from enum import IntFlag
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .base import (
    ContractModel,
    NonNegative,
    NonNegativeInt,
    Number,
    Positive,
    PositiveInt,
    SegmentID,
    Sha256,
    Text,
    UInt64,
    content_hash,
)
from .config import MeasuredEnergy
from .ids import SourceEventRef
from .manifest import ArtifactRef

SignalState = Literal["signal", "no_signal", "unobserved", "invalid"]
TagState = Literal["true", "false", "unknown"]
ContextState = Literal["complete", "unknown", "truncated"]


class QualityFlag(IntFlag):
    MISSING_CHANNEL = 1 << 0
    NONFINITE = 1 << 1
    NONPOSITIVE_CHARGE = 1 << 2
    ADC_RAIL_PROXY = 1 << 3
    PEAK_AT_EDGE = 1 << 4
    GATE_CLIPPED = 1 << 5
    MAIN_TIMING = 1 << 6
    BASELINE_OUTLIER = 1 << 7
    PILEUP_SUSPECT = 1 << 8
    TIME_INVALID = 1 << 9


QualityMask = Annotated[NonNegativeInt, Field(le=(1 << 10) - 1)]


class ChannelScalars(ContractModel):
    channel: Literal[0, 1, 2, 3]
    status: Literal["valid", "unobserved", "invalid"]
    charge_adc_sample: Number | None
    short_charge_adc_sample: Number | None
    height_adc: Number | None
    baseline_adc: Number | None
    peak_time_ns: Number | None
    qc_mask: QualityMask = 0
    reason: Text | None = None

    @model_validator(mode="after")
    def scalar_status(self) -> Self:
        values = (
            self.charge_adc_sample,
            self.short_charge_adc_sample,
            self.height_adc,
            self.baseline_adc,
            self.peak_time_ns,
        )
        if self.status == "valid" and any(x is None for x in values):
            raise ValueError("valid channel requires all scalar fields")
        if self.status == "unobserved" and any(x is not None for x in values):
            raise ValueError("unobserved channel uses null, not producer placeholder zeros")
        if self.status != "valid" and self.reason is None:
            raise ValueError("missing/invalid scalars require a reason")
        # A rail proxy is still a readable channel, so a large veto pulse can remain valid.
        return self


class SourceRecord(ContractModel):
    source: SourceEventRef
    segment_id: SegmentID
    event_id: UInt64
    board_event_counter: Annotated[NonNegativeInt, Field(le=2**24 - 1)] | None
    run_number: NonNegativeInt | None
    ttt: UInt64
    local_ns: NonNegativeInt
    channel_mask: Annotated[NonNegativeInt, Field(le=65535)]
    record_length_samples: PositiveInt
    channels: tuple[ChannelScalars, ChannelScalars, ChannelScalars, ChannelScalars]

    @model_validator(mode="after")
    def recording_mask(self) -> Self:
        if tuple(c.channel for c in self.channels) != (0, 1, 2, 3):
            raise ValueError("channel order must be ch0, ch1, ch2, ch3")
        for c in self.channels:
            if not self.channel_mask & (1 << c.channel) and c.status != "unobserved":
                raise ValueError("a channel absent from the recording mask must be unobserved")
        return self


class ChannelSignal(ContractModel):
    channel: Literal[2, 3]
    state: SignalState
    threshold_adc: Positive
    reason: Text
    pulse_peak_times_ns: tuple[NonNegative, ...] = ()
    # Pulse times are waveform-local, never silently added to trigger TTT.


class EventFeatures(SourceRecord):
    feature_config_hash: Sha256
    qsum_adc_sample: Number | None
    asymmetry: Number | None
    main_peak_difference_ns: Number | None
    main_quality_mask: QualityMask
    feature_status: Literal["valid", "invalid"]
    invalid_reasons: tuple[Text, ...] = ()
    calibration_id: Text | None = None
    energy: MeasuredEnergy
    veto_signals: tuple[ChannelSignal, ChannelSignal]
    waveform_lookup_id: Text | None = None

    @model_validator(mode="after")
    def feature_validity(self) -> Self:
        if self.calibration_id != self.energy.calibration_id:
            raise ValueError("event calibration_id must match its measured energy reference")
        if tuple(s.channel for s in self.veto_signals) != (2, 3):
            raise ValueError("veto signal order must be ch2, ch3")
        if self.feature_status == "valid" and any(
            x is None for x in (self.qsum_adc_sample, self.asymmetry, self.main_peak_difference_ns)
        ):
            raise ValueError("valid features require finite main observables")
        if self.feature_status == "invalid" and not self.invalid_reasons:
            raise ValueError("invalid features need explicit reasons")
        if self.qsum_adc_sample is not None and self.qsum_adc_sample <= 0:
            if self.asymmetry is not None:
                raise ValueError("non-positive Qsum has no valid asymmetry")
        for signal in self.veto_signals:
            if not self.channel_mask & (1 << signal.channel) and signal.state != "unobserved":
                raise ValueError("missing veto channel cannot be a valid signal/no_signal")
        return self


def observed_or(ch2: SignalState, ch3: SignalState) -> TagState:
    valid = {"signal", "no_signal", "unobserved", "invalid"}
    if ch2 not in valid or ch3 not in valid:
        raise ValueError("unknown channel signal state")
    if "signal" in (ch2, ch3):
        return "true"
    if ch2 == ch3 == "no_signal":
        return "false"
    return "unknown"


class VetoTag(ContractModel):
    source: SourceEventRef
    segment_id: SegmentID
    local_ns: NonNegativeInt
    ch2: ChannelSignal
    ch3: ChannelSignal
    state: TagState
    mode: Literal["recorded_peak_or", "recorded_pulse_or", "legacy_inband_veto"]
    algorithm_version: Text
    veto_config_hash: Sha256
    time_reference: Literal["record_ttt"] = "record_ttt"
    history_scope: Literal["observed_muon_tags"] = "observed_muon_tags"
    context: ContextState = "complete"
    legacy_cache: ArtifactRef | None = None

    @model_validator(mode="after")
    def signal_or(self) -> Self:
        if (self.ch2.channel, self.ch3.channel) != (2, 3):
            raise ValueError("tag channels must be ch2, ch3")
        if self.state != observed_or(self.ch2.state, self.ch3.state):
            raise ValueError("muon tag must obey valid ch2 OR ch3, including unknown")
        if self.mode != "legacy_inband_veto" and self.legacy_cache is not None:
            raise ValueError("legacy in-band tags cannot be injected into recorded OR modes")
        return self


class WaveformLookup(ContractModel):
    source: SourceEventRef
    lookup_id: Text
    status: Literal["available", "missing", "unverified", "mismatch"]
    kind: Literal["raw", "validated_waveform_cache", "root_waveform"]
    artifact: ArtifactRef | None
    record_index: NonNegativeInt | None
    reason: Text
    verification_evidence: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def mapping(self) -> Self:
        expected = "lookup:v1:" + content_hash(
            [
                "waveform-lookup",
                1,
                self.source.source_id,
                self.kind,
                self.artifact.sha256 if self.artifact else None,
                self.record_index,
            ]
        )
        if self.lookup_id != expected:
            raise ValueError("lookup ID is separate from source ID and bound to the artifact row")
        if self.status == "available" and (
            self.artifact is None or self.record_index is None or not self.verification_evidence
        ):
            raise ValueError("available waveform requires provenance-matched artifact and row")
        return self
