"""Waveform analysis and frozen, source-trained role selections.

These describe analysis DSP, not the producer's native schema3 scalar DSP.
"""

from typing import Literal

from pydantic import model_validator

from .base import ContractModel, NonNegative, Number, Sha256, Text


class WaveformAnalysis(ContractModel):
    algorithm: Literal["peak220_b100_v1"] = "peak220_b100_v1"
    charge_observable: Literal["geometric_mean"] = "geometric_mean"
    sample_period_ns: Literal[2] = 2
    baseline_samples: Literal[100] = 100
    gate_start_ns: Literal[-20] = -20
    gate_stop_ns: Literal[200] = 200
    short_gate_stop_ns: Literal[20] = 20
    minimum_peak_sample: Literal[110] = 110
    # Retains the established source-training arithmetic exactly, including Q40's
    # float32 pedestal and float32 per-channel gate integrals.
    arithmetic: Literal["source_reference_float32"] = "source_reference_float32"


class GammaBand(ContractModel):
    charge_low: NonNegative
    charge_high: NonNegative
    psd_low: Number
    psd_high: Number

    @model_validator(mode="after")
    def ordered(self):
        if self.charge_low >= self.charge_high or self.psd_low > self.psd_high:
            raise ValueError("invalid gamma charge/PSD band")
        return self


class ScoreGrid(ContractModel):
    charge_edges: tuple[Number, ...]
    psd_edges: tuple[Number, ...]
    values: tuple[tuple[NonNegative, ...], ...]
    threshold: NonNegative

    @model_validator(mode="after")
    def shape(self):
        for edges in (self.charge_edges, self.psd_edges):
            if len(edges) < 2 or any(a >= b for a, b in zip(edges, edges[1:])):
                raise ValueError("score edges must increase strictly")
        if len(self.values) != len(self.charge_edges) - 1 or any(
            len(row) != len(self.psd_edges) - 1 for row in self.values
        ):
            raise ValueError("score grid shape differs from its bin edges")
        return self


class SourceReference(ContractModel):
    name: Text
    sha256: Sha256
    description: Text


class PsdSelection(ContractModel):
    waveform: WaveformAnalysis = WaveformAnalysis()
    gamma_bands: tuple[GammaBand, ...]
    prompt_role: Literal["gamma", "any"] = "gamma"
    delayed_role: Literal["gamma", "gamma_score", "any"] = "gamma"
    score: ScoreGrid | None = None
    references: tuple[SourceReference, ...]
    training: Text
    applicability: Text
    interpretation: Literal["empirical_source_response_not_IBD_probability"] = (
        "empirical_source_response_not_IBD_probability"
    )

    @model_validator(mode="after")
    def complete(self):
        if not self.gamma_bands or not self.references:
            raise ValueError("PSD requires explicit source bands and provenance")
        if any(
            a.charge_high > b.charge_low for a, b in zip(self.gamma_bands, self.gamma_bands[1:])
        ):
            raise ValueError("gamma bands must be ordered and non-overlapping")
        if self.delayed_role == "gamma_score" and self.score is None:
            raise ValueError("gamma_score requires a frozen score grid")
        return self
