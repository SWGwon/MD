import itertools
from fractions import Fraction

import numpy as np
import pytest

from ibd_analysis.background import BackgroundConfig, analyze_segment, summarize
from ibd_analysis.background.artifacts import prepared_columns
from ibd_analysis.background.geometry import band_area, observed_geometry, opportunities
from ibd_analysis.background.statistics import (
    covariance_variance,
    independent_poisson,
    joint_bootstrap,
)
from ibd_analysis.features import FeatureBuilder
from ibd_analysis.selection import prepare_batch
from ibd_analysis.selection.pairs import PairEvaluator
from ibd_analysis.selection.veto import tag_codes

from .support import acquisition, config, event, fixture


def rectangle_band(rectangle, low, high):
    """Exact rational polygon clipping, independent of lag-overlap integration."""
    a, b, c, d = map(Fraction, rectangle)
    poly = [(a, c), (b, c), (b, d), (a, d)]
    for sign, bound in ((1, low), (-1, -high)):
        out = []
        for v, w in zip(poly, poly[1:] + poly[:1]):
            fv, fw = sign * (v[1] - v[0]) - bound, sign * (w[1] - w[0]) - bound
            if fv >= 0:
                out.append(v)
            if (fv >= 0) != (fw >= 0):
                t = fv / (fv - fw)
                out.append((v[0] + t * (w[0] - v[0]), v[1] + t * (w[1] - v[1])))
        poly = out
        if not poly:
            return Fraction(0)
    return abs(sum(v[0] * w[1] - w[0] * v[1] for v, w in zip(poly, poly[1:] + poly[:1]))) / 2


@pytest.mark.parametrize("offset", (0, 10**15))
def test_opportunity_exact_polygon(offset):
    a = np.array([[0, 40], [60, 100]], dtype=np.int64) + offset
    b = np.array([[10, 50], [75, 120]], dtype=np.int64) + offset
    for lo, hi in ((0, 20), (16, 80), (-40, -10)):
        expected = sum(rectangle_band((*x, *y), lo, hi) for x in a.tolist() for y in b.tolist())
        assert band_area(a, b, lo, hi) == pytest.approx(
            float(expected) / 1e18, rel=2e-15, abs=1e-30
        )


def test_union_and_source_shift_opportunity_hand_counts():
    events = [
        event(0),
        event(200, s2="signal"),
        event(216, main=False, s3="signal"),
        event(400),
        event(1000),
    ]
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(
            shared_event_policy="allow",
            max_extra_events=100,
            before_prompt_ns=0,
            after_delayed_ns=0,
        )
    )
    raw = fixture(events)
    prepared = prepare_batch(
        raw, cfg, FeatureBuilder(acquisition()), scalar_dependency_hash="b" * 64
    )
    records = prepared_columns(prepared)
    records["tag"] = tag_codes(records["signal_ch2"], records["signal_ch3"])
    ev = PairEvaluator(records, raw.segment, cfg)
    _, clean, exposure = observed_geometry(ev)
    # [184,224) union [200,240) = [184,240), length 56 (not 80).
    assert exposure.observed_veto_excluded_s == 56 / 1e9
    assert exposure.analysis_exposure_s == 944 / 1e9
    assert exposure.daq_live_time_s is None
    assert exposure.pair_acceptance.status == "unvalidated"
    # Full observation needs prompt >=24, delayed <=983; clean endpoints.
    p = [(24, 184), (240, 1000)]
    d = [(0, 184), (240, 983)]
    # Original delayed also needs [24,983); moving by +256 gives [-232,-72),[-16,727).
    shifted_d = [(0, 184), (240, 727)]
    expect = [
        sum(rectangle_band((*x, *y), 16, 80) for x in p for y in target) / 10**18
        for target in (d, shifted_d)
    ]
    np.testing.assert_allclose(
        opportunities(clean, 0, 1000, ev, (256,)),
        [float(v) for v in expect],
        rtol=2e-15,
        atol=1e-30,
    )


def test_covariance_and_joint_bootstrap_against_exhaustive_distribution():
    counts = np.array([[3, 8, 8], [5, 4, 4], [2, 12, 12]], dtype=float)
    weights = np.array([[8, 10, 10], [2, 8, 8], [6, 3, 3]], dtype=float)
    blocks = [
        dict(segment_id="synthetic", counts=c.tolist(), rate_weighted_opportunities=w.tolist())
        for c, w in zip(counts, weights, strict=True)
    ]
    distribution = []
    for draw in itertools.product(range(3), repeat=3):
        c = counts[list(draw)].sum(axis=0)
        w = weights[list(draw)].sum(axis=0)
        alpha = w[0] / (w[1] + w[2])
        control = c[1] + c[2]
        distribution.append([c[0], control, alpha, c[0] - alpha * control])
    distribution = np.array(distribution)
    expected = np.cov(distribution, rowvar=False, ddof=0)
    result = joint_bootstrap(blocks, replicates=100000, seed=707)
    # Locked Monte Carlo accuracy for sampling 27 equally likely resamples.
    np.testing.assert_allclose(result["covariance"], expected[:3, :3], rtol=0.025, atol=1e-5)
    assert result["variance"] == pytest.approx(expected[3, 3], rel=0.025)
    cov = np.array(result["count_covariance"])
    assert cov[1, 2] == cov[1, 1] == cov[2, 2]  # identical shifts are fully correlated
    c = np.array([[9.0, 2.0, 0.1], [2.0, 16.0, 0.2], [0.1, 0.2, 0.04]])
    # (1,-1/2,-10) C (1,-1/2,-10)^T = 15 exactly.
    assert covariance_variance(c, 0.5, 10) == 15
    independent = independent_poisson(
        3,
        20,
        0.5,
        alpha_variance=0.01,
        independence_evidence="synthetic independent counts and externally measured alpha",
    )
    assert independent["excess"] == -7 and independent["variance"] == 12
    assert not joint_bootstrap(blocks[:1], replicates=100, seed=707)["available"]


def test_independent_poisson_and_exact_injection(tmp_path):
    cfg = config(final_selection="all_pairs", dt_min_ns=5000, dt_max_ns=200000)
    cfg = cfg.validated_replace(
        prompt=cfg.prompt.validated_replace(low=10, high=14),
        delayed=cfg.delayed.validated_replace(low=20, high=24),
        veto=cfg.veto.validated_replace(pre_ns=0, post_ns=0),
        multiplicity=cfg.multiplicity.validated_replace(
            before_prompt_ns=0,
            after_delayed_ns=0,
            max_extra_events=100000,
            shared_event_policy="allow",
        ),
    )
    bg = BackgroundConfig(
        shifts_ns=(1000000, 2000000), block_ns=2_000_000_000, bootstrap_replicates=100, seed=707
    )
    fs, excess, variance = [], [], []
    for seed in range(128):
        rng = np.random.default_rng(7000 + seed)
        facts = [event(0, q=0, main=False), event(20_000_000_000, q=0, main=False)]
        # Independent Poisson N and conditional uniform arrival coordinates.
        for rate, q in ((120, 12), (100, 22)):
            arrivals = rng.uniform(0, 20, rng.poisson(rate * 20))
            facts.extend(event(int(t * 1e9) // 8 * 8, q=q) for t in arrivals)
        facts.sort(key=lambda e: e["t"])
        raw = fixture(facts)
        prepared = prepare_batch(
            raw, cfg, FeatureBuilder(acquisition()), scalar_dependency_hash="b" * 64
        )
        result = analyze_segment(prepared_columns(prepared), raw.segment, cfg, bg)
        b = summarize([result], cfg, bg, provenance={"independent_seed": 7000 + seed})[
            "backgrounds"
        ][0]
        fs.append(b.on_count if hasattr(b, "on_count") else b["on_count"])
        excess.append(b["excess"])
        variance.append(b["variance"])
        assert b["status"] == "unvalidated"
    # Analytic area of ten 2s rectangles cut by 5--200us band, right context=1ns.
    per_trial = 120 * 100 * 10 * ((2_000_000_000 - 1) * 195000 - (200000**2 - 5000**2) / 2) / 1e18
    assert abs(sum(fs) - 128 * per_trial) < 4 * np.sqrt(128 * per_trial)
    sem = np.std(excess, ddof=1) / np.sqrt(128)
    assert abs(np.mean(excess)) < 4 * sem
    # This is a check of implementation under known independent singles, not
    # a claim of real-data acceptance or exact bootstrap confidence coverage.
    import json
    from pathlib import Path

    Path("docs/validation/S07_poisson.json").write_text(
        json.dumps(
            dict(
                trials=128,
                known_forward=128 * per_trial,
                observed_forward=sum(fs),
                mean_excess=float(np.mean(excess)),
                ensemble_sem=float(sem),
                ensemble_variance=float(np.var(excess, ddof=1)),
                mean_bootstrap_variance=float(np.mean(variance)),
            ),
            indent=2,
        )
        + "\n"
    )
    # Eight separated disjoint-role injections: exact F=8, no shifted pair.
    facts = [event(0, q=0, main=False)]
    for k in range(8):
        facts.extend(
            [
                event((k + 1) * 1_000_000_000 + 123456, q=12),
                event((k + 1) * 1_000_000_000 + 163456, q=22),
            ]
        )
    facts.append(event(20_000_000_000, q=0, main=False))
    raw = fixture(facts)
    prepared = prepare_batch(
        raw, cfg, FeatureBuilder(acquisition()), scalar_dependency_hash="b" * 64
    )
    result = analyze_segment(prepared_columns(prepared), raw.segment, cfg, bg)
    assert result.summary["matched_forward_count"] == 8
    assert all(result.summary["controls"][f"shift_{s}"]["count"] == 0 for s in bg.shifts_ns)
