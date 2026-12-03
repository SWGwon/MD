#!/usr/bin/env python3
"""Frozen conditional energy-resolution production contract.

This wrapper leaves the hash-locked mono-electron design, driver, and analyzer
unchanged.  The primary result uses the physical-boundary representative a=0
and propagates the unmodified 500 fixed-R Cs draws.  A legacy a=0.11 response
is evaluated separately as a sensitivity diagnostic and can never overwrite or
replace the primary summary.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any


SCRIPT = Path(__file__).resolve()
STUDY_DIR = SCRIPT.parent
PROJECT_ROOT = STUDY_DIR.parents[2]
DRIVER = STUDY_DIR / "mono_e_study.py"
ANALYZER = STUDY_DIR / "analyze_mono_e_response.cpp"
DESIGN = STUDY_DIR / "generated/conditional_l2_r056_gm1_exactcs_schema3/design.json"
PRIMARY_RUN = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed1"
)
REPLICATE_RUN = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed2"
)
FIT_DIR = (
    PROJECT_ROOT
    / "results/data_mc/template_fit/"
    "20260820_cs137_l2_pooled200k_common_w0_alpha0988_fixed_r056_bootstrap500_b26"
)
RAW_DRAWS = FIT_DIR / "bootstrap_r_extra_fixed_R_eff.txt"
BOUNDARY_INTERPRETATION = FIT_DIR / "FIXED_R_BOUNDARY_BOOTSTRAP_INTERPRETATION.json"
PREFLIGHT_OUTPUT = DESIGN.parent / "ENERGY_ANALYSIS_PREFLIGHT.json"
SENSITIVITY_OUTPUT = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_a011_sensitivity"
)

EXPECTED_HASHES = {
    "driver": "cda4fcd9ac6bf2385ef4d464c8e59e0c3d2581c3f7ab8dd3c4529c66337fb3b7",
    "analyzer": "4574df41a85b4114ccc67fc69a4b4c3fb49a75beafc124c5bf3f8a372f342474",
    "design": "fd5444d3415351826d3d5207f4c92d8fa5401757771187c30acd9217287955a4",
    "raw_draws": "aaee5cd1d04b4420873906c623fbf84c7c0b25ecb1fb7adac55df6a9acac8a57",
    "boundary_interpretation": (
        "e8e1e9828287c370c67af490dbd95377de3b6a3d05ac5b6d6a83416cfc4de980"
    ),
}
EXPECTED_PMT = [1.1545479515879176, 0.8661398590025138]
NOMINAL_A = 0.0
SENSITIVITY_A = 0.11
BOOTSTRAP_REPLICATES = 500
BOOTSTRAP_SEED = 26082002


class ContractError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def load_driver() -> Any:
    spec = importlib.util.spec_from_file_location("frozen_mono_e_study", DRIVER)
    if spec is None or spec.loader is None:
        raise ContractError("cannot load frozen mono-e driver")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def static_paths() -> dict[str, Path]:
    return {
        "driver": DRIVER,
        "analyzer": ANALYZER,
        "design": DESIGN,
        "raw_draws": RAW_DRAWS,
        "boundary_interpretation": BOUNDARY_INTERPRETATION,
    }


def static_hashes() -> dict[str, str]:
    values = {label: sha256(path) for label, path in static_paths().items()}
    for label, expected in EXPECTED_HASHES.items():
        if values[label] != expected:
            raise ContractError(
                f"frozen {label} hash changed: {values[label]} != {expected}"
            )
    return values


def primary_command() -> list[str]:
    return [
        sys.executable,
        str(DRIVER),
        "analyze",
        "--design",
        str(DESIGN),
        "--output-dir",
        str(PRIMARY_RUN),
        "--fitted-a",
        "0",
        "--fitted-a-draws",
        str(RAW_DRAWS),
        "--bootstrap-replicates",
        str(BOOTSTRAP_REPLICATES),
        "--bootstrap-seed",
        str(BOOTSTRAP_SEED),
        "--replicate-output-dir",
        str(REPLICATE_RUN),
    ]


def worker_seed_set(manifest: dict[str, Any], label: str) -> set[int]:
    seeds: set[int] = set()
    runs = manifest.get("runs")
    if not isinstance(runs, list) or len(runs) != 9:
        raise ContractError(f"{label} manifest must contain exactly nine runs")
    for row in runs:
        low = int(row.get("seed", -1))
        high = int(row.get("seed_last_worker", -2))
        if low < 0 or high < low:
            raise ContractError(f"{label} contains an invalid worker-seed range")
        for seed in range(low, high + 1):
            if seed in seeds:
                raise ContractError(f"duplicate worker seed {seed} within {label}")
            seeds.add(seed)
    if len(seeds) != 9 * 24:
        raise ContractError(f"{label} must declare exactly 216 worker seeds")
    return seeds


def validate_run_manifest(
    path: Path,
    design: dict[str, Any],
    label: str,
    run_directory: Path,
    expected_base_seed: int,
) -> tuple[dict[str, Any], set[int]]:
    manifest = load_json(path)
    if not (
        manifest.get("schema_version") == 3
        and Path(manifest.get("design", "")).resolve() == DESIGN.resolve()
        and manifest.get("design_sha256") == EXPECTED_HASHES["design"]
        and float(manifest.get("r_eff_flat_wet_dry", math.nan)) == 0.56
        and float(manifest.get("gdls_attenuation_scale", math.nan)) == 2.0
        and int(manifest.get("base_seed", -1)) == expected_base_seed
        and int(manifest.get("events_per_point", -1)) == 100000
        and int(manifest.get("jobs_per_run", -1)) == 24
    ):
        raise ContractError(f"{label} manifest differs from the frozen optical point")
    point_by_index = {int(point["index"]): point for point in design["points"]}
    point_ids = {point["id"] for point in point_by_index.values()}
    rows = manifest.get("runs", [])
    if {row.get("point") for row in rows} != point_ids:
        raise ContractError(f"{label} manifest point set differs from the design")
    if {int(row.get("point_index", -1)) for row in rows} != set(range(9)):
        raise ContractError(f"{label} manifest point indices are not exactly 0..8")
    for row in rows:
        point_index = int(row["point_index"])
        point = point_by_index[point_index]
        expected_seed = expected_base_seed + point_index * 100000
        expected_output = (run_directory / point["id"] / "mono_e.root").resolve()
        if int(row.get("events", -1)) != 100000 or int(row.get("jobs", -1)) != 24:
            raise ContractError(f"{label} is not the 100k-per-point/jobs24 run")
        if not (
            row.get("point") == point["id"]
            and int(row.get("seed", -1)) == expected_seed
            and int(row.get("seed_last_worker", -1)) == expected_seed + 23
            and Path(row.get("output", "")).resolve() == expected_output
            and Path(row.get("macro", "")).resolve() == Path(point["macro"]).resolve()
            and Path(row.get("initializer", "")).resolve()
            == Path(point["initializer"]).resolve()
            and Path(row.get("parameters_file", "")).resolve()
            == Path(point["parameters_file"]).resolve()
            and float(row.get("kinetic_energy_kev", math.nan))
            == float(point["kinetic_energy_kev"])
            and row.get("vertex_global_mm") == point["vertex_global_mm"]
        ):
            raise ContractError(
                f"{label} point {point_index} seed/path/design transfer mismatch"
            )
    return manifest, worker_seed_set(manifest, label)


def validate_contract() -> dict[str, Any]:
    wrapper_before = sha256(SCRIPT)
    before = static_hashes()
    module = load_driver()
    design = load_json(DESIGN)
    module.verify_design(design, DESIGN)
    if not (
        design.get("schema_version") == 3
        and float(design.get("r_eff_flat_wet_dry", math.nan)) == 0.56
        and float(design.get("gdls_attenuation_scale", math.nan)) == 2.0
        and design.get("pmt_efficiency_corr_id0_id1") == EXPECTED_PMT
        and design.get("gdls_full_record_override_loaded") is True
        and len(design.get("points", [])) == 9
    ):
        raise ContractError("design differs from the frozen exact-Cs optical point")
    draws = module.read_fitted_a_draws(RAW_DRAWS)
    if len(draws) != BOOTSTRAP_REPLICATES:
        raise ContractError("raw fitted-a file must contain exactly 500 draws")
    boundary = load_json(BOUNDARY_INTERPRETATION)
    if not (
        boundary.get("status") == "conditional_fixed_R_boundary_propagation_ready"
        and float(boundary.get("fixed_R_eff", math.nan)) == 0.56
        and float(boundary.get("nominal_a_for_physics_propagation", math.nan)) == 0.0
        and boundary.get("raw_draws", {}).get("replicates") == 500
        and boundary.get("raw_draws", {}).get("values_modified_or_rounded") is False
        and boundary.get("physical_boundary_tie", {}).get("tie_gate_pass") is True
    ):
        raise ContractError("fixed-R boundary interpretation contract failed")
    primary_manifest, primary_seeds = validate_run_manifest(
        PRIMARY_RUN / "run_manifest.json", design, "primary", PRIMARY_RUN, 46082001
    )
    replicate_manifest, replicate_seeds = validate_run_manifest(
        REPLICATE_RUN / "run_manifest.json",
        design,
        "replicate",
        REPLICATE_RUN,
        56082001,
    )
    if not primary_seeds.isdisjoint(replicate_seeds):
        raise ContractError("primary and replicate worker seeds overlap")
    after = static_hashes()
    if before != after:
        raise ContractError("frozen source/input changed during preflight")
    if sha256(SCRIPT) != wrapper_before:
        raise ContractError("energy contract wrapper changed during preflight")
    return {
        "module": module,
        "design": design,
        "static_hashes": before,
        "primary_manifest": primary_manifest,
        "replicate_manifest": replicate_manifest,
        "primary_manifest_sha256": sha256(PRIMARY_RUN / "run_manifest.json"),
        "replicate_manifest_sha256": sha256(REPLICATE_RUN / "run_manifest.json"),
        "primary_seed_count": len(primary_seeds),
        "replicate_seed_count": len(replicate_seeds),
        "wrapper_sha256": wrapper_before,
    }


def manifest_status(manifest: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in manifest["runs"]:
        status = str(row.get("status"))
        counts[status] = counts.get(status, 0) + 1
    return counts


def production_targets() -> list[Path]:
    return [
        PRIMARY_RUN / "mono_e_resolution_summary.json",
        PRIMARY_RUN / "analysis_manifest.json",
        SENSITIVITY_OUTPUT / "ENERGY_RESOLUTION_A011_SENSITIVITY.json",
        SENSITIVITY_OUTPUT / "ENERGY_RESOLUTION_CONTRACT.json",
    ]


def require_absent_paths(paths: list[Path]) -> None:
    existing = [path for path in paths if path.exists()]
    if existing:
        raise ContractError(
            "production output already exists; use a fresh versioned contract/output "
            "instead of overwriting: " + ", ".join(str(path) for path in existing)
        )


def require_absent_production_targets() -> None:
    require_absent_paths(production_targets())


def hash_runtime_inputs(
    manifest_paths: list[Path], spec_groups: list[list[dict[str, Any]]]
) -> dict[str, str]:
    paths = list(manifest_paths)
    for specs in spec_groups:
        for spec in specs:
            root = Path(spec["output"]).resolve()
            paths.extend(
                [
                    root,
                    root.with_suffix(".manifest.json"),
                    root.with_suffix(".validation.json"),
                ]
            )
    if len(set(paths)) != len(paths):
        raise ContractError("duplicate runtime input path in energy analysis snapshot")
    return {str(path): sha256(path) for path in paths}


def runtime_input_snapshot(
    primary_specs: list[dict[str, Any]], replicate_specs: list[dict[str, Any]]
) -> dict[str, str]:
    return hash_runtime_inputs(
        [PRIMARY_RUN / "run_manifest.json", REPLICATE_RUN / "run_manifest.json"],
        [primary_specs, replicate_specs],
    )


def preflight_payload(validated: dict[str, Any]) -> dict[str, Any]:
    primary_status = manifest_status(validated["primary_manifest"])
    replicate_status = manifest_status(validated["replicate_manifest"])
    both_complete = primary_status == {"complete": 9} and replicate_status == {"complete": 9}
    return {
        "schema_version": 1,
        "supersedes_preflight_sha256": [
            "5e9ff96ae46d252bd06d1a0f3b6026832deb3bf5e75244f8f791c5a4c1a9627d",
            "40a8d02a84630835b670088f686266230f0c843637884dc9cdeea4ff67073cfe",
            "34bba234771ad4b39512d5a1c50fba6ee278c363d4c401319bf0bb8a6ed7afb5",
            "963e44c234a4e9afb5a7b41c3cbdf11d73fd6644959c7f81ca69efa878720908",
        ],
        "status": (
            "ready_for_production_analysis"
            if both_complete
            else "prepared_waiting_for_both_exactcs_runs"
        ),
        "real_detector_data_opened": False,
        "root_event_files_opened_by_preflight": False,
        "conditional_optical_point": {
            "gdls_attenuation_scale": 2.0,
            "R_eff": 0.56,
            "pmt_efficiency_corr_id0_id1": EXPECTED_PMT,
        },
        "primary": {
            "nominal_a": NOMINAL_A,
            "raw_fixed_R_draws": str(RAW_DRAWS),
            "raw_draw_count": BOOTSTRAP_REPLICATES,
            "interpretation": (
                "physical a=0 boundary representative plus unmodified raw-draw "
                "MC-and-a propagation envelope"
            ),
        },
        "sensitivity": {
            "fixed_a": SENSITIVITY_A,
            "status": "diagnostic_not_primary",
            "output_directory": str(SENSITIVITY_OUTPUT),
            "interpretation": (
                "fixed-a legacy-point sensitivity evaluated on both independent "
                "mono-e runs with seed closure; never a final fit and never allowed "
                "to overwrite the primary summary"
            ),
        },
        "event_bootstrap": {
            "replicates": BOOTSTRAP_REPLICATES,
            "seed_primary": BOOTSTRAP_SEED,
            "seed_replicate": BOOTSTRAP_SEED + 1,
        },
        "runs": {
            "primary": {
                "path": str(PRIMARY_RUN),
                "manifest_sha256_at_preflight": validated[
                    "primary_manifest_sha256"
                ],
                "status_counts": primary_status,
                "worker_seed_count": validated["primary_seed_count"],
            },
            "replicate": {
                "path": str(REPLICATE_RUN),
                "manifest_sha256_at_preflight": validated[
                    "replicate_manifest_sha256"
                ],
                "status_counts": replicate_status,
                "worker_seed_count": validated["replicate_seed_count"],
            },
            "worker_seed_sets_disjoint": True,
        },
        "commands": {
            "contract_run": [sys.executable, str(SCRIPT), "run"],
            "underlying_primary": primary_command(),
            "sensitivity_backend": (
                "same frozen C++ analyzer invoked separately on both exactcs run "
                "manifests with fixed a=0.11 and no fitted-a draw file"
            ),
        },
        "frozen_inputs": {
            label: {"path": str(static_paths()[label]), "sha256": digest}
            for label, digest in validated["static_hashes"].items()
        },
        "wrapper": {"path": str(SCRIPT), "sha256": sha256(SCRIPT)},
        "production_gate": {
            "requires_both_manifests_9_of_9_complete": True,
            "both_complete_now": both_complete,
            "requires_all_four_production_targets_absent": True,
            "production_targets_absent_now": all(
                not path.exists() for path in production_targets()
            ),
            "requires_primary_and_replicate_quality_gates": True,
            "requires_independent_seed_closure": True,
            "requires_runtime_inputs_byte_identical_before_and_after": True,
        },
    }


def run_production(validated: dict[str, Any]) -> None:
    require_absent_production_targets()
    initial_contract_payload = preflight_payload(validated)
    if manifest_status(validated["primary_manifest"]) != {"complete": 9} or manifest_status(
        validated["replicate_manifest"]
    ) != {"complete": 9}:
        raise ContractError("both exactcs manifests must be 9/9 complete before analysis")
    module = validated["module"]
    design = validated["design"]
    primary_specs = module.verified_complete_specs(design, DESIGN, PRIMARY_RUN)
    replicate_specs = module.verified_complete_specs(design, DESIGN, REPLICATE_RUN)
    module.assert_independent_seed_ranges(
        [("primary", primary_specs), ("replicate", replicate_specs)]
    )
    initial_runtime_inputs = runtime_input_snapshot(primary_specs, replicate_specs)

    subprocess.run(primary_command(), cwd=PROJECT_ROOT, check=True)
    primary_summary_path = PRIMARY_RUN / "mono_e_resolution_summary.json"
    primary_summary = load_json(primary_summary_path)
    joint = primary_summary.get("bootstrap", {}).get(
        "mc_and_fitted_a_conditional_on_selected_r_eff", {}
    )
    if not (
        float(primary_summary.get("fitted_a", math.nan)) == NOMINAL_A
        and joint.get("enabled") is True
        and joint.get("a_draw_count") == BOOTSTRAP_REPLICATES
        and primary_summary.get("provenance", {}).get("fitted_a_draws", {}).get(
            "sha256"
        )
        == EXPECTED_HASHES["raw_draws"]
    ):
        raise ContractError("primary a=0/raw-draw output contract failed")

    binary = module.compile_analyzer()
    with tempfile.TemporaryDirectory(prefix="md_energy_a011_sensitivity_") as raw:
        temporary = Path(raw)
        sensitivity_primary, sensitivity_primary_specs = module.invoke_analyzer(
            binary=binary,
            design=design,
            design_path=DESIGN,
            output_dir=PRIMARY_RUN,
            fitted_a=SENSITIVITY_A,
            bootstrap_replicates=BOOTSTRAP_REPLICATES,
            bootstrap_seed=BOOTSTRAP_SEED,
            fitted_a_draws_path=None,
            temporary=temporary,
            label="a011_primary",
        )
        sensitivity_replicate, sensitivity_replicate_specs = module.invoke_analyzer(
            binary=binary,
            design=design,
            design_path=DESIGN,
            output_dir=REPLICATE_RUN,
            fitted_a=SENSITIVITY_A,
            bootstrap_replicates=BOOTSTRAP_REPLICATES,
            bootstrap_seed=BOOTSTRAP_SEED + 1,
            fitted_a_draws_path=None,
            temporary=temporary,
            label="a011_replicate",
        )
    module.assert_independent_seed_ranges(
        [
            ("primary", sensitivity_primary_specs),
            ("replicate", sensitivity_replicate_specs),
        ]
    )
    sensitivity_closure = module.seed_replicate_closure(
        sensitivity_primary, [(REPLICATE_RUN, sensitivity_replicate)]
    )
    sensitivity_gate = bool(
        sensitivity_primary.get("quality_gates_before_seed_closure", {}).get("pass")
        is True
        and sensitivity_replicate.get("quality_gates_before_seed_closure", {}).get(
            "pass"
        )
        is True
        and sensitivity_closure.get("evaluated") is True
        and sensitivity_closure.get("pass") is True
    )
    sensitivity_payload = {
        "schema_version": 1,
        "study": "fixed_a_0p11_energy_resolution_sensitivity_not_primary",
        "fitted_a": SENSITIVITY_A,
        "status": "diagnostic_not_primary",
        "conditional_optical_point": {
            "gdls_attenuation_scale": 2.0,
            "R_eff": 0.56,
            "pmt_efficiency_corr_id0_id1": EXPECTED_PMT,
        },
        "primary_run_x_dependent_energy_resolutions": sensitivity_primary[
            "x_dependent_energy_resolutions"
        ],
        "replicate_run_x_dependent_energy_resolutions": sensitivity_replicate[
            "x_dependent_energy_resolutions"
        ],
        "primary_quality_gates": sensitivity_primary[
            "quality_gates_before_seed_closure"
        ],
        "replicate_quality_gates": sensitivity_replicate[
            "quality_gates_before_seed_closure"
        ],
        "seed_replicate_closure": sensitivity_closure,
        "diagnostic_quality_gate_pass": sensitivity_gate,
        "interpretation": (
            "Two-independent-run sensitivity to the superseded fixed a=0.11 point. "
            "The official nominal is a=0 and uncertainty propagation uses the raw "
            "fixed-R draws in the primary summary."
        ),
        "provenance": {
            "design_sha256": EXPECTED_HASHES["design"],
            "driver_sha256": EXPECTED_HASHES["driver"],
            "analyzer_sha256": EXPECTED_HASHES["analyzer"],
            "primary_run_manifest_sha256": sha256(PRIMARY_RUN / "run_manifest.json"),
            "replicate_run_manifest_sha256": sha256(
                REPLICATE_RUN / "run_manifest.json"
            ),
            "primary_nominal_summary_sha256": sha256(primary_summary_path),
            "wrapper_sha256": validated["wrapper_sha256"],
            "runtime_input_hashes_before_analysis": initial_runtime_inputs,
        },
    }
    final_primary_specs = module.verified_complete_specs(design, DESIGN, PRIMARY_RUN)
    final_replicate_specs = module.verified_complete_specs(
        design, DESIGN, REPLICATE_RUN
    )
    final_runtime_inputs = runtime_input_snapshot(
        final_primary_specs, final_replicate_specs
    )
    if final_runtime_inputs != initial_runtime_inputs:
        raise ContractError("run manifest/ROOT/RAT/validation input changed during analysis")
    if static_hashes() != validated["static_hashes"]:
        raise ContractError("frozen source/input changed during production analysis")
    if sha256(SCRIPT) != validated["wrapper_sha256"]:
        raise ContractError("energy contract wrapper changed during production analysis")
    sensitivity_path = SENSITIVITY_OUTPUT / "ENERGY_RESOLUTION_A011_SENSITIVITY.json"
    write_json(sensitivity_path, sensitivity_payload)
    contract_payload = initial_contract_payload
    contract_payload.update(
        {
            "status": (
                "production_analysis_complete_quality_gate_pass"
                if primary_summary.get("final_quality_gate", {}).get("pass") is True
                else "production_analysis_complete_primary_quality_gate_failed"
            ),
            "primary_output": {
                "path": str(primary_summary_path),
                "sha256": sha256(primary_summary_path),
                "final_quality_gate_pass": primary_summary.get(
                    "final_quality_gate", {}
                ).get("pass"),
            },
            "sensitivity_output": {
                "path": str(sensitivity_path),
                "sha256": sha256(sensitivity_path),
                "diagnostic_quality_gate_pass": sensitivity_gate,
            },
        }
    )
    write_json(SENSITIVITY_OUTPUT / "ENERGY_RESOLUTION_CONTRACT.json", contract_payload)
    if primary_summary.get("final_quality_gate", {}).get("pass") is not True:
        raise ContractError("primary mono-e final quality gate failed")


def expect_contract_error(callback: Any, phrase: str) -> None:
    try:
        callback()
    except ContractError as error:
        if phrase not in str(error):
            raise AssertionError((phrase, str(error))) from error
    else:
        raise AssertionError(f"expected ContractError containing {phrase!r}")


def run_self_test() -> None:
    static_hashes()
    module = load_driver()
    design = load_json(DESIGN)
    module.verify_design(design, DESIGN)
    assert len(module.read_fitted_a_draws(RAW_DRAWS)) == 500

    def synthetic_manifest(run_directory: Path, base_seed: int) -> dict[str, Any]:
        rows = []
        for point in design["points"]:
            index = int(point["index"])
            seed = base_seed + index * 100000
            rows.append(
                {
                    "events": 100000,
                    "jobs": 24,
                    "point": point["id"],
                    "point_index": index,
                    "seed": seed,
                    "seed_last_worker": seed + 23,
                    "status": "dry_run",
                    "output": str(
                        (run_directory / point["id"] / "mono_e.root").resolve()
                    ),
                    "macro": point["macro"],
                    "initializer": point["initializer"],
                    "parameters_file": point["parameters_file"],
                    "kinetic_energy_kev": point["kinetic_energy_kev"],
                    "vertex_global_mm": point["vertex_global_mm"],
                }
            )
        return {
            "schema_version": 3,
            "design": str(DESIGN),
            "design_sha256": EXPECTED_HASHES["design"],
            "r_eff_flat_wet_dry": 0.56,
            "gdls_attenuation_scale": 2.0,
            "base_seed": base_seed,
            "events_per_point": 100000,
            "jobs_per_run": 24,
            "runs": rows,
        }

    with tempfile.TemporaryDirectory(prefix="md_energy_contract_selftest_") as raw:
        temporary = Path(raw)
        run_directory = temporary / "run"
        manifest_path = run_directory / "run_manifest.json"
        manifest = synthetic_manifest(run_directory, 46082001)
        write_json(manifest_path, manifest)
        validated, seeds = validate_run_manifest(
            manifest_path, design, "synthetic", run_directory, 46082001
        )
        assert validated == manifest and len(seeds) == 216

        wrong_seed = copy.deepcopy(manifest)
        wrong_seed["runs"][4]["seed"] += 1
        write_json(manifest_path, wrong_seed)
        expect_contract_error(
            lambda: validate_run_manifest(
                manifest_path, design, "synthetic", run_directory, 46082001
            ),
            "seed/path/design transfer mismatch",
        )
        wrong_output = copy.deepcopy(manifest)
        wrong_output["runs"][4]["output"] = str(temporary / "wrong.root")
        write_json(manifest_path, wrong_output)
        expect_contract_error(
            lambda: validate_run_manifest(
                manifest_path, design, "synthetic", run_directory, 46082001
            ),
            "seed/path/design transfer mismatch",
        )
        wrong_base = copy.deepcopy(manifest)
        wrong_base["base_seed"] += 1
        write_json(manifest_path, wrong_base)
        expect_contract_error(
            lambda: validate_run_manifest(
                manifest_path, design, "synthetic", run_directory, 46082001
            ),
            "differs from the frozen optical point",
        )

        fresh_target = temporary / "fresh.json"
        require_absent_paths([fresh_target])
        write_json(fresh_target, {"occupied": True})
        expect_contract_error(
            lambda: require_absent_paths([fresh_target]), "already exists"
        )

        primary_manifest = temporary / "primary_manifest.json"
        replicate_manifest = temporary / "replicate_manifest.json"
        write_json(primary_manifest, {"synthetic": 1})
        write_json(replicate_manifest, {"synthetic": 2})
        specs: list[list[dict[str, Any]]] = []
        for label in ("primary", "replicate"):
            root = temporary / label / "mono_e.root"
            root.parent.mkdir(parents=True)
            root.write_bytes(label.encode("ascii"))
            write_json(root.with_suffix(".manifest.json"), {"label": label})
            write_json(root.with_suffix(".validation.json"), {"ok": True})
            specs.append([{"output": str(root)}])
        snapshot = hash_runtime_inputs(
            [primary_manifest, replicate_manifest], specs
        )
        assert snapshot == hash_runtime_inputs(
            [primary_manifest, replicate_manifest], specs
        )
        Path(specs[0][0]["output"]).write_bytes(b"changed")
        assert snapshot != hash_runtime_inputs(
            [primary_manifest, replicate_manifest], specs
        )

    print(
        "SELF-TEST PASS: exact seed/path manifest gates, no-overwrite, runtime "
        "input-race hashes, frozen a=0/raw500 inputs"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("self-test", "preflight", "run"))
    args = parser.parse_args()
    if args.command == "self-test":
        run_self_test()
        return 0
    validated = validate_contract()
    if args.command == "preflight":
        write_json(PREFLIGHT_OUTPUT, preflight_payload(validated))
        print(PREFLIGHT_OUTPUT)
    else:
        run_production(validated)
        print(SENSITIVITY_OUTPUT / "ENERGY_RESOLUTION_CONTRACT.json")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ContractError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
