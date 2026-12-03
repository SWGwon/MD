import numpy as np
import pytest

from ibd_analysis.background import BackgroundConfig, analyze_segment, summarize
from tests.s04.support import poisson, setup


def test_independent_poisson_expected_accidentals_and_variance():
    counts, excess, variances, expected = [], [], [], []
    bg = BackgroundConfig(block_ns=10_000_000_000, bootstrap_replicates=400)
    for seed in range(128):
        a, s, c = poisson(seed, seconds=100, rate_p=150, rate_d=120)
        r = analyze_segment(a, s, c, bg)
        result = summarize([r], c, bg, provenance={"synthetic_seed": seed})
        counts.append(r.summary["controls"]["forward"]["count"])
        # Independent known rates times integrated opportunity, not observed singles fit.
        expected.append(150 * 120 * sum(b["opportunity_s2"][0] for b in r.blocks))
        excess.append(result["backgrounds"][0]["excess"])
        variances.append(result["backgrounds"][0]["variance"])
    expected = sum(expected)
    assert abs(sum(counts) - expected) < 4 * np.sqrt(expected)
    assert abs(np.mean(excess)) < 3 * np.std(excess, ddof=1) / np.sqrt(len(excess))
    # Ensemble variance is independently sampled across complete new Poisson streams.
    ratio = np.mean(variances) / np.var(excess, ddof=1)
    assert 0.7 < ratio < 1.4


def test_known_correlated_injection_recovered_and_signed_excess():
    bg = BackgroundConfig(block_ns=10_000_000_000, bootstrap_replicates=400)
    a, s, c = poisson(932, seconds=200, rate_p=100, rate_d=80, injected=600)
    r = analyze_segment(a, s, c, bg)
    result = summarize([r], c, bg, provenance={"synthetic": "600 correlated pairs"})
    b = result["backgrounds"][0]
    assert abs(b["excess"] - 600) < 4 * np.sqrt(b["variance"])
    assert b["status"] == "unvalidated"  # algorithm injection is not real acceptance evidence


def test_known_pairs_and_veto_truth():
    # 8 well-separated injected pairs; two share an observed muon record and
    # two follow another observed muon. Four clean pairs should remain exactly.
    times = [0]
    energy = [0]
    tags = []
    for k in range(8):
        start = (k + 1) * 100000
        if k in (2, 3):
            tags.append(len(times))
            times.append(start - 16)
            energy.append(0)
        if k in (0, 1):
            tags.append(len(times))
        times.extend([start, start + 40])
        energy.extend([1500, 3500])
    times.append(1000000)
    energy.append(0)
    a, s, c = setup(times, energy, tags=tags)
    c = c.validated_replace(veto=c.veto.validated_replace(post_ns=80))
    bg = BackgroundConfig(shifts_ns=(400, 800), block_ns=20000, bootstrap_replicates=100)
    # Pairs on an artificial block boundary are deliberately excluded; offset blocks
    # by making each source injection comfortably inside a block instead.
    a["local_ns"][1:-1] += 800
    a["SyncTime_TTT"][1:-1] += 100
    r = analyze_segment(a, s, c, bg)
    assert r.summary["full_s03_forward_count"] == 4
    assert r.summary["controls"]["forward"]["count"] == 4
    assert r.summary["controls"]["muon_tagged"]["count"] == 2
    assert sum(r.summary["controls"][f"shift_{v}"]["count"] for v in (400, 800)) == 0
    assert r.exposure.observed_veto_excluded_s == pytest.approx(4 * 80e-9)
