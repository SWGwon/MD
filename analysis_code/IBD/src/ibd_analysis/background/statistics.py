"""Joint block uncertainty, with an explicitly separate independent-count formula."""

import numpy as np


def independent_poisson(on, off, alpha, *, independence_evidence, alpha_variance=0.0):
    if not independence_evidence:
        raise ValueError("independent Poisson counts and independent alpha need evidence")
    if (
        min(on, off, alpha, alpha_variance) < 0
        or not np.isfinite([on, off, alpha, alpha_variance]).all()
    ):
        raise ValueError("invalid independent-count input")
    return {
        "excess": on - alpha * off,
        "variance": on + alpha * alpha * off + off * off * alpha_variance,
        "method": "first-order independent Poisson and independent alpha delta method",
        "evidence": independence_evidence,
    }


def covariance_variance(covariance, alpha, control_count):
    """Delta method for (F,C,alpha), including all cross covariance terms."""
    c = np.asarray(covariance, dtype=float)
    if c.shape != (3, 3) or not np.isfinite(c).all() or not np.allclose(c, c.T):
        raise ValueError("finite symmetric 3x3 covariance required")
    if np.linalg.eigvalsh(c).min() < -1e-8 * max(1, abs(c).max()):
        raise ValueError("covariance must be positive semidefinite")
    gradient = np.array([1.0, -alpha, -control_count])
    return float(gradient @ c @ gradient)


def joint_bootstrap(blocks, *, replicates, seed):
    """Resample complete block vectors within segment strata, recomputing alpha.

    Blocks must contain ALL shifts and both endpoints, without cross-block pairs.
    Between-segment rate differences stay fixed. Within-segment stationarity and
    sufficient block duration are assumptions, not inferred from bootstrapping.
    """
    if not blocks:
        return {"available": False, "reason": "no observed blocks"}
    counts = np.asarray([b["counts"] for b in blocks], dtype=float)
    expected = np.asarray([b["rate_weighted_opportunities"] for b in blocks], dtype=float)
    groups = {}
    for i, b in enumerate(blocks):
        groups.setdefault(b["segment_id"], []).append(i)
    if any(len(g) < 2 for g in groups.values()):
        return {"available": False, "reason": "fewer than two blocks in a segment stratum"}
    rng = np.random.default_rng(seed)
    diag_names = ("reverse", "muon_tagged", "post_muon")
    diag = np.array(
        [[b.get("diagnostic_counts", {}).get(k, 0) for k in diag_names] for b in blocks],
        dtype=float,
    )
    draws = np.zeros((replicates, counts.shape[1] + expected.shape[1] + len(diag_names)))
    x = np.column_stack([counts, expected, diag])
    for g in groups.values():
        # Keep whole paired observations together, including shared source events.
        for first in range(0, replicates, 100):
            last = min(replicates, first + 100)
            ix = rng.choice(g, size=(last - first, len(g)), replace=True)
            draws[first:last] += x[ix].sum(axis=1)
    k = counts.shape[1]
    control = draws[:, 1:k].sum(axis=1)
    denom = draws[:, k + 1 : 2 * k].sum(axis=1)
    valid = denom > 0
    if not valid.all():
        return {
            "available": False,
            "reason": "zero opportunity bootstrap replicate",
            "invalid_replicates": int((~valid).sum()),
        }
    alpha = draws[:, k] / denom
    excess = draws[:, 0] - alpha * control
    cov = np.cov(np.column_stack([draws[:, 0], control, alpha]), rowvar=False, ddof=1)
    per_shift = []
    for i in range(1, k):
        denominator = draws[:, k + i]
        if (denominator <= 0).any():
            per_shift.append({"alpha_uncertainty": None, "variance": None})
            continue
        ai = draws[:, k] / denominator
        ei = draws[:, 0] - ai * draws[:, i]
        per_shift.append(
            {
                "alpha_uncertainty": float(ai.std(ddof=1)),
                "variance": float(ei.var(ddof=1)),
                "forward_control_covariance": float(np.cov(draws[:, 0], draws[:, i])[0, 1]),
            }
        )
    return {
        "available": True,
        "per_shift": per_shift,
        "diagnostic_count_variances": {
            name: float(draws[:, 2 * k + i].var(ddof=1)) for i, name in enumerate(diag_names)
        },
        "method": "joint within-segment block bootstrap; alpha refitted",
        "replicates": replicates,
        "seed": seed,
        "block_count": len(blocks),
        "strata": {k: len(v) for k, v in groups.items()},
        "alpha_uncertainty": float(alpha.std(ddof=1)),
        "variance": float(excess.var(ddof=1)),
        "excess_percentile_95": np.quantile(excess, [0.025, 0.975]).tolist(),
        "covariance_order": ["forward", "summed_control", "alpha"],
        "covariance": cov.tolist(),
        "count_covariance_order": ["forward"] + [f"shift_{i}" for i in range(k - 1)],
        "count_covariance": np.cov(draws[:, :k], rowvar=False, ddof=1).tolist(),
        "assumptions": [
            "within-stratum block exchangeability",
            "block duration exceeds relevant correlation duration",
            "reported statistical uncertainty excludes acceptance model bias",
        ],
    }
