"""Serializable run envelope; physics settings remain in their owning contracts."""

from pathlib import Path
from types import SimpleNamespace
from typing import Literal

from pydantic import Field, model_validator

from ibd_analysis.background import BackgroundConfig
from ibd_analysis.contracts import (
    AnalysisConfig,
    ArtifactRef,
    DatasetManifest,
    content_hash,
    validate_config_for_manifest,
)
from ibd_analysis.contracts.base import ContractModel, PositiveInt
from ibd_analysis.features import AcquisitionSettings, FeatureBuilder, FeatureSettings
from ibd_analysis.features.calibration import CalibrationStore, load_calibration
from ibd_analysis.io.cache import scalar_dependencies, sha256_file
from ibd_analysis.selection.inputs import VERSION as SELECTOR_VERSION

VERSION = "s06-jobs-1"
# S06 v1 cache keys were created with these S04 enumeration/graph/cutflow helpers.
# Keep verified v1 entries usable; any different helper bytes enter the selection
# key explicitly. Changing this default requires a cache-format version bump.
S04_HELPER_BASELINE = "484e8ce81c1423edff74bb2a3ecbeace50c8e06bfc0a64a95fb7b27e0cdcddf1"


def code_snapshot():
    root = Path(__file__).resolve().parents[1]
    return {
        str(p.relative_to(root)): sha256_file(p)
        for group in (
            "contracts",
            "io",
            "features",
            "timebase",
            "selection",
            "background",
            "jobs",
            "campaign",
        )
        for p in sorted((root / group).glob("*.py"))
    }


class RunSpec(ContractModel):
    version: Literal["s06-jobs-1"] = VERSION
    manifest: DatasetManifest
    config: AnalysisConfig
    features: FeatureSettings = FeatureSettings()
    background: BackgroundConfig = BackgroundConfig()
    parts: tuple[PositiveInt, ...]
    mode: Literal["full", "preview"] = "full"
    gain_context_ids: dict[str, str] = Field(default_factory=dict)
    calibration_base: str = "."
    scalar_cache: str | None = None
    cache_directory: str
    reuse_s04: str | None = None
    waveform_links: ArtifactRef | None = None
    chunk_entries: PositiveInt = 100_000
    code: dict[str, str] = Field(default_factory=code_snapshot)

    @model_validator(mode="after")
    def coherent(self):
        from ibd_analysis.campaign.models import manifest_context

        context = manifest_context(self.manifest)
        if context and context.role in ("source", "source_background"):
            raise ValueError("source runs use the campaign source workspace, not IBD selection")
        if not self.parts or len(set(self.parts)) != len(self.parts):
            raise ValueError("explicit, unique parts required (preview uses whole parts)")
        if not set(self.parts) <= {f.part for f in self.manifest.files}:
            raise ValueError("unknown part")
        validate_config_for_manifest(self.config, self.selected_manifest())
        if self.config.purpose != "exploratory" or self.config.veto.mode != "recorded_peak_or":
            raise ValueError("S04 integrated pipeline supports exploratory recorded_peak_or only")
        if min(map(abs, self.background.shifts_ns)) <= self.config.dt_max_ns:
            raise ValueError("background shifts must be outside the coincidence window")
        return self

    def selected_manifest(self):
        files = tuple(f for f in self.manifest.files if f.part in self.parts)
        ids = {f.file_id for f in files}
        return self.manifest.validated_replace(
            files=files, segments=tuple(s for s in self.manifest.segments if s.file_id in ids)
        )

    def identity(self):
        value = self.model_dump(mode="json")
        for key in (
            "scalar_cache",
            "cache_directory",
            "reuse_s04",
            "calibration_base",
            "chunk_entries",
        ):
            value.pop(key)
        value["parts"] = sorted(self.parts)
        return content_hash(value)

    def validate_runtime(self):
        if self.code != code_snapshot():
            raise ValueError("algorithm/code changed: create a new run; checkpoint is stale")
        for ref in self.config.calibrations:
            load_calibration(ref, base_path=Path(self.calibration_base))
        if self.waveform_links:
            from .access import WaveformLinks
            from .storage import checked_file

            if self.waveform_links.format != "json":
                raise ValueError("waveform links require a JSON artifact")
            checked_file(self.waveform_links.path, self.waveform_links.sha256)
            WaveformLinks.read_json(self.waveform_links.path)


def make_builder(spec, source):
    meta = source.metadata
    acquisition = AcquisitionSettings.from_metadata(
        parameters=meta["parameters"],
        strings=meta["strings"],
        hardware=meta["run_metadata"]["hardware"],
    )
    from ibd_analysis.io.root import RootReader

    reader = RootReader()
    return FeatureBuilder(
        acquisition,
        waveform_loader=(lambda entries: reader.read_waveforms(source, entries))
        if spec.config.waveform is not None
        else None,
        settings=spec.features,
        calibrations=CalibrationStore(
            base_path=spec.calibration_base,
            gain_context_ids=spec.gain_context_ids,
        ),
    )


def input_provenance(spec, source, segment, builder):
    """S03 input envelope, using the public S02 dependency function without fake rows."""
    scalar = content_hash(scalar_dependencies(source, segment))
    return {
        "selector_version": SELECTOR_VERSION,
        "config": spec.config.model_dump(mode="json"),
        "segment": segment.model_dump(mode="json"),
        "scalar_dependency_hash": scalar,
        "dependencies": builder.dependency_snapshot(
            SimpleNamespace(segment=segment),
            spec.config,
            scalar_dependency_hash=scalar,
        ),
        "acquisition": builder.acquisition.model_dump(mode="json"),
        "settings": builder.settings.model_dump(mode="json"),
        "gain_context_ids": dict(builder.calibrations.gain_context_ids),
        "legacy_artifact": None,
        "legacy_dependency_hash": None,
    }


def stage_keys(spec, provenance):
    def code(*groups):
        return {k: v for k, v in spec.code.items() if k.split("/")[0] in groups}

    features = content_hash(
        {
            "calibration": provenance["dependencies"]["calibration"],
            "code": code("features", "io", "contracts"),
            "format": VERSION,
            "adapter": spec.code["jobs/stages.py"],
        }
    )
    selection_code = code("selection", "timebase")
    helper_sha = spec.code["background/core.py"]
    if helper_sha != S04_HELPER_BASELINE:
        selection_code["background/core.py"] = helper_sha
    selection = content_hash(
        {
            "features": features,
            "provenance": provenance,
            "code": selection_code,
            "format": VERSION,
        }
    )
    bg = spec.background.model_dump(mode="json", exclude={"seed", "bootstrap_replicates"})
    background = content_hash(
        {
            "selection": selection,
            "background": bg,
            "code": code("background"),
            "format": VERSION,
        }
    )
    return {"features": features, "selection": selection, "background": background}
