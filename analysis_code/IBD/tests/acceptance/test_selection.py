import itertools

import numpy as np
import pytest

from ibd_analysis.background import BackgroundConfig, analyze_segment
from ibd_analysis.background.artifacts import prepared_columns
from ibd_analysis.features import FeatureBuilder
from ibd_analysis.selection import prepare_batch

from .oracle import pair_id, reference, tag
from .support import acquisition, config, event, fixture, run


def check(raw, events, cfg, chunks, good=None, unknown=(), checkpoint=None):
    good = [(0, events[-1]["t"])] if good is None else good
    expected = reference(events, cfg.model_dump(mode="json"), good, unknown)
    flows = []
    for chunk in chunks:
        actual, stage = run(raw, cfg, chunk, checkpoint)
        assert set(actual) == set(expected)
        for (p, d), (mask, context, extra, shared) in expected.items():
            row = actual[p, d]
            assert row.pair_id == pair_id(raw.segment.file_sha256, p, d)
            assert row.failed_mask == mask, ((p, d), events, cfg, row, expected[p, d])
            assert row.context == ("complete", "unknown", "truncated")[context]
            assert row.multiplicity_extra_count == (extra if context == 0 else None)
            assert row.shares_event == (shared if context == 0 else None)
        alive = list(expected.values())
        for i, row in enumerate(stage.cutflow[3:]):
            passed = [v for v in alive if not v[0] & (1 << i)]
            assert (row.entered, row.passed, row.rejected + row.unknown) == (
                len(alive),
                len(passed),
                len(alive) - len(passed),
            )
            alive = passed
        flows.append(stage.cutflow)
        assert stage.accepted_count == len(alive)
    assert all(f == flows[0] for f in flows)
    return actual


@pytest.mark.parametrize(
    "s2,s3", list(itertools.product(("no_signal", "signal", "unobserved", "invalid"), repeat=2))
)
def test_truth_table_large_veto_before_main_quality(s2, s3):
    events = [event(0), event(800, main=False, s2=s2, s3=s3), event(816), event(840), event(1600)]
    cfg = config()
    raw = fixture(events)
    actual = check(raw, events, cfg, (1, 3, 5))
    _, stage = run(raw, cfg, 1)
    assert stage.record_counts[("tag_false", "tag_true", "tag_unknown")[tag(s2, s3)]] >= 1
    assert stage.record_counts["main_failed_tag_true"] == (tag(s2, s3) == 1)
    assert bool(actual[2, 3].failed_mask & (1 << 7)) == (tag(s2, s3) == 1)


@pytest.mark.parametrize("seed", range(32))
def test_exhaustive_random_pairs_chunk_gti_unknown(seed, tmp_path):
    rng = np.random.default_rng(seed)
    times = np.r_[0, np.sort(rng.integers(0, 120, 24)) * 8, 1000]
    states = ("no_signal",) * 7 + ("signal", "unobserved", "invalid")
    events = [
        event(
            int(t),
            float(rng.choice([8, 10, 15, 19, 20, 29, 30])),
            bool(rng.integers(0, 5)),
            str(rng.choice(states)),
            str(rng.choice(states)),
        )
        for t in times
    ]
    cfg = config()
    cfg = cfg.validated_replace(
        dt_min_ns=0 if seed % 2 else 16,
        final_selection="all_pairs",
        multiplicity=cfg.multiplicity.validated_replace(
            population="all_source_records" if seed % 3 == 0 else "main_like",
            main_like_window=None if seed % 3 == 0 else cfg.multiplicity.main_like_window,
            max_extra_events=seed % 4,
            after_delayed_ns=0 if seed % 2 else 16,
            shared_event_policy="allow" if seed % 2 else "reject",
        ),
    )
    good = [(0, 480), (560, 1000)] if seed % 4 == 0 else [(0, 1000)]
    unknown = [(312, 336)] if seed % 5 == 0 else []
    if unknown:
        good = [(0, 312), (336, good[0][1]), *good[1:]]
    check(
        fixture(events, good, unknown),
        events,
        cfg,
        (1, 7, 100),
        good,
        unknown,
        tmp_path / "checkpoint.npz",
    )


def test_dt_tie_endpoints_shared_and_part_identity():
    events = [event(t) for t in (0, 800, 800, 816, 880, 1600)]
    cfg = config(final_selection="all_pairs", dt_min_ns=0)
    cfg = cfg.validated_replace(
        veto=cfg.veto.validated_replace(pre_ns=0, post_ns=0),
        multiplicity=cfg.multiplicity.validated_replace(
            max_extra_events=100, shared_event_policy="allow"
        ),
    )
    first = check(fixture(events), events, cfg, (1, 2, 6))
    other = check(fixture(events, sha="8" * 64), events, cfg, (2,))
    assert (1, 2) in first and (1, 4) not in first and (3, 4) in first
    assert not {r.pair_id for r in first.values()} & {r.pair_id for r in other.values()}
    assert all(p != d for p, d in first)


def test_shared_graph_and_earlier_failure_does_not_poison_clean_pair():
    events = [event(0), event(800, q=12), event(816, q=22), event(824, q=22), event(1600)]
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        veto=cfg.veto.validated_replace(pre_ns=0, post_ns=0),
        multiplicity=cfg.multiplicity.validated_replace(max_extra_events=100),
    )
    rows = check(fixture(events), events, cfg, (1, 5))
    assert rows[1, 2].failed_mask == rows[1, 3].failed_mask == 2048
    events[3]["q"] = 31
    rows = check(fixture(events), events, cfg, (1, 5))
    assert rows[1, 2].failed_mask == 0
    assert rows[1, 3].failed_mask == 16  # delayed range only; absent from shared graph


def test_pre_lookahead_post_endpoint_and_truncated_last_tag():
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(
            before_prompt_ns=0,
            after_delayed_ns=0,
            max_extra_events=100,
            shared_event_policy="allow",
        )
    )
    events = [
        event(0),
        event(800),
        event(816),
        event(832, main=False, s3="signal"),
        event(856),
        event(872),
        event(1600),
    ]
    rows = check(fixture(events), events, cfg, (1, 2, 7))
    assert rows[1, 2].failed_mask == 128  # future mu=832 starts veto at 816
    assert rows[4, 5].failed_mask == 0  # t=856 is excluded stop endpoint
    events = events[:4]
    rows = check(fixture(events), events, cfg, (1, 4))
    assert rows[1, 2].context == "truncated"
    assert rows[1, 2].failed_mask & 512


@pytest.mark.parametrize("seed", range(12))
def test_shift_and_forward_against_literal_oracle(seed):
    rng = np.random.default_rng(seed)
    events = (
        [event(0)]
        + [
            event(
                int(t) * 8,
                float(rng.choice([12, 16, 24])),
                bool(rng.integers(0, 5)),
                str(rng.choice(["no_signal"] * 8 + ["signal", "invalid"])),
            )
            for t in sorted(rng.choice(np.arange(20, 240), 30, replace=False))
        ]
        + [event(2048)]
    )
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(
            shared_event_policy="allow", max_extra_events=seed % 3
        )
    )
    good = [(0, 400), (416, 960), (1024, 2048)]
    unknown = [(400, 416)]
    blocks = good
    raw = fixture(events, good, unknown)
    prepared = prepare_batch(
        raw, cfg, FeatureBuilder(acquisition()), scalar_dependency_hash="b" * 64
    )
    result = analyze_segment(
        prepared_columns(prepared),
        raw.segment,
        cfg,
        BackgroundConfig(shifts_ns=(-256, 256), block_ns=8192, bootstrap_replicates=100),
    )
    for shift in (0, -256, 256):
        expected = reference(events, cfg.model_dump(mode="json"), good, unknown, shift, blocks)
        table = result.tables["forward" if shift == 0 else f"shift_{shift}"]
        actual = {
            (int(p), int(d)): (int(mask), int(ctx), int(extra), bool(shared))
            for p, d, mask, ctx, extra, shared in zip(
                table["prompt_entry"],
                table["delayed_entry"],
                table["failed_mask"],
                table["context"],
                table["multiplicity_extra_count"],
                table["shares_event"],
                strict=True,
            )
        }
        assert actual == {key: tuple(value) for key, value in expected.items()}
