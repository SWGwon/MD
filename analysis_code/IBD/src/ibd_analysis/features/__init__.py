"""S02 features; selection/history live in S03."""

from .calibration import CalibrationArtifact, CalibrationStore, load_calibration
from .core import FeatureBuilder, record_from_batch
from .provenance import dependency_snapshot, feature_config_hash, require_cache_match
from .settings import (
    SCALAR_LIMITS,
    AcquisitionSettings,
    BaselineBounds,
    FeatureSettings,
    SignalScope,
)

__all__ = [
    "AcquisitionSettings",
    "BaselineBounds",
    "CalibrationArtifact",
    "CalibrationStore",
    "FeatureBuilder",
    "FeatureSettings",
    "SCALAR_LIMITS",
    "SignalScope",
    "dependency_snapshot",
    "feature_config_hash",
    "load_calibration",
    "record_from_batch",
    "require_cache_match",
]
