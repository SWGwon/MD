#!/usr/bin/env python3
"""Run the coarse joint GdLS-attenuation/position-R nested audit."""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

import run_position_r_test as position_r
import run_template_fit as common_fit


HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
CORE_SOURCE = HERE / "fit_cs137_template.cpp"
POSITION_R_SOURCE = HERE / "position_r_test_cs137.cpp"
ATTENUATION_SCANNER_SOURCE = HERE / "attenuation_position_r_test_cs137.cpp"
DEFAULT_DATA = REPO / "data/final_module/optical_gel"
DEFAULT_SCALES = (0.25, 0.5, 1.0, 2.0)
EXPECTED_R_NODES = (0.52, 0.56, 0.60, 0.64)
EXPECTED_EVENTS = 100_000
EXPECTED_WORKERS_PER_NODE = 24
BACKGROUND_ALPHA_SCALE = position_r.BACKGROUND_ALPHA_SCALE
W0_WINDOWS = position_r.W0_WINDOWS


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Profile the same discrete GdLS attenuation scale in H0 and H1: "
            "H0=min_(L,Rdiag,a), H1=min_(L,Rtuple,a)"
        )
    )
    parser.add_argument(
        "--scale-manifest", action="append", required=True,
        metavar="SCALE=RUN_MANIFEST",
        help=(
            "repeat for each scale; multiple entries at one scale combine "
            "non-overlapping R-node manifests"
        ),
    )
    parser.add_argument(
        "--data-minus", type=Path,
        default=DEFAULT_DATA / "Cs137_-40cm_1hr_prod.root",
    )
    parser.add_argument(
        "--data-center", type=Path,
        default=DEFAULT_DATA / "Cs137_1hr_prod.root",
    )
    parser.add_argument(
        "--data-plus", type=Path,
        default=DEFAULT_DATA / "Cs137_+40cm_1hr_prod.root",
    )
    parser.add_argument(
        "--background", type=Path,
        default=DEFAULT_DATA / "background_1hr_prod.root",
    )
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--jobs", type=int, default=min(16, os.cpu_count() or 1))
    parser.add_argument(
        "--expected-scales",
        default=",".join(format(x, "g") for x in DEFAULT_SCALES),
        help=(
            "comma-separated exact positive discrete attenuation-scale support; "
            "every listed scale requires one or more --scale-manifest entries"
        ),
    )
    parser.add_argument(
        "--expected-r-nodes", default=",".join(format(x, "g") for x in EXPECTED_R_NODES),
        help=(
            "comma-separated exact direct-R support required at every scale; "
            "use the identical union when extension manifests are added"
        ),
    )
    return parser.parse_args()


def checked_file(path: Path) -> Path:
    return common_fit.checked_file(path)


def sha256(path: Path) -> str:
    return common_fit.sha256(path)


def write_json(path: Path, payload: object) -> None:
    common_fit.write_json(path, payload)


def close(left: float, right: float, tolerance: float = 1.0e-12) -> bool:
    return math.isclose(left, right, rel_tol=0.0, abs_tol=tolerance)


def parse_scale_manifests(
    values: list[str], expected_scales: tuple[float, ...]
) -> dict[float, list[Path]]:
    grouped: dict[float, list[Path]] = defaultdict(list)
    for value in values:
        scale_text, separator, path_text = value.partition("=")
        if not separator or not scale_text or not path_text:
            raise ValueError(
                f"--scale-manifest must have form SCALE=RUN_MANIFEST: {value}"
            )
        try:
            scale = float(scale_text)
        except ValueError as error:
            raise ValueError(f"invalid attenuation scale: {scale_text}") from error
        if not math.isfinite(scale) or scale <= 0.0:
            raise ValueError(f"invalid attenuation scale: {scale_text}")
        canonical = next(
            (expected for expected in expected_scales if close(scale, expected)), None
        )
        if canonical is None:
            raise ValueError(
                f"audit requires exact scales {list(expected_scales)}; got {scale}"
            )
        grouped[canonical].append(checked_file(Path(path_text)))
    if tuple(sorted(grouped)) != expected_scales:
        raise ValueError(
            f"audit requires exactly scales {list(expected_scales)}; "
            f"got {sorted(grouped)}"
        )
    return dict(grouped)


def scale_slug(scale: float) -> str:
    return format(scale, "g").replace(".", "p")


def parse_expected_r_nodes(text: str) -> tuple[float, ...]:
    try:
        values = tuple(float(part) for part in text.split(",") if part.strip())
    except ValueError as error:
        raise ValueError(f"invalid --expected-r-nodes value: {text}") from error
    if len(values) < 2 or any(not math.isfinite(value) for value in values):
        raise ValueError("--expected-r-nodes requires at least two finite values")
    if tuple(sorted(values)) != values or any(
        close(left, right) for left, right in zip(values, values[1:])
    ):
        raise ValueError("--expected-r-nodes must be strictly increasing and unique")
    return values


def parse_expected_scales(text: str) -> tuple[float, ...]:
    try:
        values = tuple(float(part) for part in text.split(",") if part.strip())
    except ValueError as error:
        raise ValueError(f"invalid --expected-scales value: {text}") from error
    if len(values) < 2 or any(
        not math.isfinite(value) or value <= 0.0 for value in values
    ):
        raise ValueError(
            "--expected-scales requires at least two finite positive values"
        )
    if tuple(sorted(values)) != values or any(
        close(left, right) for left, right in zip(values, values[1:])
    ):
        raise ValueError("--expected-scales must be strictly increasing and unique")
    return values


def compile_scanner(binary: Path) -> dict[str, Any]:
    compiler = shutil.which(os.environ.get("CXX", "g++"))
    root_config = shutil.which("root-config")
    if not compiler or not root_config:
        raise RuntimeError("g++/root-config missing; source simulation/env.sh first")
    flags = subprocess.check_output([root_config, "--cflags"], text=True).split()
    libraries = subprocess.check_output([root_config, "--libs"], text=True).split()
    binary.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=f".{binary.name}.build.", dir=binary.parent
    ) as directory:
        candidate = Path(directory) / binary.name
        command = [
            compiler, "-std=c++17", "-O2", "-Wall", "-Wextra", "-pedantic",
            "-pthread", *flags, str(ATTENUATION_SCANNER_SOURCE),
            "-o", str(candidate), *libraries,
        ]
        subprocess.run(command, check=True)
        os.replace(candidate, binary)
    return {
        "command": command,
        "compiler": subprocess.check_output(
            [compiler, "--version"], text=True
        ).splitlines()[0],
        "root_version": subprocess.check_output(
            [root_config, "--version"], text=True
        ).strip(),
        "binary": str(binary),
        "binary_sha256": sha256(binary),
    }


def normalized_fixed_without_scale(metadata: dict[str, Any]) -> dict[str, Any]:
    fixed = metadata.get("fixed_parameters")
    if not isinstance(fixed, dict):
        raise ValueError("normalized attenuation grid lacks fixed_parameters")
    result = dict(fixed)
    result.pop("gdls_attenuation_scale", None)
    return result


def validate_joint_inputs(
    by_scale: dict[float, dict[str, Any]],
    expected_scales: tuple[float, ...],
    expected_r_nodes: tuple[float, ...],
) -> dict[str, Any]:
    reference_fixed: dict[str, Any] | None = None
    reference_positions: list[float] | None = None
    global_seeds: list[int] = []
    per_scale: list[dict[str, Any]] = []
    for scale in expected_scales:
        payload = by_scale[scale]
        metadata = payload["metadata"]
        rows = payload["rows"]
        nodes = tuple(float(value) for value in metadata["reflectivity_nodes"])
        if nodes != expected_r_nodes:
            raise ValueError(
                f"scale {scale}: expected R nodes {expected_r_nodes}, got {nodes}"
            )
        expected_rows = len(expected_r_nodes) * 3
        if len(rows) != expected_rows:
            raise ValueError(
                f"scale {scale}: expected {expected_rows} position/R rows; "
                f"found {len(rows)}"
            )
        event_counts = {int(row["events"]) for row in rows}
        if event_counts != {EXPECTED_EVENTS}:
            raise ValueError(
                f"scale {scale}: expected equal {EXPECTED_EVENTS}-event nodes; "
                f"found {sorted(event_counts)}"
            )
        fixed = metadata["fixed_parameters"]
        observed_scale = float(fixed.get("gdls_attenuation_scale", math.nan))
        if not close(observed_scale, scale):
            raise ValueError(
                f"scale label {scale} disagrees with normalized grid value "
                f"{observed_scale}"
            )
        pmt0 = float(fixed.get("pmt0_efficiency_corr", math.nan))
        pmt1 = float(fixed.get("pmt1_efficiency_corr", math.nan))
        if not (
            close(pmt0, position_r.EXPECTED_PMT_CORRECTIONS[0], 1.0e-10)
            and close(pmt1, position_r.EXPECTED_PMT_CORRECTIONS[1], 1.0e-10)
            and close(math.sqrt(pmt0 * pmt1), 1.0, 1.0e-9)
        ):
            raise ValueError(
                f"scale {scale}: PMT corrections violate frozen GM-one convention"
            )
        fixed_without_scale = normalized_fixed_without_scale(metadata)
        if reference_fixed is None:
            reference_fixed = fixed_without_scale
        elif fixed_without_scale != reference_fixed:
            raise ValueError(
                "attenuation grids differ in fixed parameters other than "
                "gdls_attenuation_scale"
            )
        positions = [float(value) for value in metadata["positions_mm"]]
        if reference_positions is None:
            reference_positions = positions
        elif positions != reference_positions:
            raise ValueError("attenuation grids have different source positions")
        scale_seeds = [
            int(seed)
            for row in rows
            for seed in row.get("worker_seeds", [])
        ]
        expected_scale_seeds = len(expected_r_nodes) * 3 * EXPECTED_WORKERS_PER_NODE
        if len(scale_seeds) != expected_scale_seeds:
            raise ValueError(
                f"scale {scale}: expected {expected_scale_seeds} worker seeds; "
                f"found {len(scale_seeds)}"
            )
        global_seeds.extend(scale_seeds)
        per_scale.append({
            "passed": True,
            "gdls_attenuation_scale": scale,
            "reflectivity_nodes_exact": list(nodes),
            "positions_mm_exact": positions,
            "rows": len(rows),
            "events_per_position_R_node": EXPECTED_EVENTS,
            "all_nodes_equal_statistics": True,
            "worker_seed_count": len(scale_seeds),
            "worker_seeds_unique_within_scale": len(scale_seeds) == len(set(scale_seeds)),
            "pmt0_efficiency_corr": pmt0,
            "pmt1_efficiency_corr": pmt1,
            "pmt_correction_geometric_mean_one": True,
            "normalized_fixed_parameters": fixed,
        })
    expected_global_seeds = (
        len(expected_scales) * len(expected_r_nodes) * 3
        * EXPECTED_WORKERS_PER_NODE
    )
    if len(global_seeds) != expected_global_seeds:
        raise ValueError(
            f"expected {expected_global_seeds} total worker seeds; "
            f"found {len(global_seeds)}"
        )
    if len(set(global_seeds)) != len(global_seeds):
        raise ValueError("worker seeds are not globally unique across all scales")
    return {
        "passed": True,
        "status": "coarse_100k_joint_attenuation_audit",
        "gdls_attenuation_scales_exact": list(expected_scales),
        "gdls_attenuation_definition": (
            "multiplicative scale applied to the complete nominal GdLS "
            "spectral ABSLENGTH curve"
        ),
        "reflectivity_nodes_exact_each_scale": list(expected_r_nodes),
        "positions_mm_exact": reference_positions,
        "events_per_position_R_scale_node": EXPECTED_EVENTS,
        "MC_auxiliary_nodes": len(expected_scales) * len(expected_r_nodes) * 3,
        "global_worker_seed_count": len(global_seeds),
        "global_worker_seeds_unique": True,
        "global_worker_seed_min": min(global_seeds),
        "global_worker_seed_max": max(global_seeds),
        "fixed_parameters_identical_except_gdls_attenuation_scale": True,
        "common_fixed_parameters": reference_fixed,
        "per_scale": per_scale,
    }


def require_number(value: Any, label: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} is not finite")
    return number


def validate_result(
    result: dict[str, Any], expected_scales: tuple[float, ...],
    expected_r_nodes: tuple[float, ...]
) -> None:
    scales = tuple(float(value) for value in result["attenuation_scales"])
    nodes = tuple(float(value) for value in result["reflectivity_nodes"])
    if scales != expected_scales or nodes != expected_r_nodes:
        raise ValueError("joint result scale/R coordinates violate audit contract")
    counts = result["tuple_counts"]
    if (
        int(counts["H0_diagonal_total"]) != len(expected_scales) * len(expected_r_nodes)
        or int(counts["H1_all_total"]) != len(expected_scales) * len(expected_r_nodes) ** 3
        or int(counts["evaluated"]) != len(expected_scales) * len(expected_r_nodes) ** 3
    ):
        raise ValueError(
            "joint result tuple counts violate the declared common-R-support contract"
        )
    per_scale = result["per_scale_conditional_minima"]
    if len(per_scale) != len(expected_scales):
        raise ValueError(
            "joint result does not report one conditional minimum per scale"
        )
    delta = require_number(result["delta_D"], "delta_D")
    h0_d = require_number(result["H0"]["position_R"]["D"], "H0 D")
    h1_d = require_number(result["H1"]["position_R"]["D"], "H1 D")
    if not close(delta, h0_d - h1_d, 1.0e-9) or delta < -1.0e-8:
        raise ValueError("joint result delta_D is inconsistent or negative")
    nesting = require_number(
        result["nested_diagonal_D_match_abs"], "diagonal nesting match"
    )
    if nesting > 1.0e-8 * max(1.0, abs(h0_d)):
        raise ValueError("joint result diagonal nesting mismatch exceeds gate")
    convergence = result["convergence"]
    if not convergence.get("all_points_passed", False):
        raise ValueError("joint result reports a failed profiler point")
    if require_number(convergence["maximum_scaled_KKT"], "maximum KKT") >= 1.0e-5:
        raise ValueError("joint result maximum KKT does not pass strict gate")
    if require_number(
        convergence["maximum_relative_deviance_change"], "maximum relD"
    ) >= 2.0e-9:
        raise ValueError("joint result maximum relative deviance does not pass gate")
    if result.get("toy_calibration", {}).get("p_value", "missing") is not None:
        raise ValueError("coarse observed audit must not assign a p-value")
    boundary = result["boundary"]
    if boundary.get("continuous_L_and_R_interpretation_allowed") is not False:
        raise ValueError("direct-node joint scan cannot authorize continuous L/R")
    any_h0_r = any(
        bool(item["boundary"]["H0_R_at_grid_boundary"])
        for item in per_scale
    )
    any_h1_r = any(
        bool(item["boundary"]["H1_any_R_at_grid_boundary"])
        for item in per_scale
    )
    any_h0_a_upper = any(
        bool(item["boundary"]["H0_artificial_upper_a_boundary"])
        for item in per_scale
    )
    any_h1_a_upper = any(
        bool(item["boundary"]["H1_artificial_upper_a_boundary"])
        for item in per_scale
    )
    expected_boundary_eligibility = not any((
        bool(boundary["H0_Lscale_at_grid_boundary"]),
        bool(boundary["H1_Lscale_at_grid_boundary"]),
        any_h0_r, any_h1_r, any_h0_a_upper, any_h1_a_upper,
    ))
    aggregate_expectations = {
        "any_conditional_H0_R_at_grid_boundary": any_h0_r,
        "any_conditional_H1_R_at_grid_boundary": any_h1_r,
        "all_per_scale_conditional_R_minima_interior": not (any_h0_r or any_h1_r),
        "any_conditional_H0_artificial_upper_a_boundary": any_h0_a_upper,
        "any_conditional_H1_artificial_upper_a_boundary": any_h1_a_upper,
        "no_per_scale_conditional_artificial_a_upper_boundary": not (
            any_h0_a_upper or any_h1_a_upper
        ),
        "finite_grid_minima_bracketed_away_from_declared_endpoints": (
            expected_boundary_eligibility
        ),
        "boundary_eligible_for_future_full_refit_toys": (
            expected_boundary_eligibility
        ),
        "toy_calibration_allowed": False,
    }
    for key, expected in aggregate_expectations.items():
        if boundary.get(key) is not expected:
            raise ValueError(
                f"joint boundary aggregate {key} is inconsistent with "
                "per-scale/global minima"
            )


def main() -> int:
    arguments = parse_args()
    if arguments.jobs <= 0:
        raise ValueError("--jobs must be positive")
    expected_scales = parse_expected_scales(arguments.expected_scales)
    expected_r_nodes = parse_expected_r_nodes(arguments.expected_r_nodes)
    grouped_manifests = parse_scale_manifests(
        arguments.scale_manifest, expected_scales
    )
    data = {
        "minus": checked_file(arguments.data_minus),
        "center": checked_file(arguments.data_center),
        "plus": checked_file(arguments.data_plus),
        "background": checked_file(arguments.background),
    }
    output = arguments.output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    for protected in (
        "ATTENUATION_POSITION_R_TEST.json",
        "attenuation_position_r_profile.tsv",
        "attenuation_position_r_tuple_profile.tsv",
        "PROVENANCE.json",
    ):
        if (output / protected).exists():
            raise FileExistsError(
                f"refusing to overwrite existing joint attenuation output: "
                f"{output / protected}"
            )

    by_scale: dict[float, dict[str, Any]] = {}
    for scale in expected_scales:
        scale_dir = output / "grids" / f"scale_{scale_slug(scale)}"
        scale_dir.mkdir(parents=True, exist_ok=True)
        normalized_grid = scale_dir / "normalized_grid.tsv"
        rows, metadata = common_fit.normalize_grid(
            grouped_manifests[scale], normalized_grid,
            pool_identical_nodes=False,
        )
        by_scale[scale] = {
            "manifests": grouped_manifests[scale],
            "grid": normalized_grid,
            "rows": rows,
            "metadata": metadata,
        }
    joint_validation = validate_joint_inputs(
        by_scale, expected_scales, expected_r_nodes
    )

    source_paths = {
        "core_fitter": checked_file(CORE_SOURCE),
        "position_r_scanner": checked_file(POSITION_R_SOURCE),
        "attenuation_scanner": checked_file(ATTENUATION_SCANNER_SOURCE),
        "wrapper": checked_file(Path(__file__).resolve()),
    }
    source_hashes = {name: sha256(path) for name, path in source_paths.items()}
    combined_hash = hashlib.sha256(
        "".join(source_hashes.values()).encode("ascii")
    ).hexdigest()
    binary = Path(tempfile.gettempdir()) / (
        f"md_cs137_joint_attenuation_position_r_{combined_hash[:16]}"
    )
    build = compile_scanner(binary)
    post_compile_hashes = {
        name: sha256(checked_file(path)) for name, path in source_paths.items()
    }
    if post_compile_hashes != source_hashes:
        raise RuntimeError(
            "core/scanner/wrapper source changed during compilation; discard and rerun"
        )

    command = [str(binary)]
    for scale in expected_scales:
        command.extend([
            "--scale-grid", f"{scale}={by_scale[scale]['grid']}",
        ])
    command.extend([
        "--data-minus", str(data["minus"]),
        "--data-center", str(data["center"]),
        "--data-plus", str(data["plus"]),
        "--background", str(data["background"]),
        "--output", str(output),
        "--jobs", str(arguments.jobs),
        "--npe-per-charge", "0.003047797883",
        "--bin-width", "1",
        "--xmax", "400",
        "--background-alpha-scale", repr(BACKGROUND_ALPHA_SCALE),
        "--window-m400-low", repr(W0_WINDOWS[0][0]),
        "--window-m400-high", repr(W0_WINDOWS[0][1]),
        "--window-center-low", repr(W0_WINDOWS[1][0]),
        "--window-center-high", repr(W0_WINDOWS[1][1]),
        "--window-p400-low", repr(W0_WINDOWS[2][0]),
        "--window-p400-high", repr(W0_WINDOWS[2][1]),
        "--core-sha256", source_hashes["core_fitter"],
        "--position-r-scanner-sha256", source_hashes["position_r_scanner"],
        "--attenuation-scanner-sha256", source_hashes["attenuation_scanner"],
        "--wrapper-sha256", source_hashes["wrapper"],
    ])
    subprocess.run(command, check=True)

    final_source_hashes = {
        name: sha256(checked_file(path)) for name, path in source_paths.items()
    }
    if final_source_hashes != source_hashes:
        raise RuntimeError(
            "core/scanner/wrapper source changed during observed scan; outputs invalid"
        )

    result_path = checked_file(output / "ATTENUATION_POSITION_R_TEST.json")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    if not isinstance(result, dict):
        raise ValueError("ATTENUATION_POSITION_R_TEST.json is not an object")
    validate_result(result, expected_scales, expected_r_nodes)
    result["code"] = {
        name: {"path": str(source_paths[name]), "sha256": source_hashes[name]}
        for name in source_paths
    }
    result["input_validation"] = {
        "joint_contract": joint_validation,
        "scales": {
            format(scale, "g"): {
                "gdls_attenuation_scale": scale,
                "run_manifests": [
                    {"path": str(path), "sha256": sha256(path)}
                    for path in by_scale[scale]["manifests"]
                ],
                "normalized_grid": {
                    "path": str(by_scale[scale]["grid"]),
                    "sha256": sha256(by_scale[scale]["grid"]),
                },
                "metadata": by_scale[scale]["metadata"],
                "MC_rows_with_all_auxiliary_hashes": by_scale[scale]["rows"],
            }
            for scale in expected_scales
        },
        "data": {
            name: {"path": str(path), "sha256": sha256(path)}
            for name, path in data.items()
        },
    }
    write_json(result_path, result)

    profile_path = checked_file(output / "attenuation_position_r_profile.tsv")
    tuple_path = checked_file(output / "attenuation_position_r_tuple_profile.tsv")
    provenance = {
        "schema_version": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "method": "joint discrete GdLS attenuation and nested position-R scan",
        "joint_contract": joint_validation,
        "code": result["code"],
        "build": build,
        "command": command,
        "inputs": result["input_validation"],
        "frozen_fit_convention": {
            "background_alpha_scale": BACKGROUND_ALPHA_SCALE,
            "windows_npe": W0_WINDOWS,
            "a_range": [0.0, 1.0],
            "a_coarse_step": 0.05,
            "a_tuple_local_fine_half_width": 0.125,
            "a_fine_step": 0.005,
            "asymptotic_p_value": None,
        },
        "outputs": {
            "ATTENUATION_POSITION_R_TEST.json": sha256(result_path),
            "attenuation_position_r_profile.tsv": sha256(profile_path),
            "attenuation_position_r_tuple_profile.tsv": sha256(tuple_path),
            "normalized_grids": {
                format(scale, "g"): sha256(by_scale[scale]["grid"])
                for scale in expected_scales
            },
        },
    }
    write_json(output / "PROVENANCE.json", provenance)
    print(f"Wrote joint attenuation/position-R audit to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
