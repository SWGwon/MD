#!/usr/bin/env python3
"""Run the frozen observed common-vs-position-specific R_eff nested scan."""

from __future__ import annotations

import argparse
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

import run_template_fit as common_fit


HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
CORE_SOURCE = HERE / "fit_cs137_template.cpp"
SCANNER_SOURCE = HERE / "position_r_test_cs137.cpp"
DEFAULT_DATA = REPO / "data/final_module/optical_gel"
BACKGROUND_ALPHA_SCALE = 0.988
W0_WINDOWS = ((71.0, 118.0), (35.0, 58.0), (91.0, 151.0))
EXPECTED_PMT_CORRECTIONS = (1.1545479515879176, 0.8661398590025138)
GRID_CONTRACTS = {
    "fine5-audit": {
        "nodes": [0.56, 0.57, 0.58, 0.59, 0.60],
        "rows": 15,
        "status": "boundary-discovery audit; not final if any boundary is hit",
        "events_per_node": 300_000,
    },
    "extended8-production": {
        "nodes": [0.56, 0.57, 0.58, 0.59, 0.60, 0.61, 0.62, 0.63],
        "rows": 24,
        "status": "extended production observed scan",
        "events_per_node": 300_000,
    },
    "attenuation4-audit": {
        "nodes": [0.52, 0.56, 0.60, 0.64],
        "rows": 12,
        "status": "non-production attenuation-scale position-tension audit",
        "events_per_node": 100_000,
    },
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Enumerate the N diagonal and all N^3 position-R tuples with "
            "the frozen full-latent Cs-137 likelihood"
        )
    )
    parser.add_argument(
        "--run-manifest", required=True, type=Path, action="append",
        help="repeat to combine non-overlapping direct-node manifests",
    )
    parser.add_argument(
        "--grid-contract", choices=tuple(GRID_CONTRACTS),
        default="extended8-production",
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
    return parser.parse_args()


def checked_file(path: Path) -> Path:
    return common_fit.checked_file(path)


def sha256(path: Path) -> str:
    return common_fit.sha256(path)


def write_json(path: Path, payload: object) -> None:
    common_fit.write_json(path, payload)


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
            "-pthread", *flags, str(SCANNER_SOURCE), "-o", str(candidate),
            *libraries,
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


def close(left: float, right: float, tolerance: float = 1.0e-12) -> bool:
    return math.isclose(left, right, rel_tol=0.0, abs_tol=tolerance)


def validate_production_grid(
    metadata: dict[str, object], rows: list[dict[str, object]], contract_name: str
) -> dict[str, Any]:
    declared = GRID_CONTRACTS[contract_name]
    expected_nodes = [float(value) for value in declared["nodes"]]
    expected_rows = int(declared["rows"])
    expected_events = int(declared["events_per_node"])
    nodes = [float(value) for value in metadata["reflectivity_nodes"]]  # type: ignore[index]
    if len(nodes) != len(expected_nodes) or any(
        not close(observed, expected)
        for observed, expected in zip(nodes, expected_nodes)
    ):
        raise ValueError(
            f"position-R {contract_name} requires nodes {expected_nodes}; found {nodes}"
        )
    if len(rows) != expected_rows:
        raise ValueError(
            f"expected exactly {expected_rows} position/node rows; found {len(rows)}"
        )
    event_counts = [int(row["events"]) for row in rows]
    if set(event_counts) != {expected_events}:
        raise ValueError(
            f"position-R {contract_name} requires equal {expected_events}-event MC nodes; "
            f"found {sorted(set(event_counts))}"
        )
    all_worker_seeds = [
        int(seed)
        for row in rows
        for seed in row.get("worker_seeds", [])  # type: ignore[union-attr]
    ]
    if not all_worker_seeds or len(all_worker_seeds) != len(set(all_worker_seeds)):
        raise ValueError(
            "worker seeds must be present and globally unique across all MC nodes"
        )
    fixed = metadata.get("fixed_parameters")
    if not isinstance(fixed, dict):
        raise ValueError("normalized grid lacks fixed-parameter metadata")
    pmt0 = float(fixed["pmt0_efficiency_corr"])
    pmt1 = float(fixed["pmt1_efficiency_corr"])
    geometric_mean = math.sqrt(pmt0 * pmt1)
    if not close(geometric_mean, 1.0, 1.0e-9):
        raise ValueError(
            f"position-R production test requires GM-one PMT corrections; got {geometric_mean}"
        )
    if not (
        close(pmt0, EXPECTED_PMT_CORRECTIONS[0], 1.0e-10)
        and close(pmt1, EXPECTED_PMT_CORRECTIONS[1], 1.0e-10)
    ):
        raise ValueError(
            "GM-one PMT correction values differ from the frozen convention: "
            f"[{pmt0}, {pmt1}]"
        )
    return {
        "passed": True,
        "grid_contract": contract_name,
        "grid_contract_status": declared["status"],
        "reflectivity_nodes_exact": nodes,
        "positions_mm_exact": metadata["positions_mm"],
        "rows": len(rows),
        "events_per_position_R_node": expected_events,
        "all_nodes_equal_statistics": True,
        "global_worker_seed_count": len(all_worker_seeds),
        "global_worker_seeds_unique": True,
        "global_worker_seed_min": min(all_worker_seeds),
        "global_worker_seed_max": max(all_worker_seeds),
        "pmt0_efficiency_corr": pmt0,
        "pmt1_efficiency_corr": pmt1,
        "pmt_correction_geometric_mean": geometric_mean,
        "pmt_correction_geometric_mean_one": True,
    }


def main() -> int:
    arguments = parse_args()
    if arguments.jobs <= 0:
        raise ValueError("--jobs must be positive")
    run_manifests = [checked_file(path) for path in arguments.run_manifest]
    data = {
        "minus": checked_file(arguments.data_minus),
        "center": checked_file(arguments.data_center),
        "plus": checked_file(arguments.data_plus),
        "background": checked_file(arguments.background),
    }
    output = arguments.output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    normalized_grid = output / "normalized_grid.tsv"
    rows, grid_metadata = common_fit.normalize_grid(
        run_manifests, normalized_grid, pool_identical_nodes=False
    )
    production_validation = validate_production_grid(
        grid_metadata, rows, arguments.grid_contract
    )

    core_hash = sha256(checked_file(CORE_SOURCE))
    scanner_hash = sha256(checked_file(SCANNER_SOURCE))
    wrapper_hash = sha256(checked_file(Path(__file__).resolve()))
    combined_hash = hashlib.sha256(
        (core_hash + scanner_hash).encode("ascii")
    ).hexdigest()
    binary = Path(tempfile.gettempdir()) / f"md_cs137_position_r_{combined_hash[:16]}"
    build = compile_scanner(binary)
    post_compile_core_hash = sha256(checked_file(CORE_SOURCE))
    post_compile_scanner_hash = sha256(checked_file(SCANNER_SOURCE))
    if post_compile_core_hash != core_hash or post_compile_scanner_hash != scanner_hash:
        raise RuntimeError(
            "core/scanner source changed during compilation; discard this binary and rerun"
        )
    command = [
        str(binary),
        "--grid", str(normalized_grid),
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
        "--core-sha256", core_hash,
        "--scanner-sha256", scanner_hash,
        "--wrapper-sha256", wrapper_hash,
    ]
    subprocess.run(command, check=True)

    result_path = checked_file(output / "POSITION_R_TEST.json")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    if not isinstance(result, dict):
        raise ValueError("POSITION_R_TEST.json is not an object")
    result["code"] = {
        "core_fitter": {"path": str(CORE_SOURCE), "sha256": core_hash},
        "position_r_scanner": {
            "path": str(SCANNER_SOURCE), "sha256": scanner_hash,
        },
        "wrapper": {"path": str(Path(__file__).resolve()), "sha256": wrapper_hash},
    }
    result["input_validation"] = {
        "production_contract": production_validation,
        "run_manifests": [
            {"path": str(path), "sha256": sha256(path)}
            for path in run_manifests
        ],
        "normalized_grid": {
            "path": str(normalized_grid), "sha256": sha256(normalized_grid),
        },
        "data": {
            key: {"path": str(path), "sha256": sha256(path)}
            for key, path in data.items()
        },
        "MC_rows_with_all_auxiliary_hashes": rows,
        "fixed_parameters": grid_metadata["fixed_parameters"],
    }
    write_json(result_path, result)

    profile_path = checked_file(output / "position_r_profile.tsv")
    tuple_path = checked_file(output / "position_r_tuple_profile.tsv")
    provenance = {
        "schema_version": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "method": "observed common-vs-position-specific R_eff nested scan",
        "production_contract": production_validation,
        "run_manifests": [
            {"path": str(path), "sha256": sha256(path)}
            for path in run_manifests
        ],
        "data": {
            key: {"path": str(path), "sha256": sha256(path)}
            for key, path in data.items()
        },
        "normalized_grid": {
            "path": str(normalized_grid), "sha256": sha256(normalized_grid),
            "metadata": grid_metadata,
        },
        "code": result["code"],
        "build": build,
        "command": command,
        "frozen_fit_convention": {
            "background_alpha_scale": BACKGROUND_ALPHA_SCALE,
            "windows_npe": W0_WINDOWS,
            "a_range": [0.0, 1.0],
            "a_coarse_step": 0.05,
            "a_tuple_local_fine_half_width": 0.125,
            "a_fine_step": 0.005,
        },
        "outputs": {
            "POSITION_R_TEST.json": sha256(result_path),
            "position_r_profile.tsv": sha256(profile_path),
            "position_r_tuple_profile.tsv": sha256(tuple_path),
            "normalized_grid.tsv": sha256(normalized_grid),
        },
    }
    write_json(output / "PROVENANCE.json", provenance)
    print(f"Wrote observed position-R test to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
