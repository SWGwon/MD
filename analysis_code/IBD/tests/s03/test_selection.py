import itertools

import numpy as np
import pytest

from ibd_analysis.contracts import CutFlag, TimeInterval
from ibd_analysis.selection import SelectionStage, iter_tags, select_batches, veto_intervals
from ibd_analysis.timebase import apply_exclusions

from .oracle import exhaustive
from .support import batch, builder, config, prepare, run, slices


def compare_oracle(raw, cfg, size):
    truth = exhaustive(prepare(raw, cfg), cfg)
    rows, stage = run(raw, cfg, size)
    assert len(rows) == len({r.pair_id for r in rows}) == len(truth)
    assert {r.pair_id for r in rows} == set(truth)
    assert {r.pair_id for r in rows if r.selection_state == "accepted"} == {
        k for k, v in truth.items() if v["mask"] == 0
    }
    for r in rows:
        expected = truth[r.pair_id]
        assert r.failed_mask == expected["mask"]
        assert r.context == expected["context"]
        assert r.multiplicity_extra_count == expected["extra"]
        assert r.shares_event == expected["shares"]
    return rows, stage


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize(
    "population,shared",
    tuple(itertools.product(("main_like", "all_source_records"), ("reject", "allow"))),
)
def test_random_exhaustive_oracle_and_chunk_invariance(seed, population, shared):
    rng = np.random.default_rng(seed)
    times = np.r_[0, np.cumsum(rng.integers(0, 15, 45)) * 8, 8000]
    changes = {
        "PulseHeight_CH2": {i: 50 for i in rng.choice(46, 3, replace=False)},
        "PulseHeight_CH3": {i: 1000 for i in rng.choice(46, 3, replace=False)},
        "ChannelMask": {int(rng.integers(1, 46)): 11},
        "Charge_CH0": {int(rng.integers(1, 46)): -1},
    }
    raw = batch(times, changes=changes)
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(
            population=population,
            main_like_window=cfg.prompt if population == "main_like" else None,
            max_extra_events=2,
            shared_event_policy=shared,
        )
    )
    baseline = None
    for size in (1, 7, 19, 1000):
        rows, stage = compare_oracle(raw, cfg, size)
        signature = (
            [r.to_json() for r in rows],
            stage.cutflow,
            stage.fail_counts.tolist(),
            stage.union,
        )
        if baseline is None:
            baseline = signature
        assert signature == baseline


@pytest.mark.parametrize("ch", (2, 3))
def test_all_source_tags_survive_main_cuts_and_saturation(ch):
    raw = batch(
        [0, 800, 808, 848, 1600],
        changes={
            f"PulseHeight_CH{ch}": {1: 1000},
            "PulseHeight_CH0": {1: 1000},
            "Charge_CH0": {1: -100},
        },
    )
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(
            shared_event_policy="allow", max_extra_events=99
        )
    )
    tags = list(iter_tags(prepare(raw, cfg)))
    assert tags[1].state == "true"
    assert tags[1].context == "complete"
    rows, stage = compare_oracle(raw, cfg, 1)
    clean = next(r for r in rows if r.prompt.entry_index == 2 and r.delayed.entry_index == 3)
    assert clean.failed_mask & CutFlag.OBSERVED_VETO_WINDOW
    assert clean.prompt_since_observed_muon_ns == 8
    assert stage.record_counts["main_failed_tag_true"] == 1


@pytest.mark.parametrize("s2,s3", tuple(itertools.product(range(4), repeat=2)))
def test_or_all_states(s2, s3):
    from ibd_analysis.selection import tag_codes

    expected = 1 if 1 in (s2, s3) else (0 if s2 == s3 == 0 else 2)
    assert tag_codes(np.array([s2]), np.array([s3]))[0] == expected


def test_interval_union_and_exact_endpoints():
    raw = batch([0, 80, 96, 160, 240])
    intervals = veto_intervals(np.array([80, 96, 160]), raw.segment, 16, 32)
    assert [(x.start_ns, x.stop_ns) for x in intervals] == [(64, 128), (144, 192)]
    from ibd_analysis.selection import window_membership

    t = np.array([63, 64, 127, 128, 143, 144, 191, 192], dtype=np.int64)
    assert window_membership(t, np.array([80, 96, 160]), 16, 32).tolist() == [
        False,
        True,
        True,
        False,
        False,
        True,
        True,
        False,
    ]
    assert not window_membership(t, np.array([80]), 0, 0).any()
    seg = apply_exclusions(
        raw.segment, bad_intervals=(TimeInterval(start_ns=88, stop_ns=104, reason="DQ"),)
    )
    assert [(i.start_ns, i.stop_ns) for i in veto_intervals(np.array([80, 96]), seg, 16, 32)] == [
        (64, 88),
        (104, 128),
    ]


def test_future_tag_lookahead_across_chunk_and_last_record():
    raw = batch([0, 800, 840, 856], changes={"PulseHeight_CH3": {3: 100}})
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(shared_event_policy="allow")
    )
    rows, _ = compare_oracle(raw, cfg, 2)
    r = next(r for r in rows if r.prompt.entry_index == 1 and r.delayed.entry_index == 2)
    assert r.failed_mask & CutFlag.OBSERVED_VETO_WINDOW  # 856-16 = 840 inclusive
    assert r.context == "truncated"


def test_unknown_is_not_no_signal_and_true_dominates():
    raw = batch(
        [0, 800, 808, 848, 1600], changes={"ChannelMask": {1: 11}, "PulseHeight_CH3": {2: 50}}
    )
    cfg = config()
    tags = list(iter_tags(prepare(raw, cfg)))
    assert tags[0].state == "false" and tags[0].context == "complete"
    assert tags[1].state == "unknown" and tags[2].state == "true"
    rows, _ = compare_oracle(raw, cfg, 2)
    assert any(r.failed_mask & CutFlag.VETO_UNKNOWN for r in rows)


@pytest.mark.parametrize("kind", ("bad", "unknown", "empty"))
def test_context_segment_gti_and_damage(kind):
    raw = batch([0, 800, 840, 1600])
    if kind == "empty":
        seg = raw.segment.validated_replace(good_intervals=())
    else:
        seg = apply_exclusions(
            raw.segment,
            **{
                f"{'stream_unknown' if kind == 'unknown' else 'bad'}_intervals": (
                    TimeInterval(start_ns=816, stop_ns=824, reason=kind),
                )
            },
        )
    raw = type(raw)(seg, 0, 4, raw.columns)
    rows, _ = compare_oracle(raw, config(), 1)
    assert all(r.context == "truncated" for r in rows)
    assert all(r.failed_mask & CutFlag.CONTEXT_TRUNCATED for r in rows)
    if kind == "unknown":
        assert all(r.failed_mask & CutFlag.VETO_UNKNOWN for r in rows)


def test_shared_events_rejected_simultaneously_not_greedy():
    raw = batch([0, 800, 840, 880, 1600])
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(max_extra_events=99)
    )
    rows, _ = compare_oracle(raw, cfg, 1)
    assert len(rows) == 2
    assert all(r.failed_mask == CutFlag.SHARED_EVENT and r.shares_event for r in rows)
    allow = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(shared_event_policy="allow")
    )
    assert all(r.selection_state == "accepted" for r in run(raw, allow, 2)[0])


def test_half_open_multiplicity_subtracts_only_present_sources():
    raw = batch([0, 800, 840, 880, 1600])
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(
            before_prompt_ns=0, after_delayed_ns=0, shared_event_policy="allow"
        )
    )
    rows, _ = compare_oracle(raw, cfg, 1)
    assert all(r.multiplicity_extra_count == 0 for r in rows)
    assert all(r.selection_state == "accepted" for r in rows)


def test_equal_ttt_dt_zero_ties_and_uint64():
    raw = batch([0, 800, 800, 816, 880, 1600])
    cfg = config(dt_min_ns=0, final_selection="all_pairs")
    cfg = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(
            shared_event_policy="allow", max_extra_events=99
        )
    )
    rows, _ = compare_oracle(raw, cfg, 1)
    assert any(r.dt_ns == 0 for r in rows)
    assert all(r.prompt.entry_index < r.delayed.entry_index for r in rows)
    assert not any(r.dt_ns == 80 for r in rows)


def test_checkpoint_future_halo_and_dependency_rejection(tmp_path):
    raw = batch([0, 800, 840, 1200, 1600, 1640, 2400], changes={"PulseHeight_CH2": {3: 100}})
    cfg = config()
    rows, stage = run(raw, cfg, 2)
    resumed, final = run(raw, cfg, 2, checkpoint=tmp_path / "stage.npz")
    assert rows == resumed and stage.cutflow == final.cutflow and stage.union == final.union
    prov = prepare(raw, cfg).provenance
    prov["settings"]["baseline_bounds"] = [{"channel": 2, "low_adc": 0, "high_adc": 900}]
    with pytest.raises(ValueError, match="stale checkpoint"):
        SelectionStage.restore(tmp_path / "stage.npz", expected_provenance=prov)


def test_segment_resets_no_pairs_or_history_carry_and_incomplete_rejected():
    cfg = config()
    first = batch([0, 800, 840, 1600], changes={"PulseHeight_CH2": {3: 100}})
    second = batch([0, 800, 840, 1600], sha="b" * 64)
    all_rows = [
        r
        for block in select_batches(
            [prepare(s, cfg) for raw in (first, second) for s in slices(raw, 2)]
        )
        for r in block.iter_candidates()
    ]
    assert all_rows == run(first, cfg, 2)[0] + run(second, cfg, 2)[0]
    assert all(
        r.prompt_since_observed_muon_ns is None
        for r in all_rows
        if r.segment_id == second.segment.segment_id
    )
    with pytest.raises(ValueError, match="incomplete"):
        list(select_batches([prepare(next(slices(first, 2)), cfg)]))
    prepared = prepare(next(slices(first, 2)), cfg)
    stage = SelectionStage(first.segment, cfg, prepared.provenance)
    stage.feed(prepared)
    with pytest.raises(ValueError, match="gap, duplicate"):
        stage.feed(prepared)


def test_sidecar_roundtrip_and_execution_identity():
    from ibd_analysis.features import FeatureSettings
    from ibd_analysis.features.settings import BaselineBounds
    from ibd_analysis.selection import restore_settings

    raw = batch([0, 800, 840, 1600])
    cfg = config()
    default = prepare(raw, cfg)
    changed = prepare(
        raw,
        cfg,
        builder(
            settings=FeatureSettings(
                baseline_bounds=(
                    BaselineBounds(channel=2, low_adc=0, high_adc=900, reason="synthetic DQ"),
                )
            )
        ),
    )
    assert default.execution_id != changed.execution_id
    rc, acq, settings = restore_settings(changed.provenance)
    assert rc == cfg and settings == builder(settings=settings).settings
    assert acq == builder().acquisition


def test_union_halo_crosses_gti_gap_without_bridging_bad_time():
    raw = batch([0, 800, 808, 840, 1600], changes={"PulseHeight_CH2": {1: 100, 2: 100}})
    seg = apply_exclusions(
        raw.segment, bad_intervals=(TimeInterval(start_ns=816, stop_ns=824, reason="DQ"),)
    )
    raw = type(raw)(seg, 0, 5, raw.columns)
    cfg = config()
    a = run(raw, cfg, 1)[1].union
    b = run(raw, cfg, 100)[1].union
    assert a == b == [[784, 816], [824, 832]]


def test_zero_holdoff_still_rejects_same_record_and_normal_trigger_gaps_are_known():
    raw = batch(
        [0, 8_000_000, 8_000_040, 16_000_000, 16_000_040, 24_000_000],
        changes={"PulseHeight_CH3": {1: 100}, "ChannelMask": {1: 11}},
    )
    cfg = config()
    cfg = cfg.validated_replace(veto=cfg.veto.validated_replace(pre_ns=0, post_ns=0))
    rows, stage = compare_oracle(raw, cfg, 1)
    vetoed = next(r for r in rows if r.prompt.entry_index == 1)
    clean = next(r for r in rows if r.prompt.entry_index == 3)
    assert vetoed.prompt_tag == "true" and vetoed.failed_mask & CutFlag.SAME_RECORD_TAG
    assert not vetoed.failed_mask & CutFlag.OBSERVED_VETO_WINDOW
    assert clean.context == "complete" and clean.selection_state == "accepted"
    assert clean.prompt_since_observed_muon_ns == 8_000_000
    assert stage.union == []


@pytest.mark.parametrize("channel", (2, 3))
def test_nonfinite_veto_is_unknown_but_other_valid_signal_survives(channel):
    other = 5 - channel
    raw = batch([0, 800, 840, 1600], changes={f"PulseHeight_CH{channel}": {1: np.nan}})
    assert list(iter_tags(prepare(raw, config())))[1].state == "unknown"
    a = dict(raw.columns)
    a[f"PulseHeight_CH{other}"] = a[f"PulseHeight_CH{other}"].copy()
    a[f"PulseHeight_CH{other}"][1] = 2000
    changed = type(raw)(raw.segment, 0, 4, a)
    assert list(iter_tags(prepare(changed, config())))[1].state == "true"


def test_large_pre_post_and_multiplicity_windows_preserve_halo():
    raw = batch(
        [0, 800, 840, 9000, 10000, 10040, 13000, 16000], changes={"PulseHeight_CH3": {3: 100}}
    )
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        veto=cfg.veto.validated_replace(pre_ns=9000, post_ns=4000),
        multiplicity=cfg.multiplicity.validated_replace(
            before_prompt_ns=8000,
            after_delayed_ns=2000,
            max_extra_events=99,
            shared_event_policy="allow",
        ),
    )
    a = compare_oracle(raw, cfg, 1)
    b = compare_oracle(raw, cfg, 999)
    assert a[0] == b[0] and a[1].cutflow == b[1].cutflow


def test_pre_veto_requires_inclusive_future_endpoint_context():
    raw = batch([0, 800, 840, 856])
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        veto=cfg.veto.validated_replace(pre_ns=16, post_ns=0),
        multiplicity=cfg.multiplicity.validated_replace(
            before_prompt_ns=0, after_delayed_ns=0, shared_event_policy="allow", max_extra_events=99
        ),
    )
    rows, _ = compare_oracle(raw, cfg, 2)
    r = next(r for r in rows if r.prompt.entry_index == 1 and r.delayed.entry_index == 2)
    assert r.context == "truncated"
    assert r.failed_mask & CutFlag.CONTEXT_TRUNCATED
