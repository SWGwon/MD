import numpy as np
import pytest

from ibd_analysis.contracts import ArtifactRef, CutFlag, content_hash
from ibd_analysis.selection import SelectionStage, legacy_inband_profile, prepare_batch
from ibd_analysis.selection.legacy import legacy_forward_profile, prepare_legacy_forward

from .support import batch, builder, config, prepare, run, slices


class SyntheticLegacy:
    """Explicit synthetic provenance, never advertised as verified historical data."""

    artifact = ArtifactRef(path="synthetic://legacy", sha256="c" * 64, format="npz")
    dependency_hash = "d" * 64

    def signals_for(self, segment_id, columns, veto):
        return {
            ch: np.where(columns[f"PulseHeight_CH{ch}"] >= 30, 1, 0).astype(np.uint8)
            for ch in (2, 3)
        }


def test_legacy_requires_own_profile_and_s02_evidence():
    raw = batch([0, 800, 840, 1600])
    with pytest.raises(ValueError, match="legacy mode requires"):
        prepare(raw, legacy_inband_profile())
    with pytest.raises(ValueError, match="legacy_inband_veto"):
        config().validated_replace(purpose="legacy_reproduction")
    prov = prepare(raw, config()).provenance
    with pytest.raises(ValueError, match="provenance/config"):
        SelectionStage(raw.segment, legacy_forward_profile(), prov)


def test_legacy_strict_post200us_and_prompt_edges_remain_separate():
    # old: since tag ==200000 rejected, ==200008 passes; ±11 ms prompt gate inclusive.
    times = [0, 10_800_000, 11_000_000, 11_000_008, 11_020_000, 30_000_000]
    raw = batch(times, changes={"PulseHeight_CH2": {1: 100}})
    cfg = legacy_forward_profile()
    b = builder(legacy_signals=SyntheticLegacy())
    got = []
    stage = None
    for chunk in slices(raw, 2):
        prepared = prepare_legacy_forward(
            chunk, b, scalar_dependency_hash=content_hash("synthetic source")
        )
        if stage is None:
            stage = SelectionStage(raw.segment, cfg, prepared.provenance)
        stage.feed(prepared)
        got.extend(r for block in stage.drain() for r in block.iter_candidates())
    stage.require_complete()
    equal = next(r for r in got if r.prompt.entry_index == 2 and r.delayed.entry_index == 4)
    later = next(r for r in got if r.prompt.entry_index == 3 and r.delayed.entry_index == 4)
    assert equal.failed_mask & CutFlag.OBSERVED_VETO_WINDOW
    assert later.selection_state == "accepted"
    assert later.multiplicity_extra_count == 1  # isolated is annotation only
    modern = legacy_inband_profile()
    modern_rows = run(raw, modern, 2, b)[0]
    equal_modern = next(
        r for r in modern_rows if r.prompt.entry_index == 2 and r.delayed.entry_index == 4
    )
    assert not equal_modern.failed_mask & CutFlag.OBSERVED_VETO_WINDOW


def test_legacy_baseline_region_peak_fails_extra_qa():
    raw = batch(
        [0, 12_000_000, 12_020_000, 30_000_000],
        changes={
            "PulseStart_T0_CH0": {1: 500},
            "PulseStart_T0_CH1": {1: 500},
        },
    )
    b = builder(legacy_signals=SyntheticLegacy())
    generic = prepare_batch(
        raw, legacy_inband_profile(), b, scalar_dependency_hash=content_hash("synthetic")
    )
    old = prepare_legacy_forward(raw, b, scalar_dependency_hash=content_hash("synthetic"))
    assert generic.main_pass[1] and not old.main_pass[1]
