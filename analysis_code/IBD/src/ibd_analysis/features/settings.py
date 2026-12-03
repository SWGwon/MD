"""S02 sidecar settings; no change to the shared AnalysisConfig schema."""

from typing import Literal, Self

from pydantic import model_validator

from ibd_analysis.contracts import Capability, DspDefinition
from ibd_analysis.contracts.base import (
    ContractModel,
    NonNegative,
    NonNegativeInt,
    Positive,
    PositiveInt,
    Text,
)


class AcquisitionSettings(ContractModel):
    dsp: DspDefinition = DspDefinition()
    polarity: tuple[Literal["falling", "rising"], ...]
    adc_bits: PositiveInt
    input_range_mvpp: Positive
    sample_period_ns: Literal[2] = 2
    baseline_samples: PositiveInt
    evidence: Text

    @model_validator(mode="after")
    def layout(self) -> Self:
        if len(self.polarity) != 4 or self.adc_bits > 16:
            raise ValueError("four channel polarities and at most 16-bit ADC required")
        return self

    @classmethod
    def from_metadata(cls, *, parameters: dict, strings: dict, hardware: dict):
        expected = {
            "WaveformDspSchema": 3,
            "DspChargeWindowPreNs": 20,
            "DspChargeWindowPostNs": 40,
            "DspChargeWindowSamples": 30,
            "ADCSamplePeriod_ns": 2,
        }
        for key, value in expected.items():
            if parameters.get(key) != value:
                raise ValueError(f"unsupported/missing DSP metadata: {key}")
        for key, value in {
            "DspChargeAnchor": "polarity_corrected_peak",
            "DspShortChargeSemantics": "alias_of_charge",
            "DspPulseTimeSemantics": "polarity_corrected_peak_sample",
        }.items():
            if strings.get(key) != value:
                raise ValueError(f"unsupported/missing DSP semantics: {key}")
        if hardware.get("adc_sample_period_ns") != 2:
            raise ValueError("ADC sample-period metadata mismatch")
        return cls(
            polarity=(hardware["trigger_polarity"],) * 4,
            adc_bits=hardware["adc_bits"],
            input_range_mvpp=hardware["input_range_mvpp"],
            baseline_samples=parameters["DspBaselineSamples"],
            evidence="source embedded schema3 DSP and hardware metadata",
        )


class BaselineBounds(ContractModel):
    channel: Literal[0, 1, 2, 3]
    low_adc: NonNegative
    high_adc: Positive
    reason: Text

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.low_adc >= self.high_adc:
            raise ValueError("baseline bounds require low < high")
        return self


class SignalScope(ContractModel):
    channel: Literal[2, 3]
    segment_id: Text
    start_ns: NonNegativeInt
    stop_ns: NonNegativeInt
    reason: Text

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.start_ns >= self.stop_ns:
            raise ValueError("signal scope requires start < stop; start ≤ time < stop")
        return self


class FeatureSettings(ContractModel):
    baseline_bounds: tuple[BaselineBounds, ...] = ()
    # Empty means the config threshold applies to every recorded point. If a channel
    # appears here, only that channel's listed segment/time intervals are interpreted.
    signal_scopes: tuple[SignalScope, ...] = ()

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len({b.channel for b in self.baseline_bounds}) != len(self.baseline_bounds):
            raise ValueError("duplicate baseline channel")
        return self


SCALAR_LIMITS = {
    "psd": Capability(status="unavailable", reason="schema3 ShortCharge aliases Charge"),
    "baseline_rms": Capability(status="unavailable", reason="scalar contains baseline mean only"),
    "pileup": Capability(status="unavailable", reason="requires waveform pulse validation"),
    "plateau_length": Capability(status="unavailable", reason="rail flag is a scalar proxy only"),
}
