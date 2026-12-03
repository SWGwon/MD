from enum import IntFlag
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .base import (
    ContractModel,
    NonNegative,
    NonNegativeInt,
    Number,
    PairID,
    SegmentID,
    Sha256,
    Text,
)
from .capabilities import Capabilities, Capability
from .config import AnalysisConfig, MeasuredEnergy
from .events import ContextState, TagState
from .ids import SourceEventRef, candidate_pair_id
from .manifest import ArtifactRef, DatasetManifest


class CutFlag(IntFlag):
    INPUT_TIME = 1 << 0
    MAIN_QUALITY = 1 << 1
    CALIBRATION = 1 << 2
    PROMPT_RANGE = 1 << 3
    DELAYED_RANGE = 1 << 4
    PROMPT_PSD = 1 << 12
    DELAYED_PSD = 1 << 13
    DT_WINDOW = 1 << 5
    SAME_RECORD_TAG = 1 << 6
    OBSERVED_VETO_WINDOW = 1 << 7
    VETO_UNKNOWN = 1 << 8
    CONTEXT_TRUNCATED = 1 << 9
    MULTIPLICITY = 1 << 10
    SHARED_EVENT = 1 << 11


CutMask = Annotated[NonNegativeInt, Field(le=(1 << 14) - 1)]


class CandidatePair(ContractModel):
    pair_id: PairID
    segment_id: SegmentID
    prompt: SourceEventRef
    delayed: SourceEventRef
    prompt_local_ns: NonNegativeInt
    delayed_local_ns: NonNegativeInt
    dt_ns: NonNegativeInt
    prompt_qsum_adc_sample: Number | None
    delayed_qsum_adc_sample: Number | None
    prompt_energy: MeasuredEnergy
    delayed_energy: MeasuredEnergy
    prompt_tag: TagState
    delayed_tag: TagState
    prompt_since_observed_muon_ns: NonNegativeInt | None = None
    delayed_since_observed_muon_ns: NonNegativeInt | None = None
    context: ContextState
    multiplicity_extra_count: NonNegativeInt | None
    shares_event: bool | None
    evaluated_mask: CutMask
    failed_mask: CutMask
    selection_state: Literal["accepted", "rejected", "unevaluated"]
    config_hash: Sha256

    @model_validator(mode="after")
    def coherent_pair(self) -> Self:
        if self.pair_id != candidate_pair_id(self.prompt.source_id, self.delayed.source_id):
            raise ValueError("pair ID mismatch")
        if (self.prompt.file_id, self.prompt.tree_name, self.prompt.tree_cycle) != (
            self.delayed.file_id,
            self.delayed.tree_name,
            self.delayed.tree_cycle,
        ):
            raise ValueError("DAY4 pairs cannot cross file/part boundaries")
        if self.delayed_local_ns < self.prompt_local_ns or (
            self.dt_ns != self.delayed_local_ns - self.prompt_local_ns
        ):
            raise ValueError("dt_ns must be the integer ordered local-time difference")
        if self.prompt_energy.unit != self.delayed_energy.unit:
            raise ValueError("pair energy units must match")
        if self.failed_mask & ~self.evaluated_mask:
            raise ValueError("failed cuts must be included in evaluated_mask")
        if self.selection_state == "accepted" and (
            self.failed_mask
            or self.context != "complete"
            or self.evaluated_mask == 0
            or self.prompt_tag != "false"
            or self.delayed_tag != "false"
            or self.evaluated_mask not in ((1 << 12) - 1, (1 << 14) - 1)
            or self.multiplicity_extra_count is None
            or self.shares_event is None
            or self.prompt_energy.status != "valid"
            or self.delayed_energy.status != "valid"
        ):
            raise ValueError(
                "accepted candidates need evaluated cuts, clean tags and complete context"
            )
        if self.selection_state == "rejected" and self.failed_mask == 0:
            raise ValueError("rejected candidates require a failure reason")
        return self


class PairAcceptance(ContractModel):
    status: Literal["unvalidated", "validated", "unavailable"]
    definition: Text
    value: Annotated[NonNegative, Field(le=1)] | None = None
    uncertainty: NonNegative | None = None
    evidence: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def validated_value(self) -> Self:
        if self.status == "validated" and (self.value is None or not self.evidence):
            raise ValueError("validated acceptance requires a value and evidence")
        return self


class ExposureSummary(ContractModel):
    segment_ids: tuple[SegmentID, ...]
    elapsed_observed_s: NonNegative
    good_time_s: NonNegative
    observed_veto_excluded_s: NonNegative
    analysis_exposure_s: NonNegative
    analysis_exposure_definition: Text
    daq_live_time_s: NonNegative | None = None
    daq_live_time: Capability = Capability(status="unknown", reason="no live-time measurement")
    edge_policy: Literal["exclude_truncated"] = "exclude_truncated"
    pair_acceptance: PairAcceptance

    @model_validator(mode="after")
    def exposure_bounds(self) -> Self:
        tol = max(1e-9, self.elapsed_observed_s * 1e-12)
        if self.good_time_s > self.elapsed_observed_s + tol:
            raise ValueError("good time exceeds elapsed observed span")
        if self.observed_veto_excluded_s > self.good_time_s + tol:
            raise ValueError("observed veto union exceeds good time")
        if self.analysis_exposure_s > self.good_time_s - self.observed_veto_excluded_s + tol:
            raise ValueError("analysis exposure exceeds remaining good time")
        if (self.daq_live_time.status == "available") != (self.daq_live_time_s is not None):
            raise ValueError("unmeasured DAQ live time must be null")
        if (
            self.daq_live_time_s is not None
            and self.daq_live_time_s > self.elapsed_observed_s + tol
        ):
            raise ValueError("measured live time exceeds elapsed")
        if len(set(self.segment_ids)) != len(self.segment_ids):
            raise ValueError("duplicate exposure segment")
        return self


class BackgroundSummary(ContractModel):
    control: Literal["off_time", "reverse", "muon_tagged", "post_muon"]
    status: Literal["unvalidated", "validated", "unavailable"]
    on_count: NonNegativeInt
    off_count: NonNegativeInt
    alpha: NonNegative | None = None
    alpha_definition: Text
    excess: Number | None = None
    variance: NonNegative | None = None
    uncertainty_method: Text
    shared_event_covariance: Number | None = None
    acceptance_evidence: tuple[Text, ...] = ()
    artifact: ArtifactRef | None = None

    @model_validator(mode="after")
    def normalization(self) -> Self:
        if self.excess is not None:
            if self.alpha is None or abs(
                self.excess - (self.on_count - self.alpha * self.off_count)
            ) > (1e-9 * max(1, abs(self.excess), self.on_count)):
                raise ValueError("excess must equal N_on - alpha*N_off; negative is allowed")
        if self.status == "validated" and (
            self.alpha is None
            or self.excess is None
            or self.variance is None
            or not self.acceptance_evidence
        ):
            raise ValueError(
                "validated background needs normalization, uncertainty and acceptance evidence"
            )
        return self


class CutflowRow(ContractModel):
    stage: Text
    population: Literal["records", "pairs"]
    entered: NonNegativeInt
    passed: NonNegativeInt
    rejected: NonNegativeInt
    unknown: NonNegativeInt

    @model_validator(mode="after")
    def counts(self) -> Self:
        if self.entered != self.passed + self.rejected + self.unknown:
            raise ValueError("cutflow partitions require entered = passed + rejected + unknown")
        return self


class AnalysisResult(ContractModel):
    result_kind: Literal["synthetic_fixture", "exploratory_candidates", "legacy_reproduction"]
    result_label: Literal["synthetic development fixture", "탐색적 IBD 후보", "prompt–delayed 후보"]
    status: Literal["preview", "running", "cancelled", "failed", "complete"]
    manifest_hash: Sha256
    config_hash: Sha256
    config: AnalysisConfig
    code_revision: Text
    algorithm_versions: dict[str, Text]
    calibration_artifacts: tuple[ArtifactRef, ...] = ()
    cutflow: tuple[CutflowRow, ...] = ()
    candidate_count: NonNegativeInt
    candidates: tuple[CandidatePair, ...] = ()
    candidate_table: ArtifactRef | None = None
    exposure: ExposureSummary | None = None
    backgrounds: tuple[BackgroundSummary, ...] = ()
    capabilities: Capabilities = Capabilities()
    completed_stages: tuple[Text, ...] = ()
    warnings: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def consistency(self) -> Self:
        if self.config_hash != self.config.fingerprint():
            raise ValueError("result config snapshot/hash mismatch")
        if self.candidate_table is None:
            if self.candidate_count != len(self.candidates):
                raise ValueError("inline candidate count mismatch")
        elif self.candidates or self.candidate_table.rows != self.candidate_count:
            raise ValueError(
                "use either inline candidates or a typed table with matching row count"
            )
        if len({p.pair_id for p in self.candidates}) != len(self.candidates):
            raise ValueError("duplicate pair ID")
        if any(p.config_hash != self.config_hash for p in self.candidates):
            raise ValueError("stale candidate config hash")
        for pair in self.candidates:
            if pair.selection_state != "accepted":
                continue
            if not self.config.dt_min_ns <= pair.dt_ns < self.config.dt_max_ns:
                raise ValueError("accepted pair outside configured dt window")
            for energy, window in (
                (pair.prompt_energy, self.config.prompt),
                (pair.delayed_energy, self.config.delayed),
            ):
                if energy.unit != window.unit or not window.low <= energy.value < window.high:
                    raise ValueError("accepted pair outside configured energy window")
            if self.config.final_selection == "isolated" and (
                pair.multiplicity_extra_count != 0 or pair.shares_event
            ):
                raise ValueError("accepted isolated pair has extra/shared events")
        if (self.result_kind == "synthetic_fixture") != (
            self.result_label == "synthetic development fixture"
        ):
            raise ValueError("synthetic results must be explicitly labelled")
        if self.status == "complete" and (self.exposure is None or not self.completed_stages):
            raise ValueError("complete results need exposure and completed stages")
        return self

    def validate_manifest(self, manifest: DatasetManifest) -> None:
        if self.manifest_hash != manifest.fingerprint():
            raise ValueError("result manifest fingerprint mismatch")
        if (self.result_kind == "synthetic_fixture") != (manifest.kind == "synthetic"):
            raise ValueError("result provenance contradicts manifest kind")
        segments = {s.segment_id: s for s in manifest.segments}
        if self.exposure and not set(self.exposure.segment_ids).issubset(segments):
            raise ValueError("unknown exposure segment")
        for pair in self.candidates:
            seg = segments.get(pair.segment_id)
            if seg is None:
                raise ValueError("unknown candidate segment")
            for ref, local_ns in (
                (pair.prompt, pair.prompt_local_ns),
                (pair.delayed, pair.delayed_local_ns),
            ):
                if (
                    ref.file_id != seg.file_id
                    or (ref.tree_name, ref.tree_cycle) != (seg.tree_name, seg.tree_cycle)
                    or not (seg.entry_start <= ref.entry_index < seg.entry_stop)
                ):
                    raise ValueError("candidate source does not belong to segment")
                if local_ns > seg.elapsed_ns:
                    raise ValueError("candidate time outside segment")
