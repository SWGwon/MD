"""S04 observed background API; GUI/CLI orchestration belongs to S06."""

from .core import SegmentBackground, analyze_segment, summarize
from .models import VERSION, BackgroundConfig
from .statistics import covariance_variance, independent_poisson, joint_bootstrap

__all__ = [
    "VERSION",
    "BackgroundConfig",
    "SegmentBackground",
    "analyze_segment",
    "summarize",
    "covariance_variance",
    "independent_poisson",
    "joint_bootstrap",
]
