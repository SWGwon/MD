"""Cache dependencies for the S06 store; this module does not write shared caches."""

from ibd_analysis.contracts import AnalysisConfig, content_hash

FEATURE_VERSION = "s02-schema3-1"


def feature_config_hash(
    config: AnalysisConfig, settings, acquisition, *, legacy_dependency_hash=None
) -> str:
    if config.veto.mode == "legacy_inband_veto" and legacy_dependency_hash is None:
        raise ValueError("legacy feature provenance requires the verified cache dependency hash")
    return content_hash(
        {
            "algorithm": FEATURE_VERSION,
            "dsp": config.dsp.model_dump(),
            **(
                {
                    "waveform": config.waveform.model_dump(),
                    "psd": config.psd.model_dump() if config.psd else None,
                }
                if config.waveform is not None
                else {}
            ),
            "quality": config.quality.model_dump(),
            "veto": config.veto.model_dump(),
            "settings": settings.model_dump(),
            "acquisition": acquisition.model_dump(),
            "legacy_cache": legacy_dependency_hash,
        }
    )


def dependency_snapshot(
    batch,
    config,
    settings,
    acquisition,
    *,
    scalar_dependency_hash,
    legacy_dependency_hash=None,
    gain_context_ids=None,
):
    if config.prompt.unit != "ADC_sample" and not gain_context_ids:
        raise ValueError("calibration cache provenance requires source gain contexts")
    feature = content_hash(
        {
            "scalar": scalar_dependency_hash,
            "file": batch.segment.file_sha256,
            "tree": [batch.segment.tree_name, batch.segment.tree_cycle],
            "feature_config": feature_config_hash(
                config, settings, acquisition, legacy_dependency_hash=legacy_dependency_hash
            ),
        }
    )
    calibration = content_hash(
        {
            "feature": feature,
            "unit": config.prompt.unit,
            "calibrations": [r.model_dump() for r in config.calibrations],
            "gain_context_ids": gain_context_ids or {},
        }
    )
    return {
        "feature": feature,
        "calibration": calibration,
        "selection_input": content_hash(
            {"calibration": calibration, "analysis_config": config.fingerprint()}
        ),
    }


def require_cache_match(stored: dict, expected: dict) -> None:
    if stored != expected:
        raise ValueError(
            "stale feature/calibration/selection dependencies; rebuild affected stages"
        )
