"""Explicit conditions; unknown quantities are null, never DAY4 defaults.

The versioned context is carried in SourceFile.metadata to preserve byte-for-byte
serialization and identities of existing schema-1 manifests/results.
"""

from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ibd_analysis.contracts.base import (
    ContractModel,
    NonNegative,
    Positive,
    PositiveInt,
    Sha256,
    Text,
)

CONTEXT_KEY = "measurement_context_v1"
Identifier = Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
Percent = Annotated[float, Field(strict=True, ge=0, le=100, allow_inf_nan=False)]
Basis = Literal["mass", "volume", "unknown"]
Role = Literal[
    "reactor_on", "reactor_off", "source", "source_background", "background", "commissioning"
]


class DetectorConfiguration(ContractModel):
    configuration_id: Identifier
    label: Text
    gd_percent: Percent | None = None
    gd_basis: Basis = "unknown"
    gd_definition: Text | None = None
    din_percent: Percent | None = None
    din_basis: Basis = "unknown"
    ls_batch: Text | None = None
    fill_litres: Positive | None = None
    fill_mass_kg: Positive | None = None
    hdpe_mm: NonNegative | None = None
    lead_mm: NonNegative | None = None
    main_hv_ch0_v: Positive | None = None
    main_hv_ch1_v: Positive | None = None
    veto_placement: Text | None = None
    geometry_reference: Text | None = None
    notes: str = ""

    def user_setup(self):
        from ibd_analysis.contracts import UserSetup

        return UserSetup(
            provenance="user_reported",
            gd_concentration_percent=self.gd_percent,
            gd_concentration_basis=self.gd_basis,
            hdpe_mm=self.hdpe_mm,
            lead_mm=self.lead_mm,
            fill_litres=self.fill_litres,
            veto_placement=self.veto_placement or "unknown",
            evidence=(f"campaign configuration {self.configuration_id}: {self.fingerprint()}",),
        )


class Position(ContractModel):
    position_id: Identifier
    label: Text
    distance_m: Positive | None = None
    distance_uncertainty_m: NonNegative | None = None
    distance_reference: Text | None = None
    orientation: Text | None = None
    shielding_environment: Text | None = None
    notes: str = ""

    @model_validator(mode="after")
    def uncertainty_needs_distance(self):
        if self.distance_uncertainty_m is not None and self.distance_m is None:
            raise ValueError("distance uncertainty requires a distance")
        return self


class RunInput(ContractModel):
    part: PositiveInt
    path: Text


class CalibrationBinding(ContractModel):
    artifact_sha256: Sha256
    detector_configuration_sha256: Sha256
    dsp_sha256: Sha256
    acquisition_config_sha256: tuple[Sha256, ...]
    evidence: Text

    @model_validator(mode="after")
    def explicit_acquisition(self):
        if not self.acquisition_config_sha256:
            raise ValueError("calibration binding needs explicit acquisition config hashes")
        return self


class Run(ContractModel):
    run_id: Identifier
    detector_configuration_id: Identifier
    position_id: Identifier
    role: Role
    inputs: tuple[RunInput, ...]
    reactor_power_mw: NonNegative | None = None
    reactor_log: Text | None = None
    started_at: Text | None = None
    ended_at: Text | None = None
    temperature_c: Annotated[float, Field(strict=True, allow_inf_nan=False)] | None = None
    source_name: Text | None = None
    source_position: Text | None = None
    notes: str = ""
    manifest_path: Text | None = None
    result_path: Text | None = None
    calibration_artifacts: tuple[Sha256, ...] = ()

    @model_validator(mode="after")
    def coherent(self):
        if len(set(self.calibration_artifacts)) != len(self.calibration_artifacts):
            raise ValueError("duplicate run calibration artifact")
        if not self.inputs or len({i.part for i in self.inputs}) != len(self.inputs):
            raise ValueError("run needs inputs with unique positive part numbers")
        if len({i.path for i in self.inputs}) != len(self.inputs):
            raise ValueError("duplicate input path in run")
        if self.role == "source" and (not self.source_name or not self.source_position):
            raise ValueError("source run needs source_name and source_position")
        if self.role != "source" and (self.source_name or self.source_position):
            raise ValueError("source labels are only permitted on a source run")
        if self.role == "reactor_off" and self.reactor_power_mw not in (None, 0):
            raise ValueError("reactor_off cannot have positive reactor power")
        if self.role == "reactor_on" and self.reactor_power_mw == 0:
            raise ValueError("reactor_on cannot have zero reactor power; use null if unknown")
        times = []
        for value in (self.started_at, self.ended_at):
            if value is not None:
                stamp = datetime.fromisoformat(value)
                if stamp.tzinfo is None or stamp.utcoffset() is None:
                    raise ValueError("run times need a timezone, e.g. +09:00")
                times.append(stamp)
        if len(times) == 2 and times[1] <= times[0]:
            raise ValueError("run end must follow start")
        return self


class MeasurementContext(ContractModel):
    format: Literal["ibd-measurement-1"] = "ibd-measurement-1"
    campaign_id: Identifier
    run_id: Identifier
    detector: DetectorConfiguration
    position: Position
    role: Role
    reactor_power_mw: NonNegative | None = None
    reactor_log: Text | None = None
    started_at: Text | None = None
    ended_at: Text | None = None
    temperature_c: Annotated[float, Field(strict=True, allow_inf_nan=False)] | None = None
    source_name: Text | None = None
    source_position: Text | None = None
    notes: str = ""
    calibration_bindings: tuple[CalibrationBinding, ...] = ()

    @model_validator(mode="after")
    def coherent(self):
        # Share the role/time semantics with registration, also for embedded JSON.
        Run(
            run_id=self.run_id,
            detector_configuration_id=self.detector.configuration_id,
            position_id=self.position.position_id,
            inputs=(RunInput(part=1, path="context-validation-only"),),
            **self.model_dump(
                include={
                    "role",
                    "reactor_power_mw",
                    "reactor_log",
                    "started_at",
                    "ended_at",
                    "temperature_c",
                    "source_name",
                    "source_position",
                    "notes",
                }
            ),
        )
        if len({b.artifact_sha256 for b in self.calibration_bindings}) != len(
            self.calibration_bindings
        ):
            raise ValueError("duplicate calibration binding")
        if any(
            b.detector_configuration_sha256 != self.detector.fingerprint()
            for b in self.calibration_bindings
        ):
            raise ValueError("calibration binding belongs to a different detector configuration")
        return self

    def notices(self):
        result = []
        d, p = self.detector, self.position
        if d.gd_percent is None or d.gd_basis == "unknown" or d.gd_definition is None:
            result.append("Gd 농도·농도 기준·원소/화합물 기준을 확인하세요.")
        if d.din_percent is None or d.din_basis == "unknown":
            result.append("DIN 혼합비 또는 질량/부피 기준이 미확정입니다.")
        if not d.ls_batch or d.fill_mass_kg is None:
            result.append("액체 배치 또는 충전 질량이 미확정입니다.")
        if self.role in ("reactor_on", "reactor_off"):
            if p.distance_m is None or p.distance_uncertainty_m is None or not p.distance_reference:
                result.append("거리·불확실성·측정 기준점을 확인하세요.")
        if self.role == "reactor_on" and self.reactor_power_mw is None:
            result.append("원자로 출력이 미확정입니다.")
        result.append("PSD와 절대 IBD 효율은 이 측정 정보의 등록만으로 검증되지 않습니다.")
        return result


class Campaign(ContractModel):
    format: Literal["ibd-campaign-1"] = "ibd-campaign-1"
    campaign_id: Identifier
    label: Text
    detectors: tuple[DetectorConfiguration, ...] = ()
    positions: tuple[Position, ...] = ()
    runs: tuple[Run, ...] = ()
    calibration_bindings: tuple[CalibrationBinding, ...] = ()

    @model_validator(mode="after")
    def references(self):
        for collection, key in (
            (self.detectors, "configuration_id"),
            (self.positions, "position_id"),
            (self.runs, "run_id"),
        ):
            if len({getattr(x, key) for x in collection}) != len(collection):
                raise ValueError(f"duplicate {key}")
        detector_ids = {d.configuration_id for d in self.detectors}
        position_ids = {p.position_id for p in self.positions}
        paths = []
        for run in self.runs:
            if (
                run.detector_configuration_id not in detector_ids
                or run.position_id not in position_ids
            ):
                raise ValueError("run references an unknown detector or position")
            paths.extend(i.path for i in run.inputs)
        if len(set(paths)) != len(paths):
            raise ValueError("one input file cannot belong to multiple runs")
        for binding in self.calibration_bindings:
            if binding.detector_configuration_sha256 not in {
                d.fingerprint() for d in self.detectors
            }:
                raise ValueError("calibration refers to an unknown/changed detector configuration")
        for run in self.runs:
            self.context(run.run_id)
        return self

    def run(self, run_id):
        return next((r for r in self.runs if r.run_id == run_id), None) or self._missing(run_id)

    @staticmethod
    def _missing(run_id):
        raise ValueError(f"unknown run: {run_id}")

    def context(self, run_id):
        run = self.run(run_id)
        detector = next(
            d for d in self.detectors if d.configuration_id == run.detector_configuration_id
        )
        position = next(p for p in self.positions if p.position_id == run.position_id)
        bindings = tuple(
            b
            for b in self.calibration_bindings
            if b.detector_configuration_sha256 == detector.fingerprint()
            and b.artifact_sha256 in run.calibration_artifacts
        )
        if set(run.calibration_artifacts) != {b.artifact_sha256 for b in bindings}:
            raise ValueError("run calibration artifact lacks a matching detector binding")
        return MeasurementContext(
            campaign_id=self.campaign_id,
            detector=detector,
            position=position,
            **run.model_dump(
                exclude={
                    "schema_version",
                    "detector_configuration_id",
                    "position_id",
                    "inputs",
                    "manifest_path",
                    "result_path",
                    "calibration_artifacts",
                }
            ),
            calibration_bindings=bindings,
        )

    def resolve_paths(self, base):
        def absolute(value):
            return str((Path(base) / value).resolve()) if value else None

        return self.validated_replace(
            runs=tuple(
                r.validated_replace(
                    inputs=tuple(i.validated_replace(path=absolute(i.path)) for i in r.inputs),
                    manifest_path=absolute(r.manifest_path),
                    result_path=absolute(r.result_path),
                    reactor_log=absolute(r.reactor_log),
                )
                for r in self.runs
            )
        )

    @classmethod
    def load(cls, path):
        return cls.read_json(path).resolve_paths(Path(path).resolve().parent)


def manifest_context(manifest):
    contexts = [f.metadata.get(CONTEXT_KEY) for f in manifest.files]
    if all(c is None for c in contexts):
        return None
    if any(c is None for c in contexts):
        raise ValueError("measurement context missing on some input files")
    parsed = [MeasurementContext.model_validate(c) for c in contexts]
    if len({c.fingerprint() for c in parsed}) != 1:
        raise ValueError(
            "one analysis manifest must contain exactly one run/position/configuration"
        )
    context = parsed[0]
    if manifest.user_setup != context.detector.user_setup():
        raise ValueError("manifest installation differs from measurement detector configuration")
    return context


def validate_calibration_context(config, manifest):
    context = manifest_context(manifest)
    if context is None:
        return
    bindings = {b.artifact_sha256: b for b in context.calibration_bindings}
    for ref in config.calibrations:
        for segment in manifest.segments:
            if segment.segment_id not in ref.valid_segment_ids:
                continue
            source = next(f for f in manifest.files if f.file_id == segment.file_id)
            binding = bindings.get(ref.artifact_sha256)
            if (
                binding is None
                or binding.dsp_sha256 != ref.dsp.fingerprint()
                or source.config_hash_verification != "verified"
                or source.embedded_config_sha256 not in binding.acquisition_config_sha256
            ):
                raise ValueError(
                    "calibration is not explicitly bound to this detector, DSP and acquisition; "
                    "register a CalibrationBinding using measured evidence"
                )
