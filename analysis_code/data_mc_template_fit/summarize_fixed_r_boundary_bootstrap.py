#!/usr/bin/env python3
"""Summarize a fixed-R bootstrap whose fitted a is at its physical lower bound.

The fitter output and raw replicate draws are never modified.  This helper only
records the predeclared physical-boundary representative and empirical upper
quantiles for propagation to the mono-electron study.  Those quantiles are not
coverage-calibrated confidence limits.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percentile_type7(values: list[float], probability: float) -> float:
    """Match the linear percentile implementation in fit_cs137_template.cpp."""
    if not values:
        raise ValueError("cannot calculate a percentile of an empty sample")
    ordered = sorted(values)
    coordinate = probability * (len(ordered) - 1)
    low = math.floor(coordinate)
    high = math.ceil(coordinate)
    fraction = coordinate - low
    return ordered[low] + fraction * (ordered[high] - ordered[low])


def read_surface(path: Path, reflectivity: float) -> tuple[float, float, float, float]:
    best_d = math.inf
    best_delta = math.inf
    d_at_zero = math.nan
    delta_at_zero = math.nan
    raw_best_a = math.nan
    with path.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            r_value = float(row["reflectivity"])
            if not math.isclose(r_value, reflectivity, rel_tol=0.0, abs_tol=1e-12):
                continue
            a_value = float(row["resolution_r"])
            deviance = float(row["deviance"])
            delta_deviance = float(row["delta_deviance"])
            if delta_deviance < best_delta:
                best_delta = delta_deviance
                best_d = deviance
                raw_best_a = a_value
            if a_value == 0.0:
                d_at_zero = deviance
                delta_at_zero = delta_deviance
    if not all(math.isfinite(value) for value in (best_d, d_at_zero, delta_at_zero)):
        raise ValueError("profile surface lacks the fixed-R best or exact a=0 row")
    return raw_best_a, best_d, d_at_zero, delta_at_zero


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fit-dir", required=True, type=Path)
    parser.add_argument("--fixed-r-eff", required=True, type=float)
    parser.add_argument("--physical-nominal-a", default=0.0, type=float)
    parser.add_argument("--effective-boundary-upper", default=0.005, type=float)
    parser.add_argument(
        "--output-name", default="FIXED_R_BOUNDARY_BOOTSTRAP_INTERPRETATION.json"
    )
    args = parser.parse_args()

    fit_dir = args.fit_dir.resolve()
    paths = {
        "fit_result": fit_dir / "fit_result.json",
        "profile_surface": fit_dir / "profile_surface.tsv",
        "bootstrap_summary": fit_dir / "bootstrap_summary.json",
        "raw_draws": fit_dir / "bootstrap_r_extra_fixed_R_eff.txt",
    }
    for label, path in paths.items():
        if not path.is_file():
            raise FileNotFoundError(f"missing {label}: {path}")

    fit_result = json.loads(paths["fit_result"].read_text(encoding="utf-8"))
    bootstrap = json.loads(paths["bootstrap_summary"].read_text(encoding="utf-8"))
    raw_best_a = float(fit_result["best_fit"]["r_extra"])
    raw_best_d = float(fit_result["best_fit"]["deviance"])
    if not math.isclose(
        float(fit_result["best_fit"]["R_eff"]),
        args.fixed_r_eff,
        rel_tol=0.0,
        abs_tol=1e-12,
    ):
        raise ValueError("fit-result R_eff does not match the requested fixed value")
    if not math.isclose(
        float(bootstrap["R_eff_fixed_for_conditional_a_draws"]),
        args.fixed_r_eff,
        rel_tol=0.0,
        abs_tol=1e-12,
    ):
        raise ValueError("bootstrap fixed R_eff does not match the requested value")
    if bootstrap["bootstrap_mode"] != "fixed-R replay only":
        raise ValueError("expected a fixed-R-only bootstrap")

    surface_best_a, surface_best_d, d_at_zero, zero_delta_d = read_surface(
        paths["profile_surface"], args.fixed_r_eff
    )
    if not math.isclose(surface_best_d, raw_best_d, rel_tol=0.0, abs_tol=1e-8):
        raise ValueError("fit-result and profile-surface minima disagree")
    tie_tolerance = 1e-12 * max(1.0, surface_best_d)
    if zero_delta_d < -tie_tolerance or zero_delta_d > tie_tolerance:
        raise ValueError(
            f"a=0 is not numerically tied: delta_D={zero_delta_d}, "
            f"tolerance={tie_tolerance}"
        )
    if args.physical_nominal_a != 0.0:
        raise ValueError("this helper is only for the physical a=0 lower boundary")
    if not math.isfinite(args.effective_boundary_upper) or args.effective_boundary_upper < 0:
        raise ValueError("effective boundary upper value must be finite and non-negative")
    if not math.isclose(raw_best_a, surface_best_a, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError("raw core and profile-surface best a values disagree")
    if raw_best_a > args.effective_boundary_upper + 1e-15:
        raise ValueError("raw best a lies above the declared effective-boundary range")

    draws: list[float] = []
    for line in paths["raw_draws"].read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        value = float(stripped)
        if not math.isfinite(value) or value < 0.0:
            raise ValueError(f"invalid raw bootstrap draw: {stripped!r}")
        draws.append(value)
    replicates = int(bootstrap["replicates"])
    if len(draws) != replicates:
        raise ValueError(f"raw draw count {len(draws)} != replicates {replicates}")
    if replicates < 500:
        raise ValueError("at least 500 raw draws are required for mono-e propagation")

    exact_zero_count = sum(value == 0.0 for value in draws)
    effective_boundary_count = sum(
        value <= args.effective_boundary_upper + 1e-15 for value in draws
    )
    upper_quantiles = {
        "q84": percentile_type7(draws, 0.84),
        "q90": percentile_type7(draws, 0.90),
        "q95": percentile_type7(draws, 0.95),
        "q97p5": percentile_type7(draws, 0.975),
    }
    core_percentiles = bootstrap[
        "r_extra_fixed_R_eff_percentiles_2p5_16_50_84_97p5"
    ]
    if len(core_percentiles) != 5:
        raise ValueError("unexpected fixed-R percentile array in bootstrap summary")
    for label, calculated, recorded in (
        ("q84", upper_quantiles["q84"], float(core_percentiles[3])),
        ("q97p5", upper_quantiles["q97p5"], float(core_percentiles[4])),
    ):
        if not math.isclose(calculated, recorded, rel_tol=0.0, abs_tol=1e-10):
            raise ValueError(
                f"{label} does not reproduce bootstrap_summary: "
                f"{calculated} != {recorded}"
            )

    payload = {
        "schema_version": 1,
        "status": "conditional_fixed_R_boundary_propagation_ready",
        "fixed_R_eff": args.fixed_r_eff,
        "nominal_a_for_physics_propagation": args.physical_nominal_a,
        "raw_core_fit": {
            "a": raw_best_a,
            "deviance": raw_best_d,
            "preserved_without_relabeling": True,
        },
        "physical_boundary_tie": {
            "statement": (
                "a=0 physical-boundary representative; a=0 and the raw near-zero "
                "core minimum are numerically tied"
            ),
            "profile_surface_best_a": surface_best_a,
            "profile_surface_best_deviance": surface_best_d,
            "a_zero_deviance": d_at_zero,
            "a_zero_delta_deviance": zero_delta_d,
            "tie_tolerance": tie_tolerance,
            "tie_gate_pass": True,
        },
        "raw_draws": {
            "replicates": replicates,
            "values_modified_or_rounded": False,
            "minimum": min(draws),
            "maximum": max(draws),
            "exact_zero_count": exact_zero_count,
            "exact_zero_fraction": exact_zero_count / replicates,
            "effective_boundary_upper": args.effective_boundary_upper,
            "effective_boundary_definition": (
                f"raw fitted a <= {args.effective_boundary_upper}; includes exact 0 "
                "and the numerically tied near-zero grid point"
            ),
            "effective_boundary_count": effective_boundary_count,
            "effective_boundary_fraction": effective_boundary_count / replicates,
            "empirical_upper_quantiles_type7": upper_quantiles,
        },
        "interpretation": {
            "construction": "Poisson-around-observed nonparametric propagation",
            "coverage_calibrated_confidence_limits": False,
            "upper_quantiles_are": "one-sided empirical propagation envelopes",
            "mono_e_nominal_curve_a": 0.0,
            "mono_e_raw_draw_transfer": "use the unmodified raw draw file",
        },
        "inputs": {
            label: {"path": str(path), "sha256": sha256(path)}
            for label, path in paths.items()
        },
        "generator": {
            "path": str(Path(__file__).resolve()),
            "sha256": sha256(Path(__file__).resolve()),
            "percentile_definition": (
                "sorted x; coordinate=p*(N-1); linear interpolation between floor "
                "and ceil (type 7)"
            ),
        },
    }
    output = fit_dir / args.output_name
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
