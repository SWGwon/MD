from typing import Literal, Self

from pydantic import model_serializer, model_validator

from .base import (
    ContractModel,
    EnergyUnit,
    NonNegative,
    NonNegativeInt,
    Number,
    Positive,
    Sha256,
    Text,
)
from .pulse import PsdSelection, WaveformAnalysis


class DspDefinition(ContractModel):
    waveform_dsp_schema: Literal[3] = 3
    charge_unit: Literal["ADC_sample"] = "ADC_sample"
    charge_semantics: Literal["signed_peak_gate"] = "signed_peak_gate"
    gate_start_ns: Literal[-20] = -20
    gate_stop_ns: Literal[40] = 40
    sample_period_ns: Literal[2] = 2
    short_charge_semantics: Literal["alias_of_charge"] = "alias_of_charge"
    pulse_start_semantics: Literal["polarity_corrected_peak_time"] = "polarity_corrected_peak_time"


class EnergyWindow(ContractModel):
    unit: EnergyUnit = "ADC_sample"
    low: NonNegative
    high: Positive

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.low >= self.high:
            raise ValueError("energy window requires low < high; selection: low ≤ energy < high")
        return self


class CalibrationRef(ContractModel):
    calibration_id: Text
    artifact_path: Text
    artifact_sha256: Sha256
    input_unit: Literal["ADC_sample", "calibrated_NPE"] = "ADC_sample"
    output_unit: Literal["nominal_NPE", "calibrated_NPE", "calibrated_MeV"]
    status: Literal["nominal_assumption", "validated"]
    channels: tuple[Literal[0, 1], ...] = (0, 1)
    valid_segment_ids: tuple[Text, ...]
    dsp: DspDefinition = DspDefinition()
    evidence: Text
    # Full fit, HV/gain, ADC convention and uncertainty stay in the fingerprinted artifact (S02).

    @model_validator(mode="after")
    def supported(self) -> Self:
        if self.channels != (0, 1) or not self.valid_segment_ids:
            raise ValueError(
                "calibration needs both main channels and explicit segment applicability"
            )
        if (self.output_unit == "nominal_NPE") != (self.status == "nominal_assumption"):
            raise ValueError(
                "nominal NPE assumption and validated calibration must remain distinct"
            )
        if self.input_unit == "calibrated_NPE" and self.output_unit != "calibrated_MeV":
            raise ValueError("supported chain is ADC -> calibrated NPE -> MeV")
        return self


class VetoConfig(ContractModel):
    mode: Literal["recorded_peak_or", "recorded_pulse_or", "legacy_inband_veto"] = (
        "recorded_peak_or"
    )
    logic: Literal["OR"] = "OR"
    ch2_threshold_adc: Positive
    ch3_threshold_adc: Positive
    threshold_unit: Literal["ADC"] = "ADC"
    threshold_comparison: Literal[">="] = ">="
    threshold_basis: Text
    pre_ns: NonNegativeInt = 0
    post_ns: NonNegativeInt = 0
    time_reference: Literal["record_ttt"] = "record_ttt"
    reject_same_record: Literal[True] = True
    unknown_policy: Literal["exclude"] = "exclude"
    history_population: Literal["all_source_records_before_main_cuts"] = (
        "all_source_records_before_main_cuts"
    )
    inband_half_width_ns: NonNegativeInt | None = None
    inband_reference: Literal["mean_main_global_peak"] | None = None
    legacy_algorithm: Literal["legacy_coincident_veto_20260909"] | None = None

    @model_validator(mode="after")
    def mode_policy(self) -> Self:
        if self.mode == "legacy_inband_veto":
            if (
                self.inband_half_width_ns != 100
                or self.inband_reference != "mean_main_global_peak"
                or self.legacy_algorithm != "legacy_coincident_veto_20260909"
                or self.ch2_threshold_adc != self.ch3_threshold_adc
                or self.ch2_threshold_adc not in (30, 123)
            ):
                raise ValueError(
                    "legacy bool cache requires matching 30/123 ADC and inclusive ±100 ns"
                )
        elif any(
            v is not None
            for v in (self.inband_half_width_ns, self.inband_reference, self.legacy_algorithm)
        ):
            raise ValueError("recorded OR modes have no implicit main in-band timing gate")
        return self


class QualityConfig(ContractModel):
    reject_main_rail_proxy: bool = True
    rail_margin_adc: NonNegative = 1
    reject_gate_clipping: bool = True
    require_positive_main_charge: bool = True
    main_min_height_adc: tuple[NonNegative, NonNegative] | None = None
    max_main_peak_difference_ns: NonNegative | None = None
    max_abs_asymmetry: Positive | None = None
    # None means that optional cut is disabled, not already applied by the producer.


class MultiplicityConfig(ContractModel):
    population: Literal["all_source_records", "main_like"] = "main_like"
    main_like_window: EnergyWindow | None
    before_prompt_ns: NonNegativeInt
    after_delayed_ns: NonNegativeInt
    max_extra_events: NonNegativeInt = 0
    shared_event_policy: Literal["reject", "allow"] = "reject"

    @model_validator(mode="after")
    def population_definition(self) -> Self:
        if (self.population == "main_like") != (self.main_like_window is not None):
            raise ValueError(
                "main_like needs an explicit energy population; all_source_records does not"
            )
        return self


class AnalysisConfig(ContractModel):
    profile_name: Text
    purpose: Literal["exploratory", "legacy_reproduction"] = "exploratory"
    main_channels: tuple[Literal[0], Literal[1]] = (0, 1)
    veto_channels: tuple[Literal[2], Literal[3]] = (2, 3)
    dsp: DspDefinition = DspDefinition()
    ttt_tick_ns: Literal[8] = 8
    observable_resolution_ns: Literal[16] = 16
    pair_time_reference: Literal["trigger_ttt"] = "trigger_ttt"
    dt_min_ns: NonNegativeInt = 5_000
    dt_max_ns: NonNegativeInt = 200_000
    prompt: EnergyWindow
    delayed: EnergyWindow
    veto: VetoConfig
    quality: QualityConfig = QualityConfig()
    multiplicity: MultiplicityConfig
    pair_generation: Literal["all_ordered_pairs"] = "all_ordered_pairs"
    final_selection: Literal["isolated", "all_pairs"] = "isolated"
    boundary_policy: Literal["exclude_truncated"] = "exclude_truncated"
    psd_enabled: bool = False
    waveform: WaveformAnalysis | None = None
    psd: PsdSelection | None = None
    calibrations: tuple[CalibrationRef, ...] = ()
    notes: tuple[Text, ...] = ()

    @model_serializer(mode="wrap")
    def serialize_analysis(self, handler):
        # Preserve native profile hashes and the ability to reopen historical results.
        data = handler(self)
        for key in ("waveform", "psd"):
            if data.get(key) is None:
                data.pop(key, None)
        return data

    @model_validator(mode="after")
    def coherent_analysis(self) -> Self:
        if self.psd_enabled != (self.psd is not None):
            raise ValueError("psd_enabled requires an explicit source PSD model")
        if self.psd is not None and self.waveform != self.psd.waveform:
            raise ValueError("PSD source model and analysis waveform DSP must match")
        if self.waveform is not None and (self.prompt.unit != "ADC_sample" or self.calibrations):
            raise ValueError("geometric 220 ns charge has no validated energy calibration")
        if self.waveform is not None and self.purpose != "exploratory":
            raise ValueError("waveform analysis is separate from native legacy reproduction")
        if self.dt_max_ns <= self.dt_min_ns:
            raise ValueError("dt_min_ns <= dt < dt_max_ns requires a positive width")
        if self.prompt.unit != self.delayed.unit:
            raise ValueError("prompt/delayed units must match")
        mult = self.multiplicity
        if mult.main_like_window and mult.main_like_window.unit != self.prompt.unit:
            raise ValueError("multiplicity population must use the selection unit")
        if self.final_selection == "isolated" and (
            mult.max_extra_events != 0 or mult.shared_event_policy != "reject"
        ):
            raise ValueError("isolated requires zero extra main-like events and no shared events")
        if (self.purpose == "legacy_reproduction") != (self.veto.mode == "legacy_inband_veto"):
            raise ValueError("legacy_inband_veto requires an explicitly separate legacy profile")
        if len({c.calibration_id for c in self.calibrations}) != len(self.calibrations):
            raise ValueError("duplicate calibration_id")
        targets = {c.output_unit for c in self.calibrations if c.input_unit == "ADC_sample"}
        if "calibrated_NPE" in targets:
            targets.update(
                c.output_unit for c in self.calibrations if c.input_unit == "calibrated_NPE"
            )
        if self.prompt.unit != "ADC_sample" and self.prompt.unit not in targets:
            raise ValueError(
                "selected unit needs a calibration/nominal reference chain from ADC_sample"
            )
        return self


class MeasuredEnergy(ContractModel):
    value: Number | None
    unit: EnergyUnit
    status: Literal["valid", "invalid", "unavailable", "uncalibrated"]
    calibration_id: Text | None = None
    reason: Text | None = None

    @model_validator(mode="after")
    def usable(self) -> Self:
        if self.status == "valid":
            if self.value is None:
                raise ValueError("valid energy needs a finite value")
            if self.unit != "ADC_sample" and self.calibration_id is None:
                raise ValueError("converted energy needs calibration/nominal assumption ID")
        elif self.reason is None:
            raise ValueError("non-valid energy needs a reason")
        if self.status in ("unavailable", "uncalibrated") and self.value is not None:
            raise ValueError("unavailable/uncalibrated energy must be null")
        return self
