#!/usr/bin/env python3
"""Prepare the isolated approximate L1/R=.57 center high-energy pilot.

This driver intentionally stops at a hash-locked ROOT0 dry manifest.  It never
executes RAT.  A separate, explicit post-QA launch must replay the commands
recorded here.  The small single-seed sample is a time-bounded pilot, not a
production resolution determination.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]

if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from simulation.studies.data_mc_optical_scan import optical_scan as optics  # noqa: E402
from simulation.studies.mono_e_resolution import mono_e_study as mono  # noqa: E402


SCHEMA_VERSION = 4
STUDY = "approximate_pilot_fixed_center_high_energy_mono_e_resolution"
ENERGIES_KEV = (
    950.0,
    1000.0,
    1050.0,
    1900.0,
    2000.0,
    2100.0,
    3800.0,
    4000.0,
    4200.0,
    7600.0,
    8000.0,
    8400.0,
)
NOMINAL_ENERGIES_MEV = (1.0, 2.0, 4.0, 8.0)
BRACKET_FACTORS = (0.95, 1.0, 1.05)
R_EFF = 0.57
GDLS_ATTENUATION_SCALE = 1.0
EVENTS_PER_POINT = 5_000
JOBS_PER_POINT = 24
BASE_SEED = 1_808_250_001
POINT_SEED_SPACING = 100_000
DESIGN_DIR = (
    REPO
    / "simulation/studies/mono_e_resolution/generated/"
    "approx_l1_r057_gm1_high_energy_center_5000evt_v1"
)
OUTPUT_DIR = (
    REPO
    / "results/simulation/mono_e_resolution/"
    "20260825_approx_l1_r057_gm1_high_energy_center_5000evt_seed1"
)
DRY_SNAPSHOT = DESIGN_DIR / "dry_manifests/seed1_run_manifest.json"
AUDIT_PATH = DESIGN_DIR / "PRE_RAT_HOLD.json"


class PilotError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise PilotError(message)


def sha256(path: Path) -> str:
    require(path.is_file() and path.stat().st_size > 0, f"missing/empty: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(path)


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError) as error:
        raise PilotError(f"cannot read JSON {path}: {error}") from error


def design_inputs() -> list[Path]:
    paths = {
        Path(__file__).resolve(),
        Path(mono.__file__).resolve(),
        Path(optics.__file__).resolve(),
        optics.SURFACES_PATH.resolve(),
        *(path.resolve() for path in optics.MD_DB_DIR.rglob("*") if path.is_file()),
    }
    return sorted(paths)


def point_artifacts(point: dict[str, Any]) -> list[Path]:
    return sorted(
        {
            Path(point["initializer"]).resolve(),
            Path(point["macro"]).resolve(),
            Path(point["parameters_file"]).resolve(),
        }
    )


def nominal_parameters() -> dict[str, Any]:
    parameters = mono.base_optical_parameters(
        R_EFF, GDLS_ATTENUATION_SCALE, False
    )
    parameters["source_x_mm"] = 0.0
    optics.validate_parameters(parameters)
    require(
        not mono.needs_gdls_full_record_override(parameters),
        "nominal L1 pilot must not create a GdLS override",
    )
    return parameters


def generate_design() -> None:
    require(
        not DESIGN_DIR.exists() or not any(DESIGN_DIR.iterdir()),
        f"design directory is not empty: {DESIGN_DIR}",
    )
    require(not OUTPUT_DIR.exists(), f"output path already exists: {OUTPUT_DIR}")
    DESIGN_DIR.mkdir(parents=True, exist_ok=True)
    curves = optics.load_base_curves()
    geometry = mono.assert_global_geometry()
    base = nominal_parameters()
    points: list[dict[str, Any]] = []
    for index, energy_kev in enumerate(ENERGIES_KEV):
        identifier = mono.point_id(0.0, energy_kev)
        directory = DESIGN_DIR / identifier
        initializer_path = directory / "initialize.mac"
        macro_path = directory / "mono_e.mac"
        parameters_path = directory / "parameters.json"
        initializer, diagnostics = optics.build_initializer(base, curves, None)
        require(
            diagnostics.get("gdls_full_record_override_loaded") is False,
            "nominal L1 initializer unexpectedly loaded a GdLS override",
        )
        required_geometry = (
            "/rat/db/set GEO[target_GdLS] size [500.0,85.0,79.1176470588235]",
            "/rat/db/set GEO[target_GdLS] position [0.0,0.0,-18.8823529411765]",
        )
        require(
            all(line in initializer for line in required_geometry),
            "initializer lost exact-2-L geometry",
        )
        write_text(initializer_path, initializer)
        write_text(macro_path, mono.mono_macro(initializer_path, 0.0, energy_kev))
        payload = {
            "schema_version": SCHEMA_VERSION,
            "index": index,
            "id": identifier,
            "particle": mono.PARTICLE,
            "kinetic_energy_kev": energy_kev,
            "vertex_global_mm": [0.0, 0.0, mono.VERTEX_GLOBAL_Z_MM],
            "direction": "isotropic_4pi_gun2_zero_momentum_vector",
            "r_eff_flat_wet_dry": R_EFF,
            "gdls_attenuation_scale": GDLS_ATTENUATION_SCALE,
            "gdls_force_full_record_override": False,
            "gdls_full_record_override_loaded": False,
            "gdls_override": None,
            "pmt_efficiency_corr_id0_id1": list(mono.PMT_EFFICIENCY_CORR),
            "pmt_efficiency_corr_contract": mono.pmt_efficiency_corr_contract(),
            "optical_parameters": base,
            "derived_optics": diagnostics,
            "initializer": str(initializer_path.resolve()),
            "macro": str(macro_path.resolve()),
            "parameters_file": str(parameters_path.resolve()),
        }
        write_json(parameters_path, payload)
        locked = dict(payload)
        locked["artifact_sha256"] = {
            str(path): sha256(path) for path in point_artifacts(payload)
        }
        points.append(locked)

    design = {
        "schema_version": SCHEMA_VERSION,
        "study": STUDY,
        "status": "approximate_pilot_single_seed_conditional",
        "description": (
            "Time-bounded center-only mono-electron pilot at exact nominal GdLS "
            "Lscale=1, tied R_eff=.57 and GM1; no detector data are used."
        ),
        "generated_dir": str(DESIGN_DIR.resolve()),
        "output_dir_contract": str(OUTPUT_DIR.resolve()),
        "r_eff_flat_wet_dry": R_EFF,
        "gdls_attenuation_scale": GDLS_ATTENUATION_SCALE,
        "gdls_force_full_record_override": False,
        "gdls_full_record_override_loaded": False,
        "gdls_override": None,
        "pmt_efficiency_corr_id0_id1": list(mono.PMT_EFFICIENCY_CORR),
        "pmt_efficiency_corr_contract": mono.pmt_efficiency_corr_contract(),
        "response_transfer": {"r_extra_a": 0.0, "gain": 1.0},
        "particle": mono.PARTICLE,
        "kinetic_energies_kev": list(ENERGIES_KEV),
        "nominal_energies_mev": list(NOMINAL_ENERGIES_MEV),
        "bracket_factors": list(BRACKET_FACTORS),
        "vertex_global_mm": [0.0, 0.0, mono.VERTEX_GLOBAL_Z_MM],
        "events_per_point_contract": EVENTS_PER_POINT,
        "jobs_per_point_contract": JOBS_PER_POINT,
        "base_seed_contract": BASE_SEED,
        "point_seed_spacing": POINT_SEED_SPACING,
        "pre_rat_state": "HOLD_pending_independent_QA",
        "interpretation": (
            "Approximate/single-seed conditional MC curve only; not a calibrated "
            "detector resolution measurement and not a replacement for Data."
        ),
        "fixed_geometry": {
            "fill": "exact_2L_underfill",
            "placement_assertion": geometry,
            "target_global_center_z_mm": mono.VERTEX_GLOBAL_Z_MM,
            "target_global_z_bounds_mm": list(mono.LIQUID_GLOBAL_Z_BOUNDS_MM),
        },
        "input_sha256": {str(path): sha256(path) for path in design_inputs()},
        "points": points,
    }
    path = DESIGN_DIR / "design.json"
    write_json(path, design)
    verify_design(path)
    print(f"Generated {len(points)} approximate pilot points: {path}")


def verify_design(path: Path) -> dict[str, Any]:
    require(path.resolve() == (DESIGN_DIR / "design.json").resolve(), "wrong design path")
    design = load_json(path)
    require(design.get("schema_version") == SCHEMA_VERSION, "wrong schema")
    require(design.get("study") == STUDY, "wrong study")
    require(design.get("kinetic_energies_kev") == list(ENERGIES_KEV), "wrong energies")
    require(design.get("r_eff_flat_wet_dry") == R_EFF, "wrong R_eff")
    require(design.get("gdls_attenuation_scale") == 1.0, "wrong Lscale")
    require(design.get("gdls_override") is None, "unexpected GdLS override")
    require(design.get("gdls_full_record_override_loaded") is False, "override loaded")
    require(design.get("pmt_efficiency_corr_id0_id1") == list(mono.PMT_EFFICIENCY_CORR), "wrong GM1")
    require(design.get("response_transfer") == {"r_extra_a": 0.0, "gain": 1.0}, "wrong response transfer")
    require(design.get("events_per_point_contract") == EVENTS_PER_POINT, "wrong events")
    require(design.get("jobs_per_point_contract") == JOBS_PER_POINT, "wrong jobs")
    require(design.get("base_seed_contract") == BASE_SEED, "wrong seed")
    recorded = {Path(key).resolve(): value for key, value in design["input_sha256"].items()}
    inputs = design_inputs()
    require(set(recorded) == set(inputs), "design input set changed")
    for source in inputs:
        require(recorded[source] == sha256(source), f"design input changed: {source}")
    points = design.get("points")
    require(isinstance(points, list) and len(points) == 12, "design must have 12 points")
    base = nominal_parameters()
    for index, (point, energy) in enumerate(zip(points, ENERGIES_KEV)):
        require(point.get("index") == index, "point order changed")
        require(point.get("id") == mono.point_id(0.0, energy), "point id changed")
        require(point.get("kinetic_energy_kev") == energy, "point energy changed")
        require(point.get("optical_parameters") == base, "point optics changed")
        require(point.get("gdls_override") is None, "point override appeared")
        require(point.get("gdls_full_record_override_loaded") is False, "point override loaded")
        artifacts = point_artifacts(point)
        locks = {Path(key).resolve(): value for key, value in point["artifact_sha256"].items()}
        require(set(locks) == set(artifacts), "point artifact set changed")
        for artifact in artifacts:
            require(locks[artifact] == sha256(artifact), f"point artifact changed: {artifact}")
        parameters = load_json(Path(point["parameters_file"]))
        expected = dict(point)
        expected.pop("artifact_sha256")
        require(parameters == expected, "parameters record changed")
        require(
            Path(point["macro"]).read_text(encoding="utf-8")
            == mono.mono_macro(Path(point["initializer"]), 0.0, energy),
            "mono-electron macro changed",
        )
    return design


def run_specs(design: dict[str, Any]) -> list[dict[str, Any]]:
    specs = []
    for point in design["points"]:
        seed = BASE_SEED + int(point["index"]) * POINT_SEED_SPACING
        require(seed + JOBS_PER_POINT - 1 < 2_147_483_647, "seed exceeds RAT limit")
        specs.append(
            {
                "point": point["id"],
                "point_index": point["index"],
                "kinetic_energy_kev": point["kinetic_energy_kev"],
                "events": EVENTS_PER_POINT,
                "jobs": JOBS_PER_POINT,
                "seed": seed,
                "seed_last_worker": seed + JOBS_PER_POINT - 1,
                "macro": point["macro"],
                "initializer": point["initializer"],
                "parameters_file": point["parameters_file"],
                "gdls_override": None,
                "output": str((OUTPUT_DIR / point["id"] / "mono_e.root").resolve()),
                "status": "dry_run",
            }
        )
    return specs


def scan_collisions(specs: list[dict[str, Any]]) -> dict[str, Any]:
    owned_ranges = [(row["seed"], row["seed_last_worker"], row["point"]) for row in specs]
    owned_outputs = {Path(row["output"]).resolve() for row in specs}
    require(len({seed for low, high, _ in owned_ranges for seed in range(low, high + 1)}) == 288, "owned seeds overlap")
    require(len(owned_outputs) == 12, "owned outputs overlap")
    collisions: list[dict[str, Any]] = []
    manifests = 0
    ranges = 0
    for manifest_path in sorted((REPO / "results").rglob("run_manifest.json")):
        if manifest_path.resolve() == (OUTPUT_DIR / "run_manifest.json").resolve():
            continue
        payload = load_json(manifest_path)
        runs = payload.get("runs") if isinstance(payload, dict) else None
        if not isinstance(runs, list):
            continue
        manifests += 1
        for run in runs:
            if not isinstance(run, dict):
                continue
            low, high = run.get("seed"), run.get("seed_last_worker")
            if isinstance(low, int) and isinstance(high, int) and high >= low:
                ranges += 1
                for own_low, own_high, label in owned_ranges:
                    if max(low, own_low) <= min(high, own_high):
                        collisions.append({"type": "seed", "point": label, "manifest": str(manifest_path), "range": [low, high]})
            raw_output = run.get("output")
            if isinstance(raw_output, str) and Path(raw_output).resolve() in owned_outputs:
                collisions.append({"type": "output", "manifest": str(manifest_path), "output": raw_output})
    require(not collisions, f"global collision: {collisions[:1]}")
    return {
        "owned_worker_seeds": 288,
        "owned_output_paths": 12,
        "other_run_manifests_scanned": manifests,
        "other_seed_ranges_scanned": ranges,
        "global_collisions": 0,
    }


def prepare_dry() -> None:
    design_path = DESIGN_DIR / "design.json"
    design = verify_design(design_path)
    require(not OUTPUT_DIR.exists(), f"output path exists: {OUTPUT_DIR}")
    specs = run_specs(design)
    collision_audit = scan_collisions(specs)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=False)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "study": STUDY,
        "status": "dry_run_HOLD_pending_independent_QA",
        "design": str(design_path.resolve()),
        "design_sha256": sha256(design_path),
        "events_per_point": EVENTS_PER_POINT,
        "jobs_per_run": JOBS_PER_POINT,
        "base_seed": BASE_SEED,
        "point_seed_spacing": POINT_SEED_SPACING,
        "r_eff_flat_wet_dry": R_EFF,
        "gdls_attenuation_scale": GDLS_ATTENUATION_SCALE,
        "gdls_override": None,
        "pmt_efficiency_corr_id0_id1": list(mono.PMT_EFFICIENCY_CORR),
        "response_transfer": {"r_extra_a": 0.0, "gain": 1.0},
        "approximate_pilot": True,
        "single_seed_conditional": True,
        "global_collision_audit": collision_audit,
        "runs": specs,
    }
    manifest_path = OUTPUT_DIR / "run_manifest.json"
    write_json(manifest_path, manifest)
    write_json(DRY_SNAPSHOT, manifest)
    require(manifest_path.read_bytes() == DRY_SNAPSHOT.read_bytes(), "dry snapshot differs")
    require(not any(OUTPUT_DIR.rglob("*.root")), "dry output contains ROOT")
    audit = {
        "schema_version": 1,
        "status": "GREEN_ROOT0_HOLD_pending_independent_QA",
        "design": {"path": str(design_path), "sha256": sha256(design_path)},
        "dry_manifest": {"path": str(DRY_SNAPSHOT), "sha256": sha256(DRY_SNAPSHOT)},
        "live_dry_manifest": {"path": str(manifest_path), "sha256": sha256(manifest_path)},
        "driver": {"path": str(Path(__file__).resolve()), "sha256": sha256(Path(__file__).resolve())},
        "physics_contract": {
            "Lscale": 1.0,
            "Rwet_Rdry": [0.57, 0.57],
            "GM1_exact": list(mono.PMT_EFFICIENCY_CORR),
            "r_extra_a": 0.0,
            "gain": 1.0,
            "GdLS_override": None,
        },
        "nodes": 12,
        "events_per_node": EVENTS_PER_POINT,
        "total_events": EVENTS_PER_POINT * 12,
        "jobs_per_node": JOBS_PER_POINT,
        "root_file_count": 0,
        "collision_audit": collision_audit,
        "runtime_basis": {
            "prior_L2_R056_20k_sum_wall_minutes_per_seed": "38-39",
            "linear_5k_estimate_minutes": 9.4,
            "conservative_MC_budget_minutes": "12-14",
            "whole_task_deadline_minutes": 20,
        },
        "interpretation": "approximate pilot / single-seed conditional curve only",
    }
    write_json(AUDIT_PATH, audit)
    for spec in specs:
        command = [
            str(REPO / "simulation/run.sh"),
            "--macro", spec["macro"],
            "--events", str(EVENTS_PER_POINT),
            "--jobs", str(JOBS_PER_POINT),
            "--seed", str(spec["seed"]),
            "--output", spec["output"],
            "--validation", "outntuple",
        ]
        print("DRY", spec["point"], " ".join(command))
    print(f"Design SHA256 {sha256(design_path)}")
    print(f"Dry SHA256 {sha256(DRY_SNAPSHOT)}")
    print(f"Audit SHA256 {sha256(AUDIT_PATH)}")


def verify_all() -> None:
    design = verify_design(DESIGN_DIR / "design.json")
    snapshot = load_json(DRY_SNAPSHOT)
    require(snapshot.get("design_sha256") == sha256(DESIGN_DIR / "design.json"), "dry design SHA mismatch")
    require(snapshot.get("runs") == run_specs(design), "dry run specs changed")
    require(snapshot.get("global_collision_audit") == scan_collisions(snapshot["runs"]), "collision audit changed")
    require((OUTPUT_DIR / "run_manifest.json").read_bytes() == DRY_SNAPSHOT.read_bytes(), "live/snapshot differ")
    require(not any(OUTPUT_DIR.rglob("*.root")), "ROOT appeared during HOLD")
    audit = load_json(AUDIT_PATH)
    require(audit.get("root_file_count") == 0, "audit is not ROOT0")
    print("Approximate L1/R=.57 high-energy pilot dry contract GREEN")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("design", "dry", "verify"))
    return parser.parse_args()


def main() -> int:
    try:
        command = parse_args().command
        if command == "design":
            generate_design()
        elif command == "dry":
            prepare_dry()
        else:
            verify_all()
        return 0
    except (PilotError, OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
