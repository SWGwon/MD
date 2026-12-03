"""S02 public API adapter and explicit, serializable selection dependencies."""

from dataclasses import dataclass

import numpy as np

from ibd_analysis.contracts import AnalysisConfig, ColumnBatch, content_hash
from ibd_analysis.features import AcquisitionSettings, FeatureSettings
from ibd_analysis.io.cache import scalar_dependencies

VERSION = "s03-selection-1"


def adc_quality_config(config):
    """Ask S02 for its original main validity without duplicating its quality logic."""
    mult = config.multiplicity
    if mult.main_like_window is not None:
        mult = mult.validated_replace(
            main_like_window=mult.main_like_window.validated_replace(unit="ADC_sample")
        )
    return config.validated_replace(
        prompt=config.prompt.validated_replace(unit="ADC_sample"),
        delayed=config.delayed.validated_replace(unit="ADC_sample"),
        multiplicity=mult,
        calibrations=(),
    )


@dataclass(frozen=True)
class SelectionInput:
    features: ColumnBatch
    main_pass: np.ndarray
    calibration_pass: np.ndarray
    provenance: dict

    def __post_init__(self):
        n = self.features.entry_stop - self.features.entry_start
        if "signal_ch2" not in self.features.columns:
            raise ValueError("selection requires complete S02 feature columns")
        for name in ("main_pass", "calibration_pass"):
            value = getattr(self, name)
            if value.dtype != np.dtype(bool) or value.shape != (n,):
                raise ValueError("selection diagnostics must be boolean arrays of batch length")
            value = value.copy()
            value.setflags(write=False)
            object.__setattr__(self, name, value)
        # Store a detached JSON snapshot; no shared mutable builder/settings state.
        import json

        object.__setattr__(self, "provenance", json.loads(json.dumps(self.provenance)))

    @property
    def execution_id(self):
        return content_hash(self.provenance)


def prepare_batch(batch, config, builder, *, source=None, scalar_dependency_hash=None):
    """Preserve all source rows; reuse S01 dependencies and S02 calculations.

    Production callers pass the matching SourceFile. Synthetic/alternate readers
    may pass an explicit scalar dependency hash. No cache authority is inferred.
    """
    if source is not None:
        if source.file_id != batch.segment.file_id:
            raise ValueError("source metadata does not belong to batch")
        scalar_dependency_hash = content_hash(scalar_dependencies(source, batch.segment))
    if scalar_dependency_hash is None:
        raise ValueError("source or explicit scalar dependency hash is required")
    features = builder.build_batch(batch, config)
    a = features.columns
    if config.prompt.unit == "ADC_sample":
        main_pass = a["energy_status"] == 0
        calibration_pass = np.ones(len(main_pass), dtype=bool)
    else:
        main_pass = (
            builder.build_batch(batch, adc_quality_config(config)).columns["energy_status"] == 0
        )
        # This public S02 operation returns calibration validity before main veto.
        _, status, _ = builder.calibrations.convert(
            np.where(batch.columns["ChannelMask"] & 1, batch.columns["Charge_CH0"], np.nan),
            np.where(batch.columns["ChannelMask"] & 2, batch.columns["Charge_CH1"], np.nan),
            a["local_ns"],
            batch.segment.segment_id,
            config,
            builder.acquisition,
        )
        calibration_pass = status == 0
    legacy = builder.legacy_signals
    provenance = {
        "selector_version": VERSION,
        "config": config.model_dump(mode="json"),
        "segment": batch.segment.model_dump(mode="json"),
        "scalar_dependency_hash": scalar_dependency_hash,
        "dependencies": builder.dependency_snapshot(
            batch, config, scalar_dependency_hash=scalar_dependency_hash
        ),
        "acquisition": builder.acquisition.model_dump(mode="json"),
        "settings": builder.settings.model_dump(mode="json"),
        "gain_context_ids": dict(builder.calibrations.gain_context_ids),
        "legacy_artifact": legacy.artifact.model_dump(mode="json") if legacy else None,
        "legacy_dependency_hash": legacy.dependency_hash if legacy else None,
    }
    return SelectionInput(features, main_pass, calibration_pass, provenance)


def restore_settings(provenance):
    """Public reconstruction boundary; artifacts still require S02 verification."""
    return (
        AnalysisConfig.model_validate(provenance["config"]),
        AcquisitionSettings.model_validate(provenance["acquisition"]),
        FeatureSettings.model_validate(provenance["settings"]),
    )
