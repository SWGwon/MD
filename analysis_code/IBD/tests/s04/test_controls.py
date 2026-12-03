import numpy as np
import pytest

from ibd_analysis.background import BackgroundConfig, analyze_segment, summarize
from ibd_analysis.contracts import CutFlag, TimeInterval
from ibd_analysis.selection.pairs import PairEvaluator
from ibd_analysis.selection.veto import tag_codes
from tests.s04.support import setup


def bg(**kwargs):
    return BackgroundConfig(
        shifts_ns=(400, 800),
        block_ns=16000,
        bootstrap_replicates=100,
        post_muon_min_ns=24,
        post_muon_max_ns=200,
        **kwargs,
    )


def test_shift_source_qc_veto_target_and_multiplicity():
    times = [0, 160, 200, 240, 560, 600, 640, 800, 16000, 32000]
    q = [0, 1500, 3500, 0, 3500, 3500, 3500, 0, 0, 0]
    a, s, c = setup(times, q, tags=(3,))
    c = c.validated_replace(veto=c.veto.validated_replace(pre_ns=16, post_ns=32))
    result = analyze_segment(a, s, c, bg())
    table = result.tables["shift_400"]
    k = np.flatnonzero((table["prompt_entry"] == 1) & (table["delayed_entry"] == 5))[0]
    assert table["accepted"][k]  # original 600 -> virtual 200, away from tag at 240
    k = np.flatnonzero((table["prompt_entry"] == 1) & (table["delayed_entry"] == 6))
    assert not len(k)  # dt==80 upper endpoint excluded
    # Original delayed veto survives even when shifted position is clean.
    b = {k: v.copy() for k, v in a.items()}
    b["signal_ch2"][4] = 1
    c2 = c.validated_replace(veto=c.veto.validated_replace(post_ns=80))
    result2 = analyze_segment(b, s, c2, bg())
    table2 = result2.tables["shift_400"]
    k = np.flatnonzero((table2["prompt_entry"] == 1) & (table2["delayed_entry"] == 5))[0]
    assert table2["base_failed_mask"][k] & int(CutFlag.OBSERVED_VETO_WINDOW)
    # QC is inherited from the source, never recomputed from shifted surroundings.
    b["main_pass"][5] = False
    result3 = analyze_segment(b, s, c2, bg())
    assert result3.tables["shift_400"]["base_failed_mask"][k] & int(CutFlag.MAIN_QUALITY)


def test_reverse_roles_and_muon_diagnostics():
    a, s, c = setup(
        [0, 3160, 3200, 3400, 3440, 3600, 3640, 16000, 32000],
        [0, 3500, 1500, 1500, 3500, 1500, 3500, 0, 0],
        tags=(3,),
    )
    c = c.validated_replace(veto=c.veto.validated_replace(post_ns=300))
    r = analyze_segment(a, s, c, bg())
    assert r.summary["controls"]["reverse"]["count"] == 1
    reverse = r.tables["reverse"]
    assert (reverse["signed_source_dt_ns"][reverse["accepted"]] < 0).all()
    assert r.summary["controls"]["muon_tagged"]["count"] == 1
    # same-record tag explicitly excluded from post-muon; tag remains before main cuts.
    assert r.summary["controls"]["post_muon"]["count"] == 0  # since=200 is upper excluded
    tagged = r.tables["muon_tagged"]
    assert np.any(tagged["accepted"] & (tagged["base_failed_mask"] != 0))


def test_overlapping_veto_gti_empty_and_unknown():
    good = (
        TimeInterval(start_ns=0, stop_ns=800, reason="a"),
        TimeInterval(start_ns=1200, stop_ns=32000, reason="b"),
    )
    a, s, c = setup(
        [0, 160, 200, 240, 600, 640, 1200, 1600, 32000],
        [0, 1500, 3500, 3500, 3500, 3500, 1500, 3500, 0],
        tags=(1, 2),
        good=good,
    )
    c = c.validated_replace(veto=c.veto.validated_replace(pre_ns=16, post_ns=80))
    r = analyze_segment(a, s, c, bg())
    assert r.exposure.observed_veto_excluded_s == pytest.approx(136e-9)
    assert r.exposure.good_time_s == pytest.approx(31600e-9)
    assert r.exposure.daq_live_time_s is None
    for table in r.tables.values():
        assert not (table["accepted"] & table["boundary_rejected"]).any()
    empty = analyze_segment(a, s.validated_replace(good_intervals=()), c, bg())
    assert empty.exposure.analysis_exposure_s == 0
    assert all(x["count"] == 0 for x in empty.summary["controls"].values())


def test_same_source_reuse_and_isolated_never_validated():
    times = [0, 160, 200, 600, 1000, 16000, 32000]
    a, s, c = setup(times, [0, 1500, 3500, 3500, 3500, 0, 0], isolated=True)
    r = analyze_segment(a, s, c, bg())
    # The true delayed at 200 becomes an extra in the shifted local window.
    assert r.summary["controls"]["shift_400"]["count"] == 0
    unrestricted = c.validated_replace(
        final_selection="all_pairs",
        multiplicity=c.multiplicity.validated_replace(
            max_extra_events=2**50, shared_event_policy="allow"
        ),
    )
    allpairs = analyze_segment(a, s, unrestricted, bg())
    assert allpairs.summary["shared_unique_events_between_shifts"][0][1] >= 1
    summary = summarize([r], c, bg(), provenance={"kind": "synthetic"})
    assert summary["backgrounds"][0]["status"] == "unvalidated"
    assert any("multiplicity" in x for x in summary["unvalidated_reasons"])
    assert summary["reactor_state"] == "unknown"
    assert summary["backgrounds"][1]["alpha"] is None


@pytest.mark.parametrize("seed", range(10))
def test_shifted_pair_against_independent_local_transplant_selector(seed):
    rng = np.random.default_rng(seed)
    t = np.r_[0, np.sort(rng.choice(np.arange(8, 16000, 8), 220, replace=False)), 32000]
    a, s, c = setup(t, rng.choice([0.0, 1500.0, 3500.0], len(t)), isolated=True)
    r = analyze_segment(a, s, c, bg())
    # Independently build a complete time-sorted counterfactual stream per pair,
    # moving the actual delayed record, then call unchanged forward entry point.
    # This checks vector geometry/multiplicity against physical stream transplantation.
    for name in ("shift_400", "shift_800"):
        table = r.tables[name]
        shift = int(name.split("_")[1])
        for k in range(len(table["prompt_entry"])):
            p, d = int(table["prompt_entry"][k]), int(table["delayed_entry"][k])
            view = {key: val.copy() for key, val in a.items()}
            view["local_ns"][d] -= shift
            order = np.argsort(view["local_ns"], kind="stable")
            view = {key: val[order] for key, val in view.items()}
            view["tag"] = tag_codes(view["signal_ch2"], view["signal_ch3"])
            ev = PairEvaluator(view, s, c)
            pi, di = int(np.flatnonzero(order == p)[0]), int(np.flatnonzero(order == d)[0])
            indices, mask, context, extra = ev.evaluate(pi)
            index = int(np.flatnonzero(indices == di)[0])
            assert table["base_failed_mask"][k] == mask[index]
            assert table["multiplicity_extra_count"][k] == extra[index]
