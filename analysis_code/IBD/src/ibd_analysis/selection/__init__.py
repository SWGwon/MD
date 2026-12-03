"""S03 observed veto, bounded pair selection and stage state. No background inference."""

from .inputs import VERSION, SelectionInput, prepare_batch, restore_settings
from .pairs import ALL_CUTS, PairBlock
from .profiles import exploratory_profile, legacy_inband_profile
from .stage import SelectionStage, select_batches
from .veto import iter_tags, tag_codes, veto_intervals, window_membership

__all__ = [
    "VERSION",
    "ALL_CUTS",
    "SelectionInput",
    "prepare_batch",
    "restore_settings",
    "PairBlock",
    "SelectionStage",
    "select_batches",
    "exploratory_profile",
    "legacy_inband_profile",
    "iter_tags",
    "tag_codes",
    "veto_intervals",
    "window_membership",
]
