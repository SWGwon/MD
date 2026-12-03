"""Frequency-weighted resampling and scalar centered moments, no backend calls."""

import argparse
import json
import math
from pathlib import Path

import numpy as np


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    bg = json.loads((args.result / "background.json").read_text())
    blocks, cfg, saved = bg["blocks"], bg["background_config"], bg["uncertainty"]
    n = cfg["bootstrap_replicates"]
    rng = np.random.default_rng(cfg["seed"])
    groups = list(dict.fromkeys(b["segment_id"] for b in blocks))
    count_draws = np.zeros((n, 5), np.int64)
    expected_draws = np.zeros((n, 5), float)
    for group in groups:
        stratum = [b for b in blocks if b["segment_id"] == group]
        # Same specified random stream, different computation: frequencies of
        # block selections, then weighted sums, not gathering and summing rows.
        choices = rng.integers(0, len(stratum), size=(n, len(stratum)))
        freq = np.array([np.bincount(row, minlength=len(stratum)) for row in choices])
        count_draws += freq @ np.array([b["counts"] for b in stratum], np.int64)
        expected_draws += freq @ np.array([b["rate_weighted_opportunities"] for b in stratum])
    f = count_draws[:, 0]
    c = count_draws[:, 1:].sum(axis=1)
    alpha = np.array([row[0] / math.fsum(row[1:]) for row in expected_draws])
    excess = f - alpha * c

    def covariance(x, y):
        mx, my = math.fsum(x) / n, math.fsum(y) / n
        return math.fsum((float(a) - mx) * (float(b) - my) for a, b in zip(x, y, strict=True)) / (
            n - 1
        )

    cov = np.array([[covariance(x, y) for y in (f, c, alpha)] for x in (f, c, alpha)])
    count_cov = np.array([[covariance(x, y) for y in count_draws.T] for x in count_draws.T])
    variance = covariance(excess, excess)
    alpha_uncertainty = math.sqrt(covariance(alpha, alpha))
    # Reordered floating reductions perturb alpha (~0.25) near 1e-16;
    # alpha's fluctuations are ~1e-6. Compare its moments at 1e-8 relative.
    np.testing.assert_allclose(saved["covariance"], cov, rtol=1e-8, atol=1e-24)
    np.testing.assert_allclose(saved["count_covariance"], count_cov, rtol=2e-12, atol=0)
    assert math.isclose(saved["variance"], variance, rel_tol=2e-12, abs_tol=0)
    assert math.isclose(saved["alpha_uncertainty"], alpha_uncertainty, rel_tol=1e-8, abs_tol=0)
    report = dict(
        status="pass",
        result=str(args.result),
        replicates=n,
        seed=cfg["seed"],
        blocks=len(blocks),
        strata=len(groups),
        variance_expected=variance,
        variance_actual=saved["variance"],
        alpha_uncertainty_expected=alpha_uncertainty,
        alpha_uncertainty_actual=saved["alpha_uncertainty"],
        covariance_max_relative_difference=float(
            np.max(np.abs(np.array(saved["covariance"]) / cov - 1))
        ),
        relative_tolerances=dict(count_moments=2e-12, excess_variance=2e-12, alpha_moments=1e-8),
        independent_distribution_check="Separate 27-state exhaustive synthetic distribution",
        physical_acceptance_validated=False,
    )
    (Path(__file__).resolve().parents[2] / "docs/validation/S07_bootstrap_oracle.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report))


if __name__ == "__main__":
    main()
