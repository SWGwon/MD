#!/usr/bin/env python3
"""Strict one-shot wrapper for the 2026-08-24 non-GdLS center OAT pilot."""

from __future__ import annotations

import argparse
import copy
import csv
import datetime as dt
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
from typing import Any


HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
ANALYZER = HERE / "analyze_non_gdls_oat_cs.cpp"
WRAPPER = Path(__file__).resolve()
PROTOCOL = HERE / "NON_GDLS_OAT_PROTOCOL.md"
SYNTHETIC_GENERATOR = HERE / "tests/make_non_gdls_oat_synthetic.cpp"
DESIGN = (
    REPO
    / "simulation/studies/data_mc_optical_scan/generated/"
    "non_gdls_quick_l1_r057_20260824/design.json"
)
DRIVER = REPO / "simulation/studies/data_mc_optical_scan/optical_scan.py"
PRIMARY_MANIFEST = (
    REPO
    / "results/simulation/data_mc_optical_scan/"
    "20260824_non_gdls_quick_l1_r057_20000evt/run_manifest.json"
)
REPLICATE_MANIFEST = (
    REPO
    / "results/simulation/data_mc_optical_scan/"
    "20260824_non_gdls_quick_l1_r057_20000evt_baseline_seed2/run_manifest.json"
)
CS_DATA = REPO / "data/final_module/optical_gel/Cs137_1hr_prod.root"
CO_DATA = REPO / "data/final_module/optical_gel/Co60_1hr_prod.root"
BACKGROUND = REPO / "data/final_module/optical_gel/background_1hr_prod.root"
OUTPUT = (
    REPO
    / "results/data_mc/systematics/20260824_non_gdls_quick_l1_r057_oat_v1"
)
PREFLIGHT = DESIGN.parent / "NON_GDLS_OAT_ANALYSIS_PREFLIGHT.json"
ENV = REPO / "simulation/env.sh"

EXPECTED_DESIGN_SHA256 = (
    "ae2e0c027990376c55727d82d6ad6775bd14cbb4fc13b37a54c0c940d0dc9c18"
)
EXPECTED_DRIVER_SHA256 = (
    "3fb5be6feca8c582af28d0cac221f7cccdba2d3b9e34e061c8b3df21c5cf7db3"
)
EXPECTED_DATA_HASHES = {
    CS_DATA: "cb7eab1a6baa2008dbe4b06d51377598180f28a7b047a45dca9ef5c73e0f5fe3",
    CO_DATA: "7bb5b99ea319c3a9b939c863d2f296454a13ec291d90427dd59c41442272b969",
    BACKGROUND: "c505fde5e1284c24e17472b6577b9068fe64a2b41a5a699aa638e49a16b4205d",
}
EXPECTED_PRIMARY_MANIFEST_SHA256 = (
    "d68ba5f0fc74621c51f9d92947e74dbea933528415daa6b63887c141679b16eb"
)
EXPECTED_REPLICATE_MANIFEST_SHA256 = (
    "f65f382a48baa7ba11bc1f52b595638df0fc3d4352291855da830f307a308cbc"
)
EVENTS = 20_000
JOBS_PER_RUN = 24
PRIMARY_BASE_SEED = 1_608_240_001
REPLICATE_BASE_SEED = 1_625_000_001
BOOTSTRAP_REPLICATES = 500
BOOTSTRAP_SEED = 2_026_082_403
ANALYSIS_JOBS = 8
CS_WINDOW = (35.0, 58.0)
CO_WINDOW = (65.0, 150.0)
CS_ALPHA_SCALE = 0.988
CO_ALPHA_SCALE = 1.0

NODE_ORDER = [
    "baseline",
    "global_pmt_pde_0p90",
    "global_pmt_pde_1p10",
    "pmt_rho_0p65_gm1",
    "pmt_rho_0p85_gm1",
    "dry_r0p30_wet_r0p57",
    "dry_r0p90_wet_r0p57",
    "tied_ptfe_coverage_0p75",
    "tied_ptfe_coverage_0p90",
    "rtv_abs_length_10mm",
    "rtv_abs_length_50mm",
    "source_x_m10mm",
    "source_x_p10mm",
]
NODE_INFO = {
    "baseline": ("baseline", "reference"),
    "global_pmt_pde_0p90": ("pde", "low"),
    "global_pmt_pde_1p10": ("pde", "high"),
    "pmt_rho_0p65_gm1": ("pmt_rho", "low"),
    "pmt_rho_0p85_gm1": ("pmt_rho", "high"),
    "dry_r0p30_wet_r0p57": ("dry_reflectivity", "low"),
    "dry_r0p90_wet_r0p57": ("dry_reflectivity", "high"),
    "tied_ptfe_coverage_0p75": ("tied_coverage", "low"),
    "tied_ptfe_coverage_0p90": ("tied_coverage", "high"),
    "rtv_abs_length_10mm": ("rtv_abs_length", "low"),
    "rtv_abs_length_50mm": ("rtv_abs_length", "high"),
    "source_x_m10mm": ("source_x", "low"),
    "source_x_p10mm": ("source_x", "high"),
}
FAMILY_ORDER = [
    "pde",
    "pmt_rho",
    "dry_reflectivity",
    "tied_coverage",
    "rtv_abs_length",
    "source_x",
]
FAMILY_NODES = {
    family: ["baseline"] + [node for node in NODE_ORDER if NODE_INFO[node][0] == family]
    for family in FAMILY_ORDER
}
ALLOWED_PARAMETER_CHANGES = {
    "pde": {"pmt_pde_scale"},
    "pmt_rho": {"pmt0_efficiency_corr", "pmt1_efficiency_corr"},
    "dry_reflectivity": {"ptfe_dry_flat_reflectivity"},
    "tied_coverage": {"ptfe_dry_coverage", "ptfe_wet_coverage"},
    "rtv_abs_length": {"rtv_abs_length_mm"},
    "source_x": {"source_x_mm"},
}


class ContractError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    require(path.is_file() and path.stat().st_size > 0, f"missing JSON: {path}")
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def write_json(path: Path, payload: Any, *, exclusive: bool = False) -> None:
    mode = "x" if exclusive else "w"
    with path.open(mode, encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def finite(value: str, label: str) -> float:
    try:
        parsed = float(value)
    except ValueError as error:
        raise ContractError(f"invalid number for {label}: {value}") from error
    require(math.isfinite(parsed), f"non-finite number for {label}")
    return parsed


def type7(values: list[float], probability: float) -> float:
    require(values, "cannot take quantile of empty values")
    ordered = sorted(values)
    position = probability * (len(ordered) - 1)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    return ordered[lower] + (position - lower) * (ordered[upper] - ordered[lower])


def sample_sd(values: list[float]) -> float:
    require(len(values) >= 2, "sample SD requires at least two values")
    return statistics.stdev(values)


def validate_design_contract() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    require(sha256(DESIGN) == EXPECTED_DESIGN_SHA256, "frozen design SHA changed")
    require(sha256(DRIVER) == EXPECTED_DRIVER_SHA256, "frozen optical driver SHA changed")
    design = load_json(DESIGN)
    require(design.get("schema_version") == 2, "design schema must be 2")
    points = design.get("points")
    require(isinstance(points, list), "design points missing")
    require([point.get("id") for point in points] == NODE_ORDER, "design node order/universe changed")
    indexed = {point["id"]: point for point in points}
    baseline = indexed["baseline"]["parameters"]
    required_baseline = {
        "gdls_abs_length_mm": None,
        "gdls_attenuation_scale": 1.0,
        "gdls_force_full_record_override": False,
        "light_yield_ph_per_mev": 8000.0,
        "pmt0_efficiency_corr": 1.1545479515879176,
        "pmt1_efficiency_corr": 0.8661398590025138,
        "pmt_pde_scale": 1.0,
        "ptfe_dry_coverage": 1.0,
        "ptfe_dry_flat_reflectivity": 0.57,
        "ptfe_dry_scale": 1.0,
        "ptfe_wet_coverage": 1.0,
        "ptfe_wet_flat_reflectivity": 0.57,
        "ptfe_wet_scale": 1.0,
        "rtv_abs_length_mm": None,
        "source_x_mm": 0.0,
    }
    require(baseline == required_baseline, "baseline parameter dictionary changed")
    for point in points:
        node = point["id"]
        require(point.get("index") == NODE_ORDER.index(node), f"point index mismatch: {node}")
        require(point.get("gdls_override") is None, f"unexpected GdLS override: {node}")
        parameters = point.get("parameters")
        require(isinstance(parameters, dict), f"parameters missing: {node}")
        if node != "baseline":
            family = NODE_INFO[node][0]
            changed = {key for key in baseline if parameters.get(key) != baseline[key]}
            require(changed == ALLOWED_PARAMETER_CHANGES[family],
                    f"non-OAT parameter delta for {node}: {sorted(changed)}")
        parameters_path = Path(point["parameters_file"]).resolve()
        payload = load_json(parameters_path)
        require(payload.get("parameters") == parameters, f"parameters file mismatch: {node}")
        require(payload.get("derived") == point.get("derived"), f"derived file mismatch: {node}")
        for raw_path, expected_hash in point.get("artifact_sha256", {}).items():
            path = Path(raw_path).resolve()
            require(sha256(path) == expected_hash, f"design artifact changed: {path}")
    baseline_product = baseline["pmt0_efficiency_corr"] * baseline["pmt1_efficiency_corr"]
    require(abs(baseline_product - 1.0) < 2e-15, "baseline PMT correction is not GM one")
    for node, expected_rho in (("pmt_rho_0p65_gm1", 0.65), ("pmt_rho_0p85_gm1", 0.85)):
        parameters = indexed[node]["parameters"]
        product = parameters["pmt0_efficiency_corr"] * parameters["pmt1_efficiency_corr"]
        ratio = parameters["pmt1_efficiency_corr"] / parameters["pmt0_efficiency_corr"]
        require(abs(product - 1.0) < 2e-15, f"{node} is not GM one")
        require(abs(ratio - expected_rho) < 2e-15, f"{node} rho mismatch")
    return design, indexed


def import_frozen_driver():
    require(sha256(DRIVER) == EXPECTED_DRIVER_SHA256, "driver SHA changed before import")
    spec = importlib.util.spec_from_file_location("frozen_non_gdls_optical_scan", DRIVER)
    require(spec is not None and spec.loader is not None, "cannot import frozen driver")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def expected_seed(base: int, point_index: int, source: str) -> int:
    return base + point_index * 100_000 + (0 if source == "Cs137" else 50_000)


def validate_manifest(
    path: Path,
    expected_hash: str,
    expected_points: list[str],
    base_seed: int,
    design_points: dict[str, dict[str, Any]],
    driver_module,
) -> list[dict[str, Any]]:
    require(sha256(path) == expected_hash, f"manifest SHA changed: {path}")
    manifest = load_json(path)
    require(manifest.get("schema_version") == 1, "run manifest schema mismatch")
    require(Path(manifest.get("design", "")).resolve() == DESIGN.resolve(), "manifest design path mismatch")
    require(manifest.get("design_sha256") == EXPECTED_DESIGN_SHA256, "manifest design SHA mismatch")
    require(manifest.get("events_per_source_point") == EVENTS, "manifest event count mismatch")
    require(manifest.get("jobs_per_run") == JOBS_PER_RUN, "manifest jobs mismatch")
    require(manifest.get("base_seed") == base_seed, "manifest base seed mismatch")
    runs = manifest.get("runs")
    require(isinstance(runs, list), "manifest runs missing")
    expected_universe = [(point, source) for point in expected_points for source in ("Cs137", "Co60")]
    require([(run.get("point"), run.get("source")) for run in runs] == expected_universe,
            "manifest run universe/order mismatch")
    for run in runs:
        point = run["point"]
        source = run["source"]
        design_point = design_points[point]
        require(run.get("status") in {"complete", "skipped_complete"}, f"incomplete run: {point}/{source}")
        require(run.get("events") == EVENTS and run.get("jobs") == JOBS_PER_RUN,
                f"run events/jobs mismatch: {point}/{source}")
        seed = expected_seed(base_seed, design_point["index"], source)
        require(run.get("seed") == seed, f"run seed mismatch: {point}/{source}")
        require(run.get("seed_last_worker") == seed + JOBS_PER_RUN - 1,
                f"worker seed range mismatch: {point}/{source}")
        require(Path(run["macro"]).resolve() == Path(design_point["source_macros"][source]).resolve(),
                f"macro mismatch: {point}/{source}")
        require(Path(run["initializer"]).resolve() == Path(design_point["initializer"]).resolve(),
                f"initializer mismatch: {point}/{source}")
        require(Path(run["parameters_file"]).resolve() == Path(design_point["parameters_file"]).resolve(),
                f"parameters path mismatch: {point}/{source}")
        require(run.get("gdls_override") is None, f"unexpected GdLS override: {point}/{source}")
        valid, reason = driver_module.validate_run_artifacts(run, DESIGN)
        require(valid, f"run artifact validation failed for {point}/{source}: {reason}")
        output = Path(run["output"]).resolve()
        require(run.get("output_sha256") == sha256(output), f"output SHA mismatch: {output}")
    return runs


def collect_declared_inputs(run: dict[str, Any]) -> set[Path]:
    paths = {
        Path(run["output"]).resolve(),
        Path(run["output"]).with_suffix(".validation.json").resolve(),
        Path(run["output"]).with_suffix(".manifest.json").resolve(),
        Path(run["macro"]).resolve(),
        Path(run["initializer"]).resolve(),
        Path(run["parameters_file"]).resolve(),
    }
    if run.get("gdls_override"):
        paths.add(Path(run["gdls_override"]).resolve())
    rat_manifest = load_json(Path(run["output"]).with_suffix(".manifest.json"))
    for entry in rat_manifest.get("inputs", {}).get("declared", []):
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            raw = Path(entry["path"])
            paths.add((raw if raw.is_absolute() else REPO / raw).resolve())
    return paths


def audit_global_seed_collisions(owned_runs: list[dict[str, Any]]) -> dict[str, Any]:
    owned_ranges = [
        (
            int(run["seed"]),
            int(run["seed_last_worker"]),
            f"{Path(run['output']).resolve()}::{run['point']}::{run['source']}",
        )
        for run in owned_runs
    ]
    owned_manifests = {PRIMARY_MANIFEST.resolve(), REPLICATE_MANIFEST.resolve()}
    manifest_records: list[dict[str, Any]] = []
    external_ranges_checked = 0
    collisions: list[dict[str, Any]] = []
    for manifest_path in sorted((REPO / "results/simulation").rglob("run_manifest.json")):
        document = load_json(manifest_path)
        runs = document.get("runs") if isinstance(document, dict) else None
        if not isinstance(runs, list):
            continue
        manifest_records.append({
            "path": str(manifest_path.resolve()),
            "sha256": sha256(manifest_path),
        })
        if manifest_path.resolve() in owned_manifests:
            continue
        for run in runs:
            if not isinstance(run, dict):
                continue
            if run.get("status") in {"dry_run", "pending"}:
                continue
            low = run.get("seed")
            high = run.get("seed_last_worker")
            if isinstance(low, bool) or isinstance(high, bool):
                continue
            if not isinstance(low, int) or not isinstance(high, int) or high < low:
                continue
            external_ranges_checked += 1
            for owned_low, owned_high, owned_label in owned_ranges:
                if max(low, owned_low) <= min(high, owned_high):
                    collisions.append({
                        "owned": owned_label,
                        "owned_range": [owned_low, owned_high],
                        "external_manifest": str(manifest_path.resolve()),
                        "external_run": {
                            "point": run.get("point"),
                            "source": run.get("source"),
                            "output": run.get("output"),
                            "status": run.get("status"),
                            "range": [low, high],
                        },
                    })
    require(not collisions, f"global worker-seed collision(s): {collisions[:3]}")
    return {
        "status": "pass",
        "owned_range_count": len(owned_ranges),
        "external_range_count_checked": external_ranges_checked,
        "manifest_count_hashed": len(manifest_records),
        "manifests": manifest_records,
        "collisions": collisions,
    }


def validate_production_inputs() -> dict[str, Any]:
    design, points = validate_design_contract()
    for path, expected in EXPECTED_DATA_HASHES.items():
        require(sha256(path) == expected, f"Data/background SHA changed: {path}")
    driver = import_frozen_driver()
    require(driver.verify_design_locks(design, DESIGN) == "schema_v2_input_and_artifact_sha256_locked",
            "design lock mode mismatch")
    primary = validate_manifest(
        PRIMARY_MANIFEST,
        EXPECTED_PRIMARY_MANIFEST_SHA256,
        NODE_ORDER,
        PRIMARY_BASE_SEED,
        points,
        driver,
    )
    replicate = validate_manifest(
        REPLICATE_MANIFEST,
        EXPECTED_REPLICATE_MANIFEST_SHA256,
        ["baseline"],
        REPLICATE_BASE_SEED,
        points,
        driver,
    )
    runs = primary + replicate
    ranges: list[tuple[int, int, str]] = []
    worker_seeds: set[int] = set()
    outputs: set[Path] = set()
    root_hashes: set[str] = set()
    for run in runs:
        label = f"{run['point']}/{run['source']}@{Path(run['output']).parent.parent.name}"
        low = int(run["seed"])
        high = int(run["seed_last_worker"])
        ranges.append((low, high, label))
        for seed in range(low, high + 1):
            require(seed not in worker_seeds, f"duplicate worker seed: {seed}")
            worker_seeds.add(seed)
        output = Path(run["output"]).resolve()
        require(output not in outputs, f"duplicate ROOT path: {output}")
        outputs.add(output)
        root_hash = sha256(output)
        require(root_hash not in root_hashes, f"duplicate ROOT content hash: {output}")
        root_hashes.add(root_hash)
    require(len(runs) == 28 and len(outputs) == 28 and len(root_hashes) == 28,
            "expected 28 unique completed ROOT runs")
    require(len(worker_seeds) == 672, "expected 672 unique worker seeds")
    baseline_primary = {(run["source"], Path(run["parameters_file"]).resolve())
                        for run in primary if run["point"] == "baseline"}
    baseline_replicate = {(run["source"], Path(run["parameters_file"]).resolve())
                          for run in replicate}
    require(baseline_primary == baseline_replicate, "baseline replicate parameter transfer mismatch")
    global_seed_audit = audit_global_seed_collisions(runs)
    all_paths = {
        ANALYZER,
        WRAPPER,
        PROTOCOL,
        DESIGN,
        DRIVER,
        PRIMARY_MANIFEST,
        REPLICATE_MANIFEST,
        CS_DATA,
        CO_DATA,
        BACKGROUND,
    }
    for run in runs:
        all_paths.update(collect_declared_inputs(run))
    return {
        "design": design,
        "points": points,
        "primary_runs": primary,
        "replicate_runs": replicate,
        "all_runs": runs,
        "all_input_paths": sorted(all_paths),
        "worker_seed_count": len(worker_seeds),
        "root_count": len(outputs),
        "root_hash_count": len(root_hashes),
        "seed_ranges": ranges,
        "global_seed_audit": global_seed_audit,
    }


def snapshot(paths: list[Path]) -> list[dict[str, Any]]:
    rows = []
    for path in sorted({item.resolve() for item in paths}, key=str):
        require(path.is_file() and path.stat().st_size > 0, f"snapshot input missing: {path}")
        rows.append({"path": str(path), "size": path.stat().st_size, "sha256": sha256(path)})
    return rows


def contract_payload(inputs: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "analysis_status": "exploratory_pilot_only",
        "production_output": str(OUTPUT),
        "production_output_absent": not OUTPUT.exists(),
        "sources": {
            "analyzer": {"path": str(ANALYZER), "sha256": sha256(ANALYZER)},
            "wrapper": {"path": str(WRAPPER), "sha256": sha256(WRAPPER)},
            "protocol": {"path": str(PROTOCOL), "sha256": sha256(PROTOCOL)},
            "driver": {"path": str(DRIVER), "sha256": sha256(DRIVER)},
        },
        "frozen_inputs": {
            "design": {"path": str(DESIGN), "sha256": sha256(DESIGN)},
            "primary_manifest": {
                "path": str(PRIMARY_MANIFEST),
                "sha256": sha256(PRIMARY_MANIFEST),
            },
            "baseline_seed2_manifest": {
                "path": str(REPLICATE_MANIFEST),
                "sha256": sha256(REPLICATE_MANIFEST),
            },
            "Cs137_Data": {"path": str(CS_DATA), "sha256": sha256(CS_DATA)},
            "Co60_Data": {"path": str(CO_DATA), "sha256": sha256(CO_DATA)},
            "background_Data": {"path": str(BACKGROUND), "sha256": sha256(BACKGROUND)},
        },
        "input_snapshot": snapshot(inputs["all_input_paths"]),
        "validated_universe": {
            "primary_nodes": NODE_ORDER,
            "sources": ["Cs137", "Co60"],
            "primary_run_count": 26,
            "baseline_seed2_run_count": 2,
            "events_per_run": EVENTS,
            "jobs_per_run": JOBS_PER_RUN,
            "root_count": inputs["root_count"],
            "unique_root_hash_count": inputs["root_hash_count"],
            "unique_worker_seed_count": inputs["worker_seed_count"],
            "global_manifest_seed_collision_gate": inputs["global_seed_audit"],
        },
        "statistical_contract": {
            "bootstrap_replicates": BOOTSTRAP_REPLICATES,
            "bootstrap_seed": BOOTSTRAP_SEED,
            "fixed_a": 0.0,
            "fixed_gain": 1.0,
            "Cs137_window_npe": list(CS_WINDOW),
            "Cs137_background_alpha_scale": CS_ALPHA_SCALE,
            "Co60_window_npe": list(CO_WINDOW),
            "Co60_background_alpha_scale": CO_ALPHA_SCALE,
            "Co60_OAT_nodes_diagnostic_only": True,
            "Co60_baseline_pair_used_only_for_MC_realization_closure": True,
            "no_global_winner": True,
            "no_parameter_finalization": True,
            "no_Wilks_or_p_value": True,
            "baseline_pooling": False,
        },
        "spatial_extension_not_used": {
            "plus20cm": "future separate one-shot validation only; cannot select or retune center OAT",
            "minus20cm": "future lower-trust diagnostic only; never ranking/pooling/averaging",
            "plusminus40cm": "existing calibration anchors, not holdouts",
            "new_position_data_physics_opened_by_this_analysis": False,
        },
    }


def create_preflight() -> None:
    require(not PREFLIGHT.exists(), f"preflight already exists: {PREFLIGHT}")
    require(not OUTPUT.exists(), f"production output already exists: {OUTPUT}")
    inputs = validate_production_inputs()
    payload = contract_payload(inputs)
    require(payload["production_output_absent"] is True, "output must be absent at preflight")
    document = {
        "schema_version": 1,
        "status": "green",
        "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "contract": payload,
    }
    write_json(PREFLIGHT, document, exclusive=True)
    # Recompute after the exclusive write. The preflight itself is deliberately
    # not among the payload inputs, so exact equality proves no source/input race.
    require(contract_payload(validate_production_inputs()) == payload,
            "source/input race while creating preflight")
    print(f"Preflight: {PREFLIGHT}")
    print(f"SHA256: {sha256(PREFLIGHT)}")


def validate_preflight(expected_sha256: str) -> tuple[dict[str, Any], dict[str, Any]]:
    require(PREFLIGHT.is_file(), f"missing preflight: {PREFLIGHT}")
    require(sha256(PREFLIGHT) == expected_sha256, "preflight SHA mismatch")
    document = load_json(PREFLIGHT)
    require(document.get("schema_version") == 1 and document.get("status") == "green",
            "preflight status/schema mismatch")
    inputs = validate_production_inputs()
    current = contract_payload(inputs)
    require(document.get("contract") == current, "preflight contract no longer matches inputs/sources")
    require(current["production_output_absent"] is True, "production output must remain absent")
    return inputs, document


def compile_cpp(source: Path, output: Path, *, pthread: bool = False) -> None:
    thread_flag = " -pthread" if pthread else ""
    command = (
        f"source {ENV} && exec c++ -std=c++17 -O2{thread_flag} "
        f"$(root-config --cflags) {source} $(root-config --libs) -o {output}"
    )
    subprocess.run(["bash", "-lc", command], cwd=REPO, check=True)


def build_specs(inputs: dict[str, Any], path: Path) -> list[dict[str, Any]]:
    primary_index = {(run["point"], run["source"]): run for run in inputs["primary_runs"]}
    replicate_index = {run["source"]: run for run in inputs["replicate_runs"]}
    rows: list[dict[str, Any]] = []
    for node in NODE_ORDER:
        family, direction = NODE_INFO[node]
        rows.append({
            "node": node,
            "role": "primary",
            "family": family,
            "direction": direction,
            "cs_root": str(Path(primary_index[(node, "Cs137")]["output"]).resolve()),
            "co_root": str(Path(primary_index[(node, "Co60")]["output"]).resolve()),
            "expected_events": EVENTS,
        })
    rows.append({
        "node": "baseline_seed2",
        "role": "replicate",
        "family": "baseline",
        "direction": "replicate",
        "cs_root": str(Path(replicate_index["Cs137"]["output"]).resolve()),
        "co_root": str(Path(replicate_index["Co60"]["output"]).resolve()),
        "expected_events": EVENTS,
    })
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return rows


NOMINAL_COLUMNS = [
    "node", "role", "family", "direction", "source", "mean_all_generated",
    "zero_pe_fraction", "p90_nonzero", "channel_log_ratio",
    "data_channel_log_ratio", "channel_log_ratio_residual", "deviance", "exposure",
    "iterations", "max_scaled_kkt", "rel_deviance_change",
]
BOOTSTRAP_COLUMNS = [
    "node", "role", "family", "direction", "source", "replicate",
    "mean_all_generated", "zero_pe_fraction", "p90_nonzero", "channel_log_ratio",
    "deviance", "exposure", "iterations", "max_scaled_kkt", "rel_deviance_change",
]


def read_tsv(path: Path, columns: list[str]) -> list[dict[str, str]]:
    require(path.is_file() and path.stat().st_size > 0, f"missing TSV: {path}")
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        require(reader.fieldnames == columns, f"unexpected TSV columns: {path}")
        rows = list(reader)
    for row in rows:
        require(None not in row and all(value is not None for value in row.values()),
                f"malformed TSV row: {path}")
    return rows


def validate_backend(
    backend: Path,
    expected_specs: list[dict[str, Any]],
    replicates: int,
    seed: int,
    jobs: int,
) -> dict[str, Any]:
    status = load_json(backend / "backend_status.json")
    require(status.get("schema_version") == 1 and status.get("status") == "complete",
            "backend status/schema mismatch")
    method = status.get("method", {})
    require(method.get("fixed_a") == 0.0 and method.get("fixed_gain") == 1.0,
            "backend a/g contract mismatch")
    require(method.get("mean_universe") == "all generated events including zero-PE",
            "backend mean universe mismatch")
    require("total NPE > 0" in method.get("p90_universe", ""), "backend P90 universe mismatch")
    configuration = status.get("configuration", {})
    require(configuration.get("replicates") == replicates and configuration.get("seed") == seed,
            "backend bootstrap contract mismatch")
    require(configuration.get("jobs") == jobs, "backend jobs mismatch")
    require(configuration.get("Cs137", {}).get("window_npe") == list(CS_WINDOW),
            "backend Cs window mismatch")
    require(configuration.get("Cs137", {}).get("background_alpha_scale") == CS_ALPHA_SCALE,
            "backend Cs alpha mismatch")
    require(configuration.get("Co60", {}).get("window_npe") == list(CO_WINDOW),
            "backend Co window mismatch")
    require(configuration.get("Co60", {}).get("background_alpha_scale") == CO_ALPHA_SCALE,
            "backend Co alpha mismatch")
    require(configuration.get("Co60", {}).get("diagnostic_only") is True,
            "backend Co role mismatch")
    convergence = status.get("convergence", {})
    expected_samples = len(expected_specs) * 2
    require(convergence.get("nominal_fits") == expected_samples, "nominal fit count mismatch")
    require(convergence.get("bootstrap_fits") == expected_samples * replicates,
            "bootstrap fit count mismatch")
    require(convergence.get("failed_fits") == 0, "backend has failed fits")
    require(float(convergence.get("maximum_scaled_kkt", math.inf)) < 1e-5,
            "backend KKT gate failed")
    require(float(convergence.get("maximum_relative_deviance_change", math.inf)) < 2e-9,
            "backend relative-deviance gate failed")

    nominal_rows = read_tsv(backend / "nominal.tsv", NOMINAL_COLUMNS)
    bootstrap_rows = read_tsv(backend / "bootstrap.tsv", BOOTSTRAP_COLUMNS)
    expected_meta = {
        (row["node"], source): (row["role"], row["family"], row["direction"])
        for row in expected_specs for source in ("Cs137", "Co60")
    }
    nominal: dict[tuple[str, str], dict[str, Any]] = {}
    numeric_nominal = NOMINAL_COLUMNS[5:]
    for raw in nominal_rows:
        key = (raw["node"], raw["source"])
        require(key in expected_meta and key not in nominal, f"unexpected/duplicate nominal key: {key}")
        require((raw["role"], raw["family"], raw["direction"]) == expected_meta[key],
                f"nominal metadata mismatch: {key}")
        parsed = dict(raw)
        for field in numeric_nominal:
            parsed[field] = finite(raw[field], f"nominal {key} {field}")
        parsed["iterations"] = int(parsed["iterations"])
        require(parsed["mean_all_generated"] >= 0 and 0 <= parsed["zero_pe_fraction"] <= 1,
                f"nominal response bounds failed: {key}")
        require(parsed["p90_nonzero"] > 0 and parsed["deviance"] >= -1e-9,
                f"nominal P90/deviance failed: {key}")
        require(parsed["max_scaled_kkt"] < 1e-5 and parsed["rel_deviance_change"] < 2e-9,
                f"nominal convergence failed: {key}")
        nominal[key] = parsed
    require(set(nominal) == set(expected_meta), "nominal key universe mismatch")

    bootstrap: dict[tuple[str, str], list[dict[str, Any]]] = {
        key: [] for key in expected_meta
    }
    numeric_bootstrap = BOOTSTRAP_COLUMNS[6:]
    seen: set[tuple[str, str, int]] = set()
    for raw in bootstrap_rows:
        key = (raw["node"], raw["source"])
        require(key in expected_meta, f"unexpected bootstrap key: {key}")
        require((raw["role"], raw["family"], raw["direction"]) == expected_meta[key],
                f"bootstrap metadata mismatch: {key}")
        replicate = int(raw["replicate"])
        full_key = (key[0], key[1], replicate)
        require(0 <= replicate < replicates and full_key not in seen,
                f"bootstrap ID duplicate/out of range: {full_key}")
        seen.add(full_key)
        parsed = dict(raw)
        parsed["replicate"] = replicate
        for field in numeric_bootstrap:
            parsed[field] = finite(raw[field], f"bootstrap {full_key} {field}")
        parsed["iterations"] = int(parsed["iterations"])
        require(parsed["mean_all_generated"] >= 0 and 0 <= parsed["zero_pe_fraction"] <= 1,
                f"bootstrap response bounds failed: {full_key}")
        require(parsed["p90_nonzero"] > 0 and parsed["deviance"] >= -1e-9,
                f"bootstrap P90/deviance failed: {full_key}")
        require(parsed["max_scaled_kkt"] < 1e-5 and parsed["rel_deviance_change"] < 2e-9,
                f"bootstrap convergence failed: {full_key}")
        bootstrap[key].append(parsed)
    require(len(seen) == len(expected_meta) * replicates, "bootstrap row count mismatch")
    for key, rows in bootstrap.items():
        rows.sort(key=lambda row: row["replicate"])
        require([row["replicate"] for row in rows] == list(range(replicates)),
                f"bootstrap ID universe mismatch: {key}")
    return {"status": status, "nominal": nominal, "bootstrap": bootstrap}


def bootstrap_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for field in ("mean_all_generated", "zero_pe_fraction", "p90_nonzero",
                  "channel_log_ratio", "deviance"):
        values = [float(row[field]) for row in rows]
        result[field] = {
            "mc_bootstrap_se": sample_sd(values),
            "q16_q84_noncoverage": [type7(values, 0.16), type7(values, 0.84)],
        }
    return result


def difference_summary(
    node_rows: list[dict[str, Any]],
    baseline_rows: list[dict[str, Any]],
    field: str,
    *,
    log_ratio: bool = False,
) -> dict[str, Any]:
    require(len(node_rows) == len(baseline_rows), "bootstrap difference length mismatch")
    values = []
    for node, baseline in zip(node_rows, baseline_rows):
        if log_ratio:
            require(node[field] > 0 and baseline[field] > 0, "non-positive log-ratio input")
            values.append(math.log(node[field] / baseline[field]))
        else:
            values.append(node[field] - baseline[field])
    return {
        "mc_bootstrap_se": sample_sd(values),
        "q16_q84_noncoverage": [type7(values, 0.16), type7(values, 0.84)],
    }


def evaluate(backend: dict[str, Any], design_points: dict[str, dict[str, Any]]) -> dict[str, Any]:
    nominal = backend["nominal"]
    bootstrap = backend["bootstrap"]
    baseline_closure: dict[str, Any] = {}
    closure_all = True
    for source in ("Cs137", "Co60"):
        first = nominal[("baseline", source)]
        second = nominal[("baseline_seed2", source)]
        first_boot = bootstrap[("baseline", source)]
        second_boot = bootstrap[("baseline_seed2", source)]
        mean_delta = abs(math.log(first["mean_all_generated"] / second["mean_all_generated"]))
        mean_se = math.hypot(
            sample_sd([row["mean_all_generated"] for row in first_boot]) /
            first["mean_all_generated"],
            sample_sd([row["mean_all_generated"] for row in second_boot]) /
            second["mean_all_generated"],
        )
        mean_threshold = max(0.01, 3.0 * mean_se)
        channel_delta = abs(first["channel_log_ratio"] - second["channel_log_ratio"])
        channel_se = math.hypot(
            sample_sd([row["channel_log_ratio"] for row in first_boot]),
            sample_sd([row["channel_log_ratio"] for row in second_boot]),
        )
        channel_threshold = 3.0 * channel_se
        source_pass = mean_delta <= mean_threshold and channel_delta <= channel_threshold
        closure_all = closure_all and source_pass
        baseline_closure[source] = {
            "pass": source_pass,
            "baseline_pooling_performed": False,
            "mean_log_difference_abs": mean_delta,
            "mean_gate_max_1percent_or_3combined_mc_se": mean_threshold,
            "mean_gate_pass": mean_delta <= mean_threshold,
            "channel_log_ratio_difference_abs": channel_delta,
            "channel_gate_3combined_mc_se": channel_threshold,
            "channel_gate_pass": channel_delta <= channel_threshold,
            "deviance_difference_seed2_minus_seed1": second["deviance"] - first["deviance"],
            "p90_difference_seed2_minus_seed1_diagnostic": second["p90_nonzero"] - first["p90_nonzero"],
        }

    metrics: list[dict[str, Any]] = []
    for node in NODE_ORDER + ["baseline_seed2"]:
        for source in ("Cs137", "Co60"):
            row = dict(nominal[(node, source)])
            row["bootstrap"] = bootstrap_summary(bootstrap[(node, source)])
            if node in design_points:
                parameters = design_points[node]["parameters"]
                row["configured_pmt_rho_eff1_over_eff0"] = (
                    parameters["pmt1_efficiency_corr"] / parameters["pmt0_efficiency_corr"]
                )
                row["configured_pmt_correction_product"] = (
                    parameters["pmt1_efficiency_corr"] * parameters["pmt0_efficiency_corr"]
                )
            else:
                parameters = design_points["baseline"]["parameters"]
                row["configured_pmt_rho_eff1_over_eff0"] = (
                    parameters["pmt1_efficiency_corr"] / parameters["pmt0_efficiency_corr"]
                )
                row["configured_pmt_correction_product"] = (
                    parameters["pmt1_efficiency_corr"] * parameters["pmt0_efficiency_corr"]
                )
            metrics.append(row)

    axis_results: list[dict[str, Any]] = []
    for family in FAMILY_ORDER:
        rows = []
        for node in FAMILY_NODES[family]:
            current = nominal[(node, "Cs137")]
            baseline1 = nominal[("baseline", "Cs137")]
            baseline2 = nominal[("baseline_seed2", "Cs137")]
            node_boot = bootstrap[(node, "Cs137")]
            base1_boot = bootstrap[("baseline", "Cs137")]
            base2_boot = bootstrap[("baseline_seed2", "Cs137")]
            d1 = current["deviance"] - baseline1["deviance"]
            d2 = current["deviance"] - baseline2["deviance"]
            d1_boot = difference_summary(node_boot, base1_boot, "deviance")
            d2_boot = difference_summary(node_boot, base2_boot, "deviance")
            log_mean1 = math.log(current["mean_all_generated"] /
                                 baseline1["mean_all_generated"])
            log_mean2 = math.log(current["mean_all_generated"] /
                                 baseline2["mean_all_generated"])
            mean1_boot = difference_summary(
                node_boot, base1_boot, "mean_all_generated", log_ratio=True
            )
            mean2_boot = difference_summary(
                node_boot, base2_boot, "mean_all_generated", log_ratio=True
            )
            same_mean_direction = (
                node == "baseline" or log_mean1 == 0.0 or log_mean2 == 0.0 or
                math.copysign(1.0, log_mean1) == math.copysign(1.0, log_mean2)
            )
            mean_resolved = closure_all and node != "baseline" and same_mean_direction and (
                abs(log_mean1) >= max(0.01, 3.0 * mean1_boot["mc_bootstrap_se"])
                and abs(log_mean2) >= max(0.01, 3.0 * mean2_boot["mc_bootstrap_se"])
            )
            shape_improvement_resolved = closure_all and node != "baseline" and (
                d1 < 0.0 and d2 < 0.0
                and abs(d1) >= 3.0 * d1_boot["mc_bootstrap_se"]
                and abs(d2) >= 3.0 * d2_boot["mc_bootstrap_se"]
            )
            rows.append({
                "node": node,
                "direction": NODE_INFO[node][1],
                "Cs_deviance": current["deviance"],
                "delta_D_vs_primary_baseline": d1,
                "delta_D_vs_baseline_seed2": d2,
                "delta_D_bootstrap_vs_primary": d1_boot,
                "delta_D_bootstrap_vs_seed2": d2_boot,
                "shape_improvement_mc_resolved": shape_improvement_resolved,
                "mean_log_effect_vs_primary": log_mean1,
                "mean_log_effect_vs_seed2": log_mean2,
                "mean_effect_bootstrap_vs_primary": mean1_boot,
                "mean_effect_bootstrap_vs_seed2": mean2_boot,
                "mean_effect_mc_resolved": mean_resolved,
                "channel_log_ratio_residual_to_Cs_Data": current["channel_log_ratio_residual"],
                "configured_pmt_rho_eff1_over_eff0": (
                    design_points[node]["parameters"]["pmt1_efficiency_corr"] /
                    design_points[node]["parameters"]["pmt0_efficiency_corr"]
                ),
            })
        ordered = sorted(rows, key=lambda row: (row["Cs_deviance"], row["node"]))
        for index, row in enumerate(ordered, start=1):
            row["Cs_within_axis_rank"] = index if closure_all else None
        best = ordered[0]
        outer_preference = closure_all and best["node"] != "baseline"
        if not closure_all:
            directional_interpretation = (
                "independent baseline MC-realization closure failed; all within-axis "
                "ranks and OAT directional preferences are disabled"
            )
        elif outer_preference:
            directional_interpretation = (
                "best direct row is not the baseline; this is an unbracketed OAT "
                "direction, not an estimate"
            )
        else:
            directional_interpretation = (
                "baseline is the lowest-deviance direct row in this OAT family"
            )
        axis_results.append({
            "family": family,
            "ranking_valid_after_baseline_closure": closure_all,
            "selection_source": "Cs137 only",
            "Co60_used_in_ranking": False,
            "ordered_rows": ordered,
            "directional_sensitivity_only": outer_preference,
            "directional_interpretation": directional_interpretation,
        })

    co_rows = []
    for node in NODE_ORDER:
        row = nominal[(node, "Co60")]
        co_rows.append({
            "node": node,
            "family": NODE_INFO[node][0],
            "direction": NODE_INFO[node][1],
            "deviance_diagnostic": row["deviance"],
            "delta_D_vs_primary_baseline_diagnostic": (
                row["deviance"] - nominal[("baseline", "Co60")]["deviance"]
            ),
            "mean_all_generated": row["mean_all_generated"],
            "p90_nonzero_diagnostic": row["p90_nonzero"],
            "channel_log_ratio_residual_to_Data": row["channel_log_ratio_residual"],
            "used_in_optical_node_ranking": False,
            "used_in_baseline_mc_realization_closure_gate": node == "baseline",
        })

    return {
        "schema_version": 1,
        "status": "exploratory_pilot_only",
        "center_OAT_ranking_valid": closure_all,
        "baseline_seed_closure": baseline_closure,
        "global_winner": None,
        "parameter_finalized": False,
        "confidence_intervals_or_p_values_reported": False,
        "primary": {
            "source": "Cs137",
            "fixed_a": 0.0,
            "fixed_gain": 1.0,
            "window_npe": list(CS_WINDOW),
            "background_alpha_scale": CS_ALPHA_SCALE,
            "statistic": "full latent integer-NPE raw-on/raw-off/MC-auxiliary Poisson deviance",
            "nonnested_direct_node_interpretation": True,
        },
        "axis_comparisons": axis_results,
        "all_metrics": metrics,
        "Co60_diagnostic_only": {
            "window_npe": list(CO_WINDOW),
            "background_alpha_scale": CO_ALPHA_SCALE,
            "already_unblinded_and_prior_transfer_failed": True,
            "rows": co_rows,
        },
        "rho_channel_diagnostic": {
            "definition": "log(sum PMT1 NPE / sum PMT0 NPE) in integer-centered 1-NPE bins whose centers lie in the fixed total-NPE window",
            "configured_rho_definition": "efficiency(PMT1)/efficiency(PMT0)",
            "GM_one_verified": True,
            "not_event_level_u": True,
            "not_a_PMT_efficiency_fit": True,
            "conditional_on_DAQ_to_PMT_mapping": True,
        },
        "bootstrap_contract": {
            "replicates": BOOTSTRAP_REPLICATES,
            "seed": BOOTSTRAP_SEED,
            "resampling": "independent Pois(1) MC-event weights; node and baselines independently resampled; Data fixed",
            "interpretation": "MC-noise propagation only, not coverage intervals",
            "baseline_pooling_performed": False,
        },
        "spatial_extension": {
            "center_OAT_uses_only_x0_Data": True,
            "plus20cm": "reserved for a separate frozen one-shot validation; cannot select/retune center OAT",
            "minus20cm": "lower-trust diagnostic only; never selection/pooling/averaging",
            "plusminus40cm": "existing calibration anchors, not holdouts",
            "new_position_Data_read_by_this_artifact": False,
        },
        "cautions": [
            "No cross-axis global best is defined; each family is a separate OAT sensitivity.",
            "An outer-node preference is unbracketed and is not a parameter estimate.",
            "Co60 OAT-node values never enter Cs ordering; only the independent Co baseline pair enters the technical MC-realization closure gate.",
            "PDE, coverage, reflectivity, and collection remain non-identifiable at center.",
            "The +/-10 mm source nodes do not validate the +/-40 cm response or the new +/-20 cm Data.",
            "a and gain are fixed at 0 and 1; no post-hoc nuisance is allowed to absorb optical effects.",
        ],
    }


def write_results(stage: Path, evaluation: dict[str, Any], backend: dict[str, Any]) -> None:
    write_json(stage / "NON_GDLS_OAT_SUMMARY.json", evaluation)
    metrics_columns = [
        "source", "node", "role", "family", "direction", "deviance",
        "deviance_mc_bootstrap_se", "mean_all_generated", "mean_mc_bootstrap_se",
        "zero_pe_fraction", "p90_nonzero", "p90_mc_bootstrap_se",
        "channel_log_ratio", "channel_log_ratio_mc_bootstrap_se",
        "data_channel_log_ratio", "channel_log_ratio_residual",
        "configured_pmt_rho_eff1_over_eff0", "configured_pmt_correction_product",
    ]
    with (stage / "NON_GDLS_OAT_METRICS.tsv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=metrics_columns, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in evaluation["all_metrics"]:
            writer.writerow({
                "source": row["source"],
                "node": row["node"],
                "role": row["role"],
                "family": row["family"],
                "direction": row["direction"],
                "deviance": row["deviance"],
                "deviance_mc_bootstrap_se": row["bootstrap"]["deviance"]["mc_bootstrap_se"],
                "mean_all_generated": row["mean_all_generated"],
                "mean_mc_bootstrap_se": row["bootstrap"]["mean_all_generated"]["mc_bootstrap_se"],
                "zero_pe_fraction": row["zero_pe_fraction"],
                "p90_nonzero": row["p90_nonzero"],
                "p90_mc_bootstrap_se": row["bootstrap"]["p90_nonzero"]["mc_bootstrap_se"],
                "channel_log_ratio": row["channel_log_ratio"],
                "channel_log_ratio_mc_bootstrap_se": row["bootstrap"]["channel_log_ratio"]["mc_bootstrap_se"],
                "data_channel_log_ratio": row["data_channel_log_ratio"],
                "channel_log_ratio_residual": row["channel_log_ratio_residual"],
                "configured_pmt_rho_eff1_over_eff0": row["configured_pmt_rho_eff1_over_eff0"],
                "configured_pmt_correction_product": row["configured_pmt_correction_product"],
            })
    rank_columns = [
        "family", "rank", "node", "direction", "Cs_deviance",
        "delta_D_vs_primary_baseline", "delta_D_vs_baseline_seed2",
        "delta_D_mc_se_vs_primary", "delta_D_mc_se_vs_seed2",
        "shape_improvement_mc_resolved", "mean_log_effect_vs_primary",
        "mean_log_effect_vs_seed2", "mean_effect_mc_resolved",
        "channel_log_ratio_residual_to_Cs_Data", "ranking_valid",
    ]
    with (stage / "CS_AXIS_RANKING.tsv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rank_columns, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for axis in evaluation["axis_comparisons"]:
            for row in axis["ordered_rows"]:
                writer.writerow({
                    "family": axis["family"],
                    "rank": "" if row["Cs_within_axis_rank"] is None else row["Cs_within_axis_rank"],
                    "node": row["node"],
                    "direction": row["direction"],
                    "Cs_deviance": row["Cs_deviance"],
                    "delta_D_vs_primary_baseline": row["delta_D_vs_primary_baseline"],
                    "delta_D_vs_baseline_seed2": row["delta_D_vs_baseline_seed2"],
                    "delta_D_mc_se_vs_primary": row["delta_D_bootstrap_vs_primary"]["mc_bootstrap_se"],
                    "delta_D_mc_se_vs_seed2": row["delta_D_bootstrap_vs_seed2"]["mc_bootstrap_se"],
                    "shape_improvement_mc_resolved": int(row["shape_improvement_mc_resolved"]),
                    "mean_log_effect_vs_primary": row["mean_log_effect_vs_primary"],
                    "mean_log_effect_vs_seed2": row["mean_log_effect_vs_seed2"],
                    "mean_effect_mc_resolved": int(row["mean_effect_mc_resolved"]),
                    "channel_log_ratio_residual_to_Cs_Data": row["channel_log_ratio_residual_to_Cs_Data"],
                    "ranking_valid": int(axis["ranking_valid_after_baseline_closure"]),
                })
    co_columns = list(evaluation["Co60_diagnostic_only"]["rows"][0])
    with (stage / "CO_DIAGNOSTIC.tsv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=co_columns, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(evaluation["Co60_diagnostic_only"]["rows"])
    shutil.copyfile(stage / "backend/bootstrap.tsv", stage / "MC_NOISE_BOOTSTRAP.tsv")
    shutil.copyfile(stage / "backend/backend_status.json", stage / "BACKEND_STATUS.json")

    lines = [
        "# Non-GdLS center OAT pilot (exploratory only)",
        "",
        f"Center OAT ranking gate: **{'PASS' if evaluation['center_OAT_ranking_valid'] else 'FAIL'}**.",
        "No global winner or physical parameter is finalized.",
        "",
        "Primary: Cs-137 full latent raw-on/raw-off/MC-auxiliary Poisson deviance, "
        "fixed a=0 and g=1, 35--58 NPE, alpha scale 0.988. Co-60 is diagnostic only.",
        "",
        "## Independent-baseline MC closure",
        "",
        "| source | status | |log mean ratio| | mean gate | |Delta log channel ratio| | channel gate |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for source, closure in evaluation["baseline_seed_closure"].items():
        lines.append(
            f"| {source} | {'PASS' if closure['pass'] else 'FAIL'} | "
            f"{closure['mean_log_difference_abs']:.5g} | "
            f"{closure['mean_gate_max_1percent_or_3combined_mc_se']:.5g} | "
            f"{closure['channel_log_ratio_difference_abs']:.5g} | "
            f"{closure['channel_gate_3combined_mc_se']:.5g} |"
        )
    lines += ["", "## Cs-only within-axis ordering", ""]
    for axis in evaluation["axis_comparisons"]:
        lines += [
            f"### {axis['family']}",
            "",
            "| rank | node | D | DeltaD vs base1 | DeltaD vs base2 | MC-resolved shape improvement |",
            "|---:|---|---:|---:|---:|---:|",
        ]
        for row in axis["ordered_rows"]:
            rank = row["Cs_within_axis_rank"] if row["Cs_within_axis_rank"] is not None else "invalid"
            lines.append(
                f"| {rank} | {row['node']} | {row['Cs_deviance']:.6g} | "
                f"{row['delta_D_vs_primary_baseline']:+.6g} | "
                f"{row['delta_D_vs_baseline_seed2']:+.6g} | "
                f"{'yes' if row['shape_improvement_mc_resolved'] else 'no'} |"
            )
        lines += ["", axis["directional_interpretation"], ""]
    lines += [
        "## Interpretation limits",
        "",
        "- Co-60 is already unblinded and previously failed spectral transfer; OAT-node values never enter ordering. Its baseline pair is used only for the technical MC-realization closure gate.",
        "- The rho quantity is efficiency(PMT1)/efficiency(PMT0); the channel ratio is an aggregate diagnostic, not a PMT fit.",
        "- The +/-10 mm nodes are local center sensitivity only. +20 cm is reserved for a separate one-shot validation; -20 cm is lower-trust diagnostic only. Neither is read here.",
        "- Outer-node preferences are unbracketed directions. PDE, coverage, reflectivity, and collection remain non-identifiable.",
        "- Bootstrap spreads are MC-noise propagation, not confidence intervals.",
        "",
    ]
    (stage / "NON_GDLS_OAT_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def output_hashes(stage: Path) -> dict[str, str]:
    return {
        str(path.relative_to(stage)): sha256(path)
        for path in sorted(stage.rglob("*"))
        if path.is_file() and path.name != "PROVENANCE.json"
    }


def run_backend(
    binary: Path,
    specs: Path,
    cs_data: Path,
    co_data: Path,
    background: Path,
    output: Path,
    replicates: int,
    seed: int,
    jobs: int,
) -> list[str]:
    command = [
        str(binary), "--specs", str(specs), "--cs-data", str(cs_data),
        "--co-data", str(co_data), "--background", str(background),
        "--output", str(output), "--replicates", str(replicates),
        "--seed", str(seed), "--jobs", str(jobs),
    ]
    subprocess.run(command, cwd=REPO, check=True)
    return command


def command_run(preflight_sha256: str) -> None:
    require(not OUTPUT.exists(), f"refusing to overwrite output: {OUTPUT}")
    inputs, preflight = validate_preflight(preflight_sha256)
    pre_snapshot = snapshot(inputs["all_input_paths"])
    stage = Path(tempfile.mkdtemp(prefix=f".{OUTPUT.name}.stage.", dir=OUTPUT.parent))
    try:
        binary = stage / "analyze_non_gdls_oat_cs"
        specs_path = stage / "normalized_specs.tsv"
        expected_specs = build_specs(inputs, specs_path)
        compile_cpp(ANALYZER, binary, pthread=True)
        backend_dir = stage / "backend"
        command = run_backend(
            binary, specs_path, CS_DATA, CO_DATA, BACKGROUND, backend_dir,
            BOOTSTRAP_REPLICATES, BOOTSTRAP_SEED, ANALYSIS_JOBS,
        )
        backend = validate_backend(
            backend_dir, expected_specs, BOOTSTRAP_REPLICATES,
            BOOTSTRAP_SEED, ANALYSIS_JOBS,
        )
        evaluation = evaluate(backend, inputs["points"])
        write_results(stage, evaluation, backend)
        post_inputs = validate_production_inputs()
        post_snapshot = snapshot(post_inputs["all_input_paths"])
        require(post_snapshot == pre_snapshot, "production input/source race detected")
        require(validate_preflight(preflight_sha256)[1] == preflight,
                "preflight/source race detected after analysis")
        provenance = {
            "schema_version": 1,
            "status": "complete",
            "preflight": {"path": str(PREFLIGHT), "sha256": preflight_sha256},
            "command": command,
            "sources": {
                "analyzer": {"path": str(ANALYZER), "sha256": sha256(ANALYZER)},
                "wrapper": {"path": str(WRAPPER), "sha256": sha256(WRAPPER)},
                "protocol": {"path": str(PROTOCOL), "sha256": sha256(PROTOCOL)},
                "driver": {"path": str(DRIVER), "sha256": sha256(DRIVER)},
                "compiled_binary_sha256": sha256(binary),
            },
            "input_snapshot_pre_and_post_identical": True,
            "input_snapshot": pre_snapshot,
            "output_hashes_excluding_provenance": output_hashes(stage),
            "raw_input_artifacts_modified": False,
            "new_position_Data_physics_opened": False,
        }
        write_json(stage / "PROVENANCE.json", provenance)
        required = {
            "NON_GDLS_OAT_SUMMARY.json", "NON_GDLS_OAT_METRICS.tsv",
            "CS_AXIS_RANKING.tsv", "CO_DIAGNOSTIC.tsv", "MC_NOISE_BOOTSTRAP.tsv",
            "NON_GDLS_OAT_REPORT.md", "BACKEND_STATUS.json", "PROVENANCE.json",
        }
        require(required.issubset({path.name for path in stage.iterdir()}),
                "staged output is incomplete")
        os.rename(stage, OUTPUT)
        print(f"Output: {OUTPUT}")
        print(f"Summary SHA256: {sha256(OUTPUT / 'NON_GDLS_OAT_SUMMARY.json')}")
        print(f"Provenance SHA256: {sha256(OUTPUT / 'PROVENANCE.json')}")
    except Exception:
        # Preserve a failed stage for forensic inspection; never install it as
        # the versioned result and never overwrite a later run.
        print(f"FAILED STAGE PRESERVED: {stage}", file=sys.stderr)
        raise


def read_fixture_specs(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    for row in rows:
        row["expected_events"] = int(row["expected_events"])
    return rows


def expect_failure(function, label: str) -> None:
    try:
        function()
    except (ContractError, ValueError, KeyError):
        return
    raise ContractError(f"negative self-test did not fail: {label}")


def command_self_test() -> None:
    validate_design_contract()
    with tempfile.TemporaryDirectory(prefix="non_gdls_oat_selftest.") as raw:
        work = Path(raw)
        generator = work / "make_synthetic"
        analyzer = work / "analyzer"
        compile_cpp(SYNTHETIC_GENERATOR, generator)
        compile_cpp(ANALYZER, analyzer, pthread=True)
        subprocess.run([str(generator), str(work / "inputs")], check=True)
        specs_path = work / "inputs/specs.tsv"
        expected_specs = read_fixture_specs(specs_path)
        output1 = work / "output1"
        output2 = work / "output2"
        for output in (output1, output2):
            run_backend(
                analyzer, specs_path, work / "inputs/cs_data.root",
                work / "inputs/co_data.root", work / "inputs/background.root",
                output, 12, BOOTSTRAP_SEED, 2,
            )
            validated = validate_backend(output, expected_specs, 12, BOOTSTRAP_SEED, 2)
            result = evaluate(validated, {
                node: {
                    "parameters": {
                        "pmt0_efficiency_corr": (
                            1.0 / math.sqrt(0.65) if node == "pmt_rho_0p65_gm1"
                            else 1.0 / math.sqrt(0.85) if node == "pmt_rho_0p85_gm1"
                            else 1.0 / math.sqrt(0.75)
                        ),
                        "pmt1_efficiency_corr": (
                            math.sqrt(0.65) if node == "pmt_rho_0p65_gm1"
                            else math.sqrt(0.85) if node == "pmt_rho_0p85_gm1"
                            else math.sqrt(0.75)
                        ),
                    }
                }
                for node in NODE_ORDER
            })
            require(result["global_winner"] is None and result["parameter_finalized"] is False,
                    "self-test produced forbidden global/final result")
            require(all(axis["Co60_used_in_ranking"] is False
                        for axis in result["axis_comparisons"]),
                    "self-test leaked Co into ranking")
            forced_failure_backend = copy.deepcopy(validated)
            forced_failure_backend["nominal"][("baseline_seed2", "Cs137")][
                "mean_all_generated"
            ] *= 1.25
            forced_failure = evaluate(forced_failure_backend, {
                node: {
                    "parameters": {
                        "pmt0_efficiency_corr": (
                            1.0 / math.sqrt(0.65) if node == "pmt_rho_0p65_gm1"
                            else 1.0 / math.sqrt(0.85) if node == "pmt_rho_0p85_gm1"
                            else 1.0 / math.sqrt(0.75)
                        ),
                        "pmt1_efficiency_corr": (
                            math.sqrt(0.65) if node == "pmt_rho_0p65_gm1"
                            else math.sqrt(0.85) if node == "pmt_rho_0p85_gm1"
                            else math.sqrt(0.75)
                        ),
                    }
                }
                for node in NODE_ORDER
            })
            require(forced_failure["center_OAT_ranking_valid"] is False,
                    "forced closure failure did not invalidate pilot")
            require(all(
                axis["directional_sensitivity_only"] is False
                and "closure failed" in axis["directional_interpretation"]
                and all(row["Cs_within_axis_rank"] is None for row in axis["ordered_rows"])
                for axis in forced_failure["axis_comparisons"]
            ), "closure failure leaked rank/direction")
        for name in ("nominal.tsv", "bootstrap.tsv", "backend_status.json"):
            require((output1 / name).read_bytes() == (output2 / name).read_bytes(),
                    f"fresh-process deterministic replay failed: {name}")

        broken = work / "broken"
        shutil.copytree(output1, broken)
        rows = (broken / "bootstrap.tsv").read_text(encoding="utf-8").splitlines()
        (broken / "bootstrap.tsv").write_text("\n".join(rows[:-1]) + "\n", encoding="utf-8")
        expect_failure(
            lambda: validate_backend(broken, expected_specs, 12, BOOTSTRAP_SEED, 2),
            "missing bootstrap row",
        )
        shutil.copyfile(output1 / "bootstrap.tsv", broken / "bootstrap.tsv")
        status = load_json(broken / "backend_status.json")
        status["method"]["fixed_gain"] = 1.01
        write_json(broken / "backend_status.json", status)
        expect_failure(
            lambda: validate_backend(broken, expected_specs, 12, BOOTSTRAP_SEED, 2),
            "gain mutation",
        )
        mutated_specs = [dict(row) for row in expected_specs]
        mutated_specs[1]["family"] = "unauthorized"
        expect_failure(
            lambda: validate_backend(output1, mutated_specs, 12, BOOTSTRAP_SEED, 2),
            "unauthorized family mutation",
        )
    print("NON_GDLS_OAT_SELF_TEST PASS")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("self-test", help="run synthetic/replay/negative regressions")
    subparsers.add_parser("preflight", help="create the one-time no-output input lock")
    run = subparsers.add_parser("run", help="execute the frozen one-shot production analysis")
    run.add_argument("--preflight-sha256", required=True)
    return parser.parse_args()


def main() -> int:
    try:
        arguments = parse_args()
        if arguments.command == "self-test":
            command_self_test()
        elif arguments.command == "preflight":
            create_preflight()
        elif arguments.command == "run":
            command_run(arguments.preflight_sha256)
        else:
            raise ContractError(f"unknown command: {arguments.command}")
        return 0
    except (ContractError, subprocess.CalledProcessError, OSError, ValueError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
