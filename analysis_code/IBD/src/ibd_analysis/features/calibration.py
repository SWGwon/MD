"""Fingerprint-checked, bounded linear charge calibrations and nominal assumptions."""

import hashlib
from pathlib import Path
from typing import Literal, Self

import numpy as np
from pydantic import model_validator

from ibd_analysis.contracts import CalibrationRef, DspDefinition, TimeInterval
from ibd_analysis.contracts.base import ContractModel, NonNegative, Number, Positive, Text

from .settings import AcquisitionSettings


class CalibrationTimeScope(TimeInterval):
    segment_id: Text


class CalibrationArtifact(ContractModel):
    calibration_id: Text
    input_unit: Literal["ADC_sample", "calibrated_NPE"]
    output_unit: Literal["nominal_NPE", "calibrated_NPE", "calibrated_MeV"]
    status: Literal["nominal_assumption", "validated"]
    dsp: DspDefinition = DspDefinition()
    acquisition: AcquisitionSettings
    channels: tuple[Literal[0], Literal[1]] = (0, 1)
    valid_segment_ids: tuple[Text, ...]
    valid_time_scopes: tuple[CalibrationTimeScope, ...] = ()
    gain_context_id: Text
    hv_volts: tuple[NonNegative | None, NonNegative | None]
    gain: tuple[Positive | None, Positive | None]
    gain_evidence: Text
    termination_ohm: Positive
    adc_divider: Literal["2^bits", "2^bits-1"]
    coefficients: tuple[Number, Number]
    offset: Number = 0
    coefficient_uncertainties: tuple[NonNegative, NonNegative]
    offset_uncertainty: NonNegative
    # Fit range applies to Qsum (ADC) or upstream NPE, inclusive bounds.
    fit_input_range: tuple[Number, Number]
    valid_output_range: tuple[Number, Number]
    fit_evidence: Text
    uncertainty_method: Text
    validation_evidence: Text

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if not self.valid_segment_ids or len(set(self.valid_segment_ids)) != len(
            self.valid_segment_ids
        ):
            raise ValueError("explicit unique calibration segment coverage required")
        for low, high in (self.fit_input_range, self.valid_output_range):
            if low >= high:
                raise ValueError("calibration ranges require low < high")
        if (self.output_unit == "nominal_NPE") != (self.status == "nominal_assumption"):
            raise ValueError("nominal assumptions cannot produce validated units")
        if self.input_unit == "calibrated_NPE" and (
            self.output_unit != "calibrated_MeV" or self.coefficients[0] != self.coefficients[1]
        ):
            raise ValueError("NPE-to-MeV uses one scalar slope, repeated in coefficients")
        if any(x.segment_id not in self.valid_segment_ids for x in self.valid_time_scopes):
            raise ValueError("time scope outside calibration segments")
        return self


def load_calibration(ref: CalibrationRef, *, base_path: Path = Path(".")) -> CalibrationArtifact:
    path = base_path / ref.artifact_path
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != ref.artifact_sha256:
        raise ValueError("calibration artifact SHA256 mismatch")
    artifact = CalibrationArtifact.from_json(data)
    for field in (
        "calibration_id",
        "input_unit",
        "output_unit",
        "status",
        "channels",
        "valid_segment_ids",
        "dsp",
    ):
        if getattr(artifact, field) != getattr(ref, field):
            raise ValueError(f"calibration reference mismatch: {field}")
    return artifact


class CalibrationStore:
    def __init__(self, *, base_path=Path("."), gain_context_ids=None):
        self.base_path = Path(base_path)
        self.gain_context_ids = dict(gain_context_ids or {})

    def convert(self, q0, q1, local_ns, segment_id, config, acquisition):
        """Return value, status code, final ref index; no extrapolation or fallback."""
        n = len(q0)
        with np.errstate(over="ignore", invalid="ignore"):
            total = q0 + q1
        if config.prompt.unit == "ADC_sample":
            status = np.where(np.isfinite(total), 0, 1).astype(np.uint8)
            return total, status, np.full(n, -1, dtype=np.int32)
        refs = [
            (i, r) for i, r in enumerate(config.calibrations) if segment_id in r.valid_segment_ids
        ]
        direct = [
            (i, r)
            for i, r in refs
            if r.input_unit == "ADC_sample" and r.output_unit == config.prompt.unit
        ]
        if len(direct) > 1:
            raise ValueError("ambiguous calibration for segment/output unit")
        if direct:
            chain = direct
        else:
            first = [
                (i, r)
                for i, r in refs
                if r.input_unit == "ADC_sample" and r.output_unit == "calibrated_NPE"
            ]
            last = [
                (i, r)
                for i, r in refs
                if r.input_unit == "calibrated_NPE" and r.output_unit == config.prompt.unit
            ]
            if len(first) != 1 or len(last) != 1:
                raise ValueError("missing or ambiguous calibration chain for segment")
            chain = first + last
        valid = np.isfinite(total)
        value = total
        for index, ref in chain:
            artifact = load_calibration(ref, base_path=self.base_path)
            # evidence text can differ, acquisition quantities cannot.
            if (
                artifact.acquisition.model_dump(exclude={"evidence"})
                != acquisition.model_dump(exclude={"evidence"})
                or artifact.dsp != config.dsp
            ):
                raise ValueError("calibration DSP/acquisition mismatch")
            if self.gain_context_ids.get(segment_id) != artifact.gain_context_id:
                raise ValueError("calibration gain/HV/time context is not verified")
            in_range = (value >= artifact.fit_input_range[0]) & (
                value <= artifact.fit_input_range[1]
            )
            if artifact.valid_time_scopes:
                time_valid = np.zeros(n, dtype=bool)
                for scope in artifact.valid_time_scopes:
                    if scope.segment_id == segment_id:
                        time_valid |= (local_ns >= scope.start_ns) & (local_ns < scope.stop_ns)
                in_range &= time_valid
            with np.errstate(over="ignore", invalid="ignore"):
                if ref.input_unit == "ADC_sample":
                    value = q0 * artifact.coefficients[0] + q1 * artifact.coefficients[1]
                else:
                    value = value * artifact.coefficients[0]
                value = value + artifact.offset
            valid &= (
                in_range
                & np.isfinite(value)
                & (value >= artifact.valid_output_range[0])
                & (value <= artifact.valid_output_range[1])
            )
        # Invalid finite computed values remain inspectable but cannot pass energy cuts.
        return value, np.where(valid, 0, 1).astype(np.uint8), np.full(n, index, dtype=np.int32)
