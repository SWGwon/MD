"""Failure names must describe the source roles actually stored in each row."""

import pytest

from ibd_analysis.background import BackgroundConfig, analyze_segment
from ibd_analysis.background.artifacts import prepared_columns
from ibd_analysis.features import FeatureBuilder
from ibd_analysis.selection import prepare_batch

from .support import acquisition, config, event, fixture


@pytest.mark.parametrize("early_q,late_q,expected", [(22, 22, 8), (12, 12, 16)])
def test_reverse_range_failure_matches_saved_source_role(early_q, late_q, expected):
    raw = fixture([event(0, q=0), event(400, q=early_q), event(440, q=late_q), event(8000, q=0)])
    cfg = config()
    prepared = prepare_batch(
        raw, cfg, FeatureBuilder(acquisition()), scalar_dependency_hash="b" * 64
    )
    result = analyze_segment(
        prepared_columns(prepared),
        raw.segment,
        cfg,
        BackgroundConfig(shifts_ns=(256,), block_ns=8000, bootstrap_replicates=100),
    )
    row = result.tables["reverse"]
    assert row["prompt_entry"].tolist() == [2]
    assert row["delayed_entry"].tolist() == [1]
    # prompt=[10,20), delayed=[15,30): late 22 fails PROMPT only;
    # early 12 fails DELAYED only. Chronological index names cannot swap these.
    assert row["base_failed_mask"].tolist() == [expected]
    assert row["failed_mask"].tolist() == [expected]
    flow = result.summary["controls"]["reverse"]["effective_cutflow"]
    failed_stage = "PROMPT_RANGE" if expected == 8 else "DELAYED_RANGE"
    assert [x["stage"] for x in flow if x["rejected"]] == [failed_stage]
