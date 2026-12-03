import itertools

import numpy as np
import pytest
from scipy.integrate import quad

from ibd_analysis.background.geometry import band_area, intersection, subtract
from ibd_analysis.background.statistics import (
    covariance_variance,
    independent_poisson,
    joint_bootstrap,
)


@pytest.mark.parametrize("seed", range(12))
def test_exact_area_against_independent_integral(seed):
    rng = np.random.default_rng(seed)
    x, y = (
        np.sort(rng.choice(10000, 20, replace=False)).reshape(-1, 2),
        np.sort(rng.choice(10000, 18, replace=False)).reshape(-1, 2),
    )
    low, high = 50, 215

    # Independent integration over prompt coordinate, not production lag-overlap code.
    def integrand(t):
        return sum(max(0, min(d, t + high) - max(c, t + low)) for c, d in y)

    expected = 0.0
    for a, b in x:
        points = sorted(
            {
                float(v - shift)
                for row in y
                for v in row
                for shift in (low, high)
                if a < v - shift < b
            }
        )
        expected += quad(integrand, float(a), float(b), points=points, epsabs=1e-6)[0]
    assert band_area(x, y, low, high) * 1e18 == pytest.approx(expected, abs=1e-6)


def test_large_time_small_window_no_cancellation():
    a = np.array([[10**15, 10**15 + 3600 * 10**9]], dtype=np.int64)
    low, high = 5000, 200000
    expected = 3600 * (high - low) / 1e9 - (high**2 - low**2) / 2e18
    assert band_area(a, a, low, high) == pytest.approx(expected, rel=1e-14)


def test_intersections_and_overlapping_exclusion():
    a = np.array([[0, 100], [120, 200]])
    b = np.array([[10, 30], [50, 150]])
    assert subtract(a, b).tolist() == [[0, 10], [30, 50], [150, 200]]
    assert intersection(a, b).tolist() == [[10, 30], [50, 100], [120, 150]]


def test_negative_and_full_covariance_reference():
    p = independent_poisson(3, 20, 0.5, independence_evidence="synthetic disjoint Poisson trials")
    assert p["excess"] == -7 and p["variance"] == 8
    with pytest.raises(ValueError):
        independent_poisson(3, 20, 0.5, independence_evidence="")
    cov = np.array([[20.0, 3.0, 0.1], [3.0, 40.0, -0.2], [0.1, -0.2, 0.04]])
    alpha, c = 0.25, 50.0
    expected = (
        20 + alpha**2 * 40 + c * c * 0.04 - 2 * alpha * 3 - 2 * c * 0.1 + 2 * alpha * c * (-0.2)
    )
    assert covariance_variance(cov, alpha, c) == pytest.approx(expected)


def test_block_bootstrap_against_exhaustive_resampling():
    blocks = [
        dict(segment_id="a", counts=[f, c, c], rate_weighted_opportunities=[q, 1.0, 1.0])
        for f, c, q in [(2, 1, 0.9), (6, 3, 1.1), (1, 5, 0.8)]
    ]
    samples = []
    for indices in itertools.product(range(3), repeat=3):
        f = sum(blocks[i]["counts"][0] for i in indices)
        c = sum(sum(blocks[i]["counts"][1:]) for i in indices)
        alpha = sum(blocks[i]["rate_weighted_opportunities"][0] for i in indices) / 6
        samples.append((f, c, alpha, f - alpha * c))
    expected = np.asarray(samples)
    actual = joint_bootstrap(blocks, replicates=60000, seed=4)
    assert actual["variance"] == pytest.approx(expected[:, 3].var(), rel=0.02)
    np.testing.assert_allclose(
        actual["covariance"], np.cov(expected[:, :3], rowvar=False, ddof=0), rtol=0.035, atol=0.006
    )
    # Identical reused shifts have perfectly correlated counts: variance is not sum N.
    matrix = np.asarray(actual["count_covariance"])
    assert matrix[1, 1] == pytest.approx(matrix[1, 2])
    assert matrix[2, 2] == pytest.approx(matrix[1, 2])


def test_insufficient_blocks_are_unknown():
    assert not joint_bootstrap(
        [dict(segment_id="x", counts=[0, 0], rate_weighted_opportunities=[1.0, 1.0])],
        replicates=100,
        seed=0,
    )["available"]
