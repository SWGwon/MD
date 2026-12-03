#!/usr/bin/env python3
"""Versioned truth-contained mono-electron energy-resolution contract.

The frozen all-event analysis is intentionally left unchanged and must exist as
a failed, hash-linked diagnostic before this separate conditional estimand can
run.  The selection uses simulation truth and therefore cannot be applied to
real detector data.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Sequence


SCRIPT = Path(__file__).resolve()
STUDY_DIR = SCRIPT.parent
PROJECT_ROOT = STUDY_DIR.parents[2]
DRIVER = STUDY_DIR / "mono_e_study.py"
FROZEN_ALL_EVENT_ANALYZER = STUDY_DIR / "analyze_mono_e_response.cpp"
FROZEN_ALL_EVENT_WRAPPER = STUDY_DIR / "run_energy_resolution_contract.py"
CONTAINED_ANALYZER = STUDY_DIR / "analyze_truth_contained_energy.cpp"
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
ALL_EVENT_SENSITIVITY_DIR = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_a011_sensitivity"
)
ALL_EVENT_SUMMARY = PRIMARY_RUN / "mono_e_resolution_summary.json"
ALL_EVENT_ANALYSIS_MANIFEST = PRIMARY_RUN / "analysis_manifest.json"
ALL_EVENT_CONTRACT = ALL_EVENT_SENSITIVITY_DIR / "ENERGY_RESOLUTION_CONTRACT.json"
OUTPUT_DIR = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_truth_contained_abs1kev_energy"
)
PRIMARY_OUTPUT_NAME = "CONTAINED_ENERGY_RESOLUTION_SUMMARY.json"
SENSITIVITY_OUTPUT_NAME = "CONTAINED_ENERGY_A011_SENSITIVITY.json"
CONTRACT_OUTPUT_NAME = "CONTAINED_ENERGY_ANALYSIS_CONTRACT.json"
PREFLIGHT_OUTPUT = DESIGN.parent / "CONTAINED_ENERGY_ANALYSIS_PREFLIGHT.json"

EXPECTED_HASHES = {
    "driver": "cda4fcd9ac6bf2385ef4d464c8e59e0c3d2581c3f7ab8dd3c4529c66337fb3b7",
    "frozen_all_event_analyzer": (
        "4574df41a85b4114ccc67fc69a4b4c3fb49a75beafc124c5bf3f8a372f342474"
    ),
    "frozen_all_event_wrapper": (
        "3c49885ce43161d234eef0dfdd3f5a57d52583bd09396eba03627e3a8a41b75a"
    ),
    "contained_analyzer": "3031a3b4088e1907e75bb6737addfb3594e38a8c10fa450af9544afee40e01c8",
    "design": "fd5444d3415351826d3d5207f4c92d8fa5401757771187c30acd9217287955a4",
    "raw_draws": "aaee5cd1d04b4420873906c623fbf84c7c0b25ecb1fb7adac55df6a9acac8a57",
    "boundary_interpretation": (
        "e8e1e9828287c370c67af490dbd95377de3b6a3d05ac5b6d6a83416cfc4de980"
    ),
}
EXPECTED_PMT = [1.1545479515879176, 0.8661398590025138]
SELECTION_PREDICATE = (
    "abs(scintEdep - kinetic_energy_kev/1000.0) <= 0.001 MeV"
)
NOMINAL_A = 0.0
SENSITIVITY_A = 0.11
BOOTSTRAP_REPLICATES = 500
PRIMARY_BOOTSTRAP_SEED = 26082012
REPLICATE_BOOTSTRAP_SEED = 26082013
SENSITIVITY_PRIMARY_BOOTSTRAP_SEED = 26082112
SENSITIVITY_REPLICATE_BOOTSTRAP_SEED = 26082113
POSITIONS = (-400.0, 0.0, 400.0)
RESOLUTION_METRICS = (
    "sigma_E_over_E_rms_at_477p334kev",
    "sigma_E_over_E_central68_at_477p334kev",
)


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


def load_module(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ContractError(f"cannot load module {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def static_paths() -> dict[str, Path]:
    return {
        "driver": DRIVER,
        "frozen_all_event_analyzer": FROZEN_ALL_EVENT_ANALYZER,
        "frozen_all_event_wrapper": FROZEN_ALL_EVENT_WRAPPER,
        "contained_analyzer": CONTAINED_ANALYZER,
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


def status_counts(manifest: dict[str, Any]) -> dict[str, int]:
    result: dict[str, int] = {}
    for row in manifest["runs"]:
        status = str(row.get("status"))
        result[status] = result.get(status, 0) + 1
    return result


def validate_all_event_failure(
    summary_path: Path = ALL_EVENT_SUMMARY,
    analysis_manifest_path: Path = ALL_EVENT_ANALYSIS_MANIFEST,
    contract_path: Path = ALL_EVENT_CONTRACT,
) -> dict[str, Any]:
    for path in (summary_path, analysis_manifest_path, contract_path):
        if not path.is_file():
            raise ContractError(f"frozen all-event failed artifact missing: {path}")
    summary = load_json(summary_path)
    analysis_manifest = load_json(analysis_manifest_path)
    contract = load_json(contract_path)
    rows = summary.get("rows", [])
    if not (
        len(rows) == 9
        and float(summary.get("fitted_a", math.nan)) == NOMINAL_A
        and summary.get("final_quality_gate", {}).get("pass") is False
        and summary.get("quality_gates_before_seed_closure", {}).get("pass") is False
        and any(
            row.get("full_deposit_point_gate_pass") is False
            or row.get("full_deposit_wilson95_lower_gate_pass") is False
            for row in rows
        )
        and summary.get("provenance", {}).get("analyzer_sha256")
        == EXPECTED_HASHES["frozen_all_event_analyzer"]
        and summary.get("provenance", {}).get("design_sha256")
        == EXPECTED_HASHES["design"]
        and summary.get("provenance", {}).get("fitted_a_draws", {}).get("sha256")
        == EXPECTED_HASHES["raw_draws"]
    ):
        raise ContractError("frozen all-event summary is not the predeclared failed result")
    if not (
        contract.get("status")
        == "production_analysis_complete_primary_quality_gate_failed"
        and contract.get("primary_output", {}).get("sha256") == sha256(summary_path)
        and contract.get("primary_output", {}).get("final_quality_gate_pass") is False
        and contract.get("wrapper", {}).get("sha256")
        == EXPECTED_HASHES["frozen_all_event_wrapper"]
    ):
        raise ContractError("frozen all-event contract does not preserve failed status")
    return {
        "status": "preserved_predeclared_all_event_quality_gate_failure",
        "selection_failure": (
            "all-event samples contain a physical non-deposition/escape tail, so the "
            "frozen >=0.999 within-1-keV gate failed and was not weakened"
        ),
        "summary": {"path": str(summary_path), "sha256": sha256(summary_path)},
        "analysis_manifest": {
            "path": str(analysis_manifest_path),
            "sha256": sha256(analysis_manifest_path),
            "schema_version": analysis_manifest.get("schema_version"),
        },
        "contract": {"path": str(contract_path), "sha256": sha256(contract_path)},
    }


def require_output_absent() -> None:
    if OUTPUT_DIR.exists():
        raise ContractError(
            f"contained production output already exists; never overwrite: {OUTPUT_DIR}"
        )


def runtime_input_snapshot(
    primary_specs: Sequence[dict[str, Any]],
    replicate_specs: Sequence[dict[str, Any]],
) -> dict[str, str]:
    paths: set[Path] = {
        PRIMARY_RUN / "run_manifest.json",
        REPLICATE_RUN / "run_manifest.json",
        ALL_EVENT_SUMMARY,
        ALL_EVENT_ANALYSIS_MANIFEST,
        ALL_EVENT_CONTRACT,
    }
    for specs in (primary_specs, replicate_specs):
        for spec in specs:
            root = Path(spec["output"]).resolve()
            paths.update(
                {
                    root,
                    root.with_suffix(".manifest.json"),
                    root.with_suffix(".validation.json"),
                    Path(spec["macro"]).resolve(),
                    Path(spec["initializer"]).resolve(),
                    Path(spec["parameters_file"]).resolve(),
                    Path(spec["gdls_override"]).resolve(),
                }
            )
    return {str(path): sha256(path) for path in sorted(paths)}


def compile_analyzer(binary: Path) -> list[str]:
    cflags = subprocess.check_output(["root-config", "--cflags"], text=True).split()
    libs = subprocess.check_output(["root-config", "--libs"], text=True).split()
    command = [
        "g++",
        "-O2",
        "-Wall",
        "-Wextra",
        "-pedantic",
        *cflags,
        str(CONTAINED_ANALYZER),
        "-o",
        str(binary),
        *libs,
    ]
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    return command


def write_specs(path: Path, specs: Sequence[dict[str, Any]]) -> None:
    rows = [
        f"{float(spec['kinetic_energy_kev']):.15g}\t"
        f"{float(spec['vertex_global_mm'][0]):.15g}\t"
        f"{Path(spec['output']).resolve()}"
        for spec in specs
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def validate_raw_summary(
    payload: dict[str, Any], fitted_a: float, draws_enabled: bool,
    expected_entries: int | None,
) -> None:
    rows = payload.get("rows", [])
    resolutions = payload.get("x_dependent_truth_contained_energy_resolution", [])
    bootstrap = payload.get("bootstrap", {})
    if not (
        payload.get("study")
        == "truth_contained_fixed_position_mono_e_energy_resolution"
        and float(payload.get("fitted_a", math.nan)) == fitted_a
        and payload.get("selection", {}).get("predicate") == SELECTION_PREDICATE
        and payload.get("selection", {}).get("immutable_and_not_threshold_scanned")
        is True
        and payload.get("selection", {}).get(
            "uses_simulation_truth_unavailable_in_real_data"
        )
        is True
        and len(rows) == 9
        and len(resolutions) == 3
        and bootstrap.get("requested_replicates") == BOOTSTRAP_REPLICATES
        and bootstrap.get("raw_fitted_a_draws_enabled") is draws_enabled
        and bootstrap.get("raw_fitted_a_draw_count")
        == (BOOTSTRAP_REPLICATES if draws_enabled else 0)
        and bootstrap.get("raw_draw_consumption")
        == "each frozen draw exactly once in file order, shared across all nine samples in its replicate"
        and payload.get("quality_gates_before_seed_closure", {}).get(
            "containment_efficiency_threshold_applied"
        )
        is False
    ):
        raise ContractError("contained analyzer output contract mismatch")
    keys = {(float(row["x_mm"]), float(row["kinetic_energy_kev"])) for row in rows}
    expected_keys = {
        (x, energy)
        for x in POSITIONS
        for energy in (452.334, 477.334, 502.334)
    }
    if keys != expected_keys:
        raise ContractError("contained analyzer row coordinate set mismatch")
    for row in rows:
        counts = row.get("event_counts", {})
        total = int(counts.get("total", -1))
        contained = int(counts.get("truth_contained", -1))
        excluded = int(counts.get("excluded", -1))
        if not (
            total > 0
            and contained > 0
            and contained + excluded == total
            and (expected_entries is None or total == expected_entries)
            and math.isclose(
                float(row.get("containment_fraction", math.nan)),
                contained / total,
                rel_tol=0.0,
                abs_tol=1e-14,
            )
            and "excluded_deficit_kev" in row
            and "excluded_edep_above_ekin_by_more_than_1kev_entries" in row
            and "all_event_integer_pe_physical_loss_tail_diagnostic" in row
            and "truth_contained_integer_pe" in row
        ):
            raise ContractError("contained analyzer event accounting/output mismatch")
    for record in resolutions:
        if float(record.get("x_mm", math.nan)) not in POSITIONS:
            raise ContractError("unexpected x in contained resolution table")
        for metric in RESOLUTION_METRICS:
            value = float(record["total_with_fitted_a"][metric])
            if not math.isfinite(value) or value <= 0.0:
                raise ContractError("invalid contained resolution estimate")


def invoke_analyzer(
    binary: Path,
    specs: Sequence[dict[str, Any]],
    fitted_a: float,
    bootstrap_seed: int,
    draws_enabled: bool,
    temporary: Path,
    label: str,
) -> dict[str, Any]:
    specs_path = temporary / f"{label}.tsv"
    output_path = temporary / f"{label}.json"
    write_specs(specs_path, specs)
    command = [
        str(binary),
        "--output",
        str(output_path),
        "--specs",
        str(specs_path),
        "--fitted-a",
        f"{fitted_a:.17g}",
        "--bootstrap-replicates",
        str(BOOTSTRAP_REPLICATES),
        "--bootstrap-seed",
        str(bootstrap_seed),
    ]
    if draws_enabled:
        command.extend(["--fitted-a-draws", str(RAW_DRAWS)])
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    payload = load_json(output_path)
    validate_raw_summary(payload, fitted_a, draws_enabled, 100000)
    return payload


def resolution_map(payload: dict[str, Any]) -> dict[float, dict[str, Any]]:
    return {
        float(row["x_mm"]): row
        for row in payload["x_dependent_truth_contained_energy_resolution"]
    }


def seed_resolution_closure(
    primary: dict[str, Any], replicate: dict[str, Any]
) -> dict[str, Any]:
    primary_rows = resolution_map(primary)
    replicate_rows = resolution_map(replicate)
    comparisons: list[dict[str, Any]] = []
    for x_mm in POSITIONS:
        for metric in RESOLUTION_METRICS:
            first = float(primary_rows[x_mm]["total_with_fitted_a"][metric])
            second = float(replicate_rows[x_mm]["total_with_fitted_a"][metric])
            first_se = float(
                primary_rows[x_mm]["mc_stat_bootstrap_conditional_on_fitted_a"]
                ["total_with_fitted_a"][metric]["bootstrap_standard_error"]
            )
            second_se = float(
                replicate_rows[x_mm]["mc_stat_bootstrap_conditional_on_fitted_a"]
                ["total_with_fitted_a"][metric]["bootstrap_standard_error"]
            )
            if not all(
                math.isfinite(value) and value >= 0.0
                for value in (first, second, first_se, second_se)
            ) or first <= 0.0:
                raise ContractError("invalid value in contained seed closure")
            combined_se = math.hypot(first_se, second_se)
            relative_difference = abs(second - first) / first
            allowed = max(0.01, 2.0 * combined_se / first)
            comparisons.append(
                {
                    "x_mm": x_mm,
                    "metric": metric,
                    "seed1_primary": first,
                    "seed2_validation": second,
                    "seed1_event_bootstrap_standard_error": first_se,
                    "seed2_event_bootstrap_standard_error": second_se,
                    "combined_event_bootstrap_standard_error": combined_se,
                    "absolute_relative_difference": relative_difference,
                    "allowed_relative_difference": allowed,
                    "pass": relative_difference <= allowed,
                }
            )
    return {
        "evaluated": True,
        "criterion": (
            "for RMS and central68 at every x, |seed2-seed1|/seed1 <= "
            "max(1%, 2*combined conditional-event-bootstrap SE/seed1)"
        ),
        "seed1_slope_is_not_transferred_to_seed2": True,
        "comparisons": comparisons,
        "pass": all(row["pass"] for row in comparisons),
    }


def containment_compatibility(
    primary: dict[str, Any], replicate: dict[str, Any]
) -> dict[str, Any]:
    def index(payload: dict[str, Any]) -> dict[tuple[float, float], dict[str, Any]]:
        return {
            (float(row["x_mm"]), float(row["kinetic_energy_kev"])): row
            for row in payload["rows"]
        }

    first_rows = index(primary)
    second_rows = index(replicate)
    comparisons: list[dict[str, Any]] = []
    for key in sorted(first_rows):
        first_counts = first_rows[key]["event_counts"]
        second_counts = second_rows[key]["event_counts"]
        n1 = int(first_counts["total"])
        n2 = int(second_counts["total"])
        p1 = int(first_counts["truth_contained"]) / n1
        p2 = int(second_counts["truth_contained"]) / n2
        allowed = 3.0 * math.sqrt(
            p1 * (1.0 - p1) / n1 + p2 * (1.0 - p2) / n2
        )
        comparisons.append(
            {
                "x_mm": key[0],
                "kinetic_energy_kev": key[1],
                "seed1_fraction": p1,
                "seed2_fraction": p2,
                "absolute_difference": abs(p2 - p1),
                "allowed_three_sigma_difference": allowed,
                "pass": abs(p2 - p1) <= allowed,
            }
        )
    return {
        "evaluated": True,
        "criterion": (
            "per (x,E), |p2-p1| <= 3*sqrt[p1(1-p1)/N1+p2(1-p2)/N2]"
        ),
        "efficiency_pass_threshold_applied": False,
        "comparisons": comparisons,
        "pass": all(row["pass"] for row in comparisons),
    }


def validate_contract(require_complete: bool, require_all_event_failure: bool) -> dict[str, Any]:
    wrapper_before = sha256(SCRIPT)
    before = static_hashes()
    driver = load_module(DRIVER, "truth_contained_frozen_driver")
    frozen_contract = load_module(
        FROZEN_ALL_EVENT_WRAPPER, "truth_contained_frozen_all_event_contract"
    )
    design = load_json(DESIGN)
    driver.verify_design(design, DESIGN)
    if not (
        design.get("schema_version") == 3
        and float(design.get("r_eff_flat_wet_dry", math.nan)) == 0.56
        and float(design.get("gdls_attenuation_scale", math.nan)) == 2.0
        and design.get("pmt_efficiency_corr_id0_id1") == EXPECTED_PMT
        and design.get("gdls_force_full_record_override") is False
        and design.get("gdls_full_record_override_loaded") is True
        and len(design.get("points", [])) == 9
    ):
        raise ContractError("design differs from the exact-Cs conditional optical point")
    draws = driver.read_fitted_a_draws(RAW_DRAWS)
    if len(draws) != BOOTSTRAP_REPLICATES:
        raise ContractError("raw fitted-a file must contain exactly 500 draws")
    boundary = load_json(BOUNDARY_INTERPRETATION)
    if not (
        boundary.get("status") == "conditional_fixed_R_boundary_propagation_ready"
        and float(boundary.get("fixed_R_eff", math.nan)) == 0.56
        and float(boundary.get("nominal_a_for_physics_propagation", math.nan)) == 0.0
        and boundary.get("raw_draws", {}).get("replicates") == 500
        and boundary.get("raw_draws", {}).get("values_modified_or_rounded") is False
    ):
        raise ContractError("fixed-R boundary/raw-draw contract failed")
    primary_manifest, primary_seeds = frozen_contract.validate_run_manifest(
        PRIMARY_RUN / "run_manifest.json", design, "primary", PRIMARY_RUN, 46082001
    )
    replicate_manifest, replicate_seeds = frozen_contract.validate_run_manifest(
        REPLICATE_RUN / "run_manifest.json",
        design,
        "replicate",
        REPLICATE_RUN,
        56082001,
    )
    if not primary_seeds.isdisjoint(replicate_seeds):
        raise ContractError("seed1 and seed2 RAT worker seeds overlap")
    complete = status_counts(primary_manifest) == {"complete": 9} and status_counts(
        replicate_manifest
    ) == {"complete": 9}
    if require_complete and not complete:
        raise ContractError("both exactcs manifests must be 9/9 complete")
    all_event_failure: dict[str, Any] | None = None
    if all(path.is_file() for path in (ALL_EVENT_SUMMARY, ALL_EVENT_ANALYSIS_MANIFEST, ALL_EVENT_CONTRACT)):
        all_event_failure = validate_all_event_failure()
    elif require_all_event_failure:
        raise ContractError("frozen all-event failed primary must be run and preserved first")
    if before != static_hashes() or wrapper_before != sha256(SCRIPT):
        raise ContractError("source/input changed during contained-energy preflight")
    return {
        "driver": driver,
        "design": design,
        "static_hashes": before,
        "wrapper_sha256": wrapper_before,
        "primary_manifest": primary_manifest,
        "replicate_manifest": replicate_manifest,
        "primary_seed_count": len(primary_seeds),
        "replicate_seed_count": len(replicate_seeds),
        "both_complete": complete,
        "all_event_failure": all_event_failure,
    }


def preflight_payload(validated: dict[str, Any]) -> dict[str, Any]:
    ready = validated["both_complete"] and validated["all_event_failure"] is not None
    return {
        "schema_version": 1,
        "status": "ready" if ready else "waiting_for_exactcs_and_all_event_failure",
        "selection": {
            "predicate": SELECTION_PREDICATE,
            "threshold_scanned_or_tuned": False,
            "available_in_real_detector_data": False,
        },
        "estimand": (
            "truth-contained mono-electron MC response at each fixed x, conditional "
            "on Lscale=2, R_eff=.56, GM1; not all-event/Data/global resolution"
        ),
        "runs": {
            "seed1_primary": {
                "path": str(PRIMARY_RUN),
                "base_seed": 46082001,
                "status_counts": status_counts(validated["primary_manifest"]),
                "worker_seed_count": validated["primary_seed_count"],
            },
            "seed2_validation": {
                "path": str(REPLICATE_RUN),
                "base_seed": 56082001,
                "status_counts": status_counts(validated["replicate_manifest"]),
                "worker_seed_count": validated["replicate_seed_count"],
            },
            "worker_seed_sets_disjoint": True,
        },
        "uncertainty": {
            "nominal_a": NOMINAL_A,
            "raw_fitted_a_draws": str(RAW_DRAWS),
            "raw_draws_sha256": EXPECTED_HASHES["raw_draws"],
            "raw_draw_count": BOOTSTRAP_REPLICATES,
            "event_bootstrap_replicates_per_seed": BOOTSTRAP_REPLICATES,
            "intervals_are_noncoverage_propagation": True,
        },
        "fixed_a_0p11_sensitivity_is_separate": True,
        "all_event_failure_reference": validated["all_event_failure"],
        "output": {
            "directory": str(OUTPUT_DIR),
            "must_not_exist_before_run": True,
            "exists_now": OUTPUT_DIR.exists(),
            "primary_file": PRIMARY_OUTPUT_NAME,
            "sensitivity_file": SENSITIVITY_OUTPUT_NAME,
        },
        "frozen_inputs": {
            label: {"path": str(static_paths()[label]), "sha256": digest}
            for label, digest in validated["static_hashes"].items()
        },
        "wrapper": {"path": str(SCRIPT), "sha256": validated["wrapper_sha256"]},
        "ready_for_production": ready and not OUTPUT_DIR.exists(),
    }


def build_primary_payload(
    seed1: dict[str, Any],
    seed2: dict[str, Any],
    closure: dict[str, Any],
    compatibility: dict[str, Any],
    validated: dict[str, Any],
    binary_sha: str,
    compile_command: list[str],
    runtime_hashes: dict[str, str],
) -> dict[str, Any]:
    final_pass = bool(
        seed1.get("quality_gates_before_seed_closure", {}).get("pass") is True
        and seed2.get("quality_gates_before_seed_closure", {}).get("pass") is True
        and closure["pass"]
        and compatibility["pass"]
    )
    return {
        "schema_version": 1,
        "study": "truth_contained_abs1kev_conditional_energy_resolution",
        "status": "quality_gate_pass" if final_pass else "quality_gate_failed",
        "quoted_result": (
            "seed1 primary fixed-x truth-contained result; seed2 is independent "
            "validation with its own independently evaluated slope"
        ),
        "selection": {
            "predicate": SELECTION_PREDICATE,
            "immutable_and_not_threshold_scanned": True,
            "cannot_be_applied_to_real_detector_data": True,
        },
        "conditional_optical_point": {
            "gdls_attenuation_scale": 2.0,
            "R_eff": 0.56,
            "pmt_efficiency_corr_id0_id1": EXPECTED_PMT,
        },
        "seed1_primary": seed1,
        "seed2_independent_validation": seed2,
        "resolution_seed_closure": closure,
        "containment_fraction_seed_compatibility": compatibility,
        "final_quality_gate": {
            "requires_both_preseed_gates": True,
            "requires_rms_and_central68_seed_closure_at_all_three_x": True,
            "requires_all_nine_containment_fraction_compatibility_checks": True,
            "pass": final_pass,
        },
        "uncertainty_scope": {
            "event_mc": "500 contained-histogram multinomial bootstraps per seed",
            "fitted_a": (
                "each unmodified raw fixed-R draw used exactly once per seed; shared "
                "across all nine samples in that bootstrap replicate"
            ),
            "intervals": "empirical propagation envelopes, not coverage intervals",
            "R_eff_and_attenuation_selection": "excluded; result is conditional",
        },
        "all_event_failure_reference": validated["all_event_failure"],
        "limitations": {
            "real_data_selection_possible": False,
            "plus_minus_200mm_mc_data_interpolation_requirement": (
                "remains a separate unfulfilled requirement and is not inferred from "
                "the three simulated x points"
            ),
            "escape_mechanism_identification": (
                "excluded-event deficit/NPE diagnostics establish a physical loss "
                "mixture, but step truth would be required to distinguish bremsstrahlung, "
                "X-ray, or other escape mechanisms"
            ),
        },
        "provenance": {
            "wrapper": {"path": str(SCRIPT), "sha256": validated["wrapper_sha256"]},
            "contained_analyzer": {
                "path": str(CONTAINED_ANALYZER),
                "sha256": EXPECTED_HASHES["contained_analyzer"],
            },
            "compiled_binary_sha256": binary_sha,
            "compile_command": compile_command,
            "frozen_input_hashes": validated["static_hashes"],
            "runtime_input_hashes_before_and_after_identical": True,
            "runtime_input_hashes": runtime_hashes,
        },
    }


def run_production(validated: dict[str, Any]) -> None:
    require_output_absent()
    if not validated["both_complete"] or validated["all_event_failure"] is None:
        raise ContractError("contained production prerequisites are incomplete")
    driver = validated["driver"]
    design = validated["design"]
    primary_specs = driver.verified_complete_specs(design, DESIGN, PRIMARY_RUN)
    replicate_specs = driver.verified_complete_specs(design, DESIGN, REPLICATE_RUN)
    driver.assert_independent_seed_ranges(
        [("seed1_primary", primary_specs), ("seed2_validation", replicate_specs)]
    )
    initial_runtime = runtime_input_snapshot(primary_specs, replicate_specs)

    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(
        tempfile.mkdtemp(prefix=".truth_contained_energy_staging_", dir=OUTPUT_DIR.parent)
    )
    published = False
    final_pass = False
    try:
        with tempfile.TemporaryDirectory(prefix="md_truth_contained_energy_") as raw:
            temporary = Path(raw)
            binary = temporary / "analyze_truth_contained_energy"
            compile_command = compile_analyzer(binary)
            if static_hashes() != validated["static_hashes"] or sha256(SCRIPT) != validated[
                "wrapper_sha256"
            ]:
                raise ContractError("source changed while compiling contained analyzer")
            binary_sha = sha256(binary)
            seed1 = invoke_analyzer(
                binary,
                primary_specs,
                NOMINAL_A,
                PRIMARY_BOOTSTRAP_SEED,
                True,
                temporary,
                "seed1_primary_nominal",
            )
            seed2 = invoke_analyzer(
                binary,
                replicate_specs,
                NOMINAL_A,
                REPLICATE_BOOTSTRAP_SEED,
                True,
                temporary,
                "seed2_validation_nominal",
            )
            closure = seed_resolution_closure(seed1, seed2)
            compatibility = containment_compatibility(seed1, seed2)

            sensitivity_seed1 = invoke_analyzer(
                binary,
                primary_specs,
                SENSITIVITY_A,
                SENSITIVITY_PRIMARY_BOOTSTRAP_SEED,
                False,
                temporary,
                "seed1_a011_sensitivity",
            )
            sensitivity_seed2 = invoke_analyzer(
                binary,
                replicate_specs,
                SENSITIVITY_A,
                SENSITIVITY_REPLICATE_BOOTSTRAP_SEED,
                False,
                temporary,
                "seed2_a011_sensitivity",
            )
            sensitivity_closure = seed_resolution_closure(
                sensitivity_seed1, sensitivity_seed2
            )
            sensitivity_compatibility = containment_compatibility(
                sensitivity_seed1, sensitivity_seed2
            )

        final_primary_specs = driver.verified_complete_specs(
            design, DESIGN, PRIMARY_RUN
        )
        final_replicate_specs = driver.verified_complete_specs(
            design, DESIGN, REPLICATE_RUN
        )
        final_runtime = runtime_input_snapshot(
            final_primary_specs, final_replicate_specs
        )
        if final_runtime != initial_runtime:
            raise ContractError("manifest/ROOT/RAT/design input changed during analysis")
        if static_hashes() != validated["static_hashes"] or sha256(SCRIPT) != validated[
            "wrapper_sha256"
        ]:
            raise ContractError("source/input changed during contained analysis")
        validate_all_event_failure()

        primary_payload = build_primary_payload(
            seed1,
            seed2,
            closure,
            compatibility,
            validated,
            binary_sha,
            compile_command,
            initial_runtime,
        )
        final_pass = primary_payload["final_quality_gate"]["pass"]
        sensitivity_pass = bool(
            sensitivity_seed1.get("quality_gates_before_seed_closure", {}).get("pass")
            is True
            and sensitivity_seed2.get("quality_gates_before_seed_closure", {}).get(
                "pass"
            )
            is True
            and sensitivity_closure["pass"]
            and sensitivity_compatibility["pass"]
        )
        sensitivity_payload = {
            "schema_version": 1,
            "study": "truth_contained_fixed_a_0p11_two_seed_sensitivity",
            "status": "diagnostic_not_primary",
            "fitted_a": SENSITIVITY_A,
            "selection_predicate": SELECTION_PREDICATE,
            "seed1": sensitivity_seed1,
            "seed2": sensitivity_seed2,
            "resolution_seed_closure": sensitivity_closure,
            "containment_fraction_seed_compatibility": sensitivity_compatibility,
            "diagnostic_quality_gate_pass": sensitivity_pass,
            "interpretation": (
                "Two-seed sensitivity to the superseded fixed a=.11 point; never the "
                "quoted result and no raw fitted-a propagation is attached"
            ),
            "provenance": primary_payload["provenance"],
        }
        write_json(staging / PRIMARY_OUTPUT_NAME, primary_payload)
        write_json(staging / SENSITIVITY_OUTPUT_NAME, sensitivity_payload)
        contract_payload = {
            "schema_version": 1,
            "status": (
                "production_complete_quality_gate_pass"
                if final_pass
                else "production_complete_quality_gate_failed"
            ),
            "output_directory": str(OUTPUT_DIR),
            "no_overwrite_contract": True,
            "primary": {
                "path": str(OUTPUT_DIR / PRIMARY_OUTPUT_NAME),
                "sha256": sha256(staging / PRIMARY_OUTPUT_NAME),
                "quality_gate_pass": final_pass,
            },
            "sensitivity": {
                "path": str(OUTPUT_DIR / SENSITIVITY_OUTPUT_NAME),
                "sha256": sha256(staging / SENSITIVITY_OUTPUT_NAME),
                "diagnostic_quality_gate_pass": sensitivity_pass,
            },
            "all_event_failure_reference": validated["all_event_failure"],
            "wrapper": {"path": str(SCRIPT), "sha256": validated["wrapper_sha256"]},
        }
        write_json(staging / CONTRACT_OUTPUT_NAME, contract_payload)
        require_output_absent()
        staging.rename(OUTPUT_DIR)
        published = True
    finally:
        if not published and staging.exists():
            shutil.rmtree(staging)
    if not final_pass:
        raise ContractError("truth-contained final quality gate failed; artifact preserved")


def expect_error(callback: Any, phrase: str) -> None:
    try:
        callback()
    except ContractError as error:
        if phrase not in str(error):
            raise AssertionError((phrase, str(error))) from error
    else:
        raise AssertionError(f"expected ContractError containing {phrase!r}")


def run_self_test() -> None:
    static_hashes()
    with tempfile.TemporaryDirectory(prefix="md_truth_contained_contract_test_") as raw:
        temporary = Path(raw)
        binary = temporary / "analyzer"
        compile_analyzer(binary)
        first = temporary / "first.json"
        second = temporary / "second.json"
        subprocess.run([str(binary), "--self-test-output", str(first)], check=True)
        subprocess.run([str(binary), "--self-test-output", str(second)], check=True)
        if first.read_bytes() != second.read_bytes():
            raise AssertionError("contained analyzer self-test replay is not deterministic")
        payload = load_json(first)
        validate_raw_summary(payload, 0.0, True, None)
        if payload["quality_gates_before_seed_closure"]["pass"] is not True:
            raise AssertionError("synthetic contained quality gate failed")
        if any(
            row["event_counts"] != {"total": 1000, "truth_contained": 996, "excluded": 4}
            for row in payload["rows"]
        ):
            raise AssertionError("synthetic containment accounting mismatch")
        if seed_resolution_closure(payload, payload)["pass"] is not True:
            raise AssertionError("identical-seed synthetic closure failed")
        if containment_compatibility(payload, payload)["pass"] is not True:
            raise AssertionError("identical containment compatibility failed")

        bad_resolution = copy.deepcopy(payload)
        bad_resolution["x_dependent_truth_contained_energy_resolution"][0][
            "total_with_fitted_a"
        ][RESOLUTION_METRICS[0]] *= 1.20
        if seed_resolution_closure(payload, bad_resolution)["pass"] is not False:
            raise AssertionError("synthetic resolution closure fail-safe did not fire")
        bad_efficiency = copy.deepcopy(payload)
        bad_efficiency["rows"][0]["event_counts"]["truth_contained"] = 900
        bad_efficiency["rows"][0]["event_counts"]["excluded"] = 100
        if containment_compatibility(payload, bad_efficiency)["pass"] is not False:
            raise AssertionError("synthetic containment fail-safe did not fire")
        bad_selection = copy.deepcopy(payload)
        bad_selection["selection"]["predicate"] = "tuned"
        expect_error(
            lambda: validate_raw_summary(bad_selection, 0.0, True, None),
            "output contract mismatch",
        )

        target = temporary / "occupied_output"
        target.mkdir()
        original_output = globals()["OUTPUT_DIR"]
        try:
            globals()["OUTPUT_DIR"] = target
            expect_error(require_output_absent, "never overwrite")
        finally:
            globals()["OUTPUT_DIR"] = original_output

        failed_summary = temporary / "all_event_summary.json"
        failed_manifest = temporary / "all_event_analysis_manifest.json"
        failed_contract = temporary / "all_event_contract.json"
        synthetic_failed = {
            "fitted_a": 0.0,
            "rows": [
                {
                    "full_deposit_point_gate_pass": False,
                    "full_deposit_wilson95_lower_gate_pass": False,
                }
                for _ in range(9)
            ],
            "quality_gates_before_seed_closure": {"pass": False},
            "final_quality_gate": {"pass": False},
            "provenance": {
                "analyzer_sha256": EXPECTED_HASHES["frozen_all_event_analyzer"],
                "design_sha256": EXPECTED_HASHES["design"],
                "fitted_a_draws": {"sha256": EXPECTED_HASHES["raw_draws"]},
            },
        }
        write_json(failed_summary, synthetic_failed)
        write_json(failed_manifest, {"schema_version": 3})
        write_json(
            failed_contract,
            {
                "status": "production_analysis_complete_primary_quality_gate_failed",
                "primary_output": {
                    "sha256": sha256(failed_summary),
                    "final_quality_gate_pass": False,
                },
                "wrapper": {
                    "sha256": EXPECTED_HASHES["frozen_all_event_wrapper"]
                },
            },
        )
        validate_all_event_failure(failed_summary, failed_manifest, failed_contract)

    print(
        "SELF-TEST PASS: deterministic contained selection/response/bootstrap, "
        "RMS+central68 closure, containment compatibility, failed-all-event link, "
        "and no-overwrite fail-safe"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("self-test", "preflight", "run"))
    args = parser.parse_args()
    if args.command == "self-test":
        run_self_test()
        return 0
    validated = validate_contract(
        require_complete=args.command == "run",
        require_all_event_failure=args.command == "run",
    )
    if args.command == "preflight":
        if PREFLIGHT_OUTPUT.exists():
            raise ContractError(
                f"preflight already exists; never overwrite, version it: {PREFLIGHT_OUTPUT}"
            )
        write_json(PREFLIGHT_OUTPUT, preflight_payload(validated))
        print(PREFLIGHT_OUTPUT)
    else:
        run_production(validated)
        print(OUTPUT_DIR / CONTRACT_OUTPUT_NAME)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ContractError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
