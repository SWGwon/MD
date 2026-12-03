#!/usr/bin/env python3
"""Hash-locked, one-shot Co-60 holdout at the final conditional a=0 point.

`preflight` validates only simulation/code provenance and deliberately does not
stat, hash, or open either real-data file. `run` requires both the frozen
preflight SHA and a completed seed-3 adjudication artifact before unblinding.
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
from typing import Any


SCRIPT = Path(__file__).resolve()
HERE = SCRIPT.parent
REPO = HERE.parent.parent
RUNNER = HERE / "run_co60_holdout.py"
FITTER = HERE / "fit_co60_holdout.cpp"
MC_DIR = (
    REPO
    / "results/simulation/data_mc_optical_scan/"
    "20260820_co60_holdout_conditional_l2_r056_gm1_300000evt/"
    "co60_holdout_conditional_l2_r056_gm1"
)
MC_ROOT = MC_DIR / "Co60.root"
MC_MANIFEST = MC_DIR / "Co60.manifest.json"
MC_VALIDATION = MC_DIR / "Co60.validation.json"
MC_RUN_MANIFEST = MC_DIR.parent / "run_manifest.json"
MC_PREPARATION = MC_DIR.parent / "PREPARATION.json"
CS1_DIR = (
    REPO
    / "results/simulation/data_mc_optical_scan/"
    "20260820_cs137_template_r_eff_gm1_attenuation_2_coarse_100000evt/"
    "ptfe_common_flat_reflectivity_0p56__source_x_mm_0"
)
CS2_DIR = (
    REPO
    / "results/simulation/data_mc_optical_scan/"
    "20260820_cs137_template_r_eff_gm1_attenuation_2_seed2_closure_100000evt/"
    "ptfe_common_flat_reflectivity_0p56__source_x_mm_0"
)
CS1_MANIFEST = CS1_DIR / "Cs137.manifest.json"
CS2_MANIFEST = CS2_DIR / "Cs137.manifest.json"
CS1_ROOT = CS1_DIR / "Cs137.root"
CS2_ROOT = CS2_DIR / "Cs137.root"
DATA_PATH = REPO / "data/final_module/optical_gel/Co60_1hr_prod.root"
BACKGROUND_PATH = REPO / "data/final_module/optical_gel/background_1hr_prod.root"
OUTPUT_DIR = REPO / "results/data_mc/co60_blind_holdout/20260820_conditional_l2_r056_gm1_a0_one_shot"
PREFLIGHT_PATH = HERE / "CO60_A0_HOLDOUT_PREFLIGHT.json"

EXPECTED_STATIC_HASHES = {
    "runner": "e284a05d1a5638fd890e486b46c78708489293811eaf2ffe51f135dd16bae1b5",
    "fitter": "543cb2fe13de61646ae88e3055698a02eefd5235f315763f4f9c7a1e3501dddb",
    "mc_root": "0a5a1dc09ff886e9ede192f12e505334819eb5310899356427365aa4bc5a899d",
    "mc_manifest": "2ce86c992da254a7618b9032ebcbf9a1d6068eec80927cbdf1dcca5430cc2e92",
    "mc_validation": "010f120f591e374dcd49573b2a133e6db255f61df2ee999ac99b2e997137f393",
    "mc_run_manifest": "3fde0b352f31e8332c6edb7a29caa34f7cf2ecb15d6ba43a5ba3f7981fd741e2",
    "mc_preparation": "e26de39c11e6ab52a0a8dc81d076c445f48b85594162aaa30e5a738e96a0083e",
    "cs1_manifest": "7172b827f8d8f8566d4a2bede59600b6b8fc95e405cba56e8c490f73325bb4dc",
    "cs1_root": "07afd83ff79625117a19465d05a825cbdf1860ee61530851656a52656e4be2eb",
    "cs2_manifest": "b8805657d6c21db3272a62857a65e7bc78205bbfcf046d3e7e747e63b3f50e98",
    "cs2_root": "2ac68d27df9915a0c8fa7ce4bc2246873c15501597f1ba45a0778485a10de285",
}
EXPECTED_SEED3_WRAPPER_SHA256 = (
    "9bbbd473ba55b8fa03428ddd5a8adc89386d4da0d8f53fcb47316792809df132"
)
EXPECTED_SEED3_PREFLIGHT_SHA256 = (
    "d3114045f20bc3ae14d97dc3025b00b15ebfc2bc40e3f02e4835b852d67a8ceb"
)
R_EFF = 0.56
A_EXTRA = 0.0
ATTENUATION_SCALE = 2.0
PMT0 = 1.1545479515879176
PMT1 = 0.8661398590025138
FIT_WINDOW = [65.0, 150.0]
NPE_PER_CHARGE = 0.003047797883
BIN_WIDTH = 1.0
XMAX = 300.0
BACKGROUND_ALPHA_SCALE = 1.0
BOOTSTRAP_REPLICATES = 300
BOOTSTRAP_SEED = 2026082101
GOF_TOYS = 500
GOF_SEED = 2026082102
VARIANTS = [
    {
        "id": "primary_alpha1_window65_150",
        "role": "primary",
        "window_preset": "primary",
        "fit_window_npe": [65.0, 150.0],
        "background_alpha_scale": 1.0,
        "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        "gof_toys": GOF_TOYS,
    },
    {
        "id": "diagnostic_alpha0p988_window65_150",
        "role": "predeclared_alpha_sensitivity_never_selected_or_applied",
        "window_preset": "primary",
        "fit_window_npe": [65.0, 150.0],
        "background_alpha_scale": 0.988,
        "bootstrap_replicates": 0,
        "gof_toys": 0,
    },
    {
        "id": "diagnostic_alpha0p976144_window65_150",
        "role": "predeclared_alpha_sensitivity_never_selected_or_applied",
        "window_preset": "primary",
        "fit_window_npe": [65.0, 150.0],
        "background_alpha_scale": 0.976144,
        "bootstrap_replicates": 0,
        "gof_toys": 0,
    },
    {
        "id": "diagnostic_alpha0p999856_window65_150",
        "role": "predeclared_alpha_sensitivity_never_selected_or_applied",
        "window_preset": "primary",
        "fit_window_npe": [65.0, 150.0],
        "background_alpha_scale": 0.999856,
        "bootstrap_replicates": 0,
        "gof_toys": 0,
    },
    {
        "id": "diagnostic_alpha1_window60_145",
        "role": "predeclared_window_sensitivity_never_selected_or_applied",
        "window_preset": "low",
        "fit_window_npe": [60.0, 145.0],
        "background_alpha_scale": 1.0,
        "bootstrap_replicates": 0,
        "gof_toys": 0,
    },
    {
        "id": "diagnostic_alpha1_window70_155",
        "role": "predeclared_window_sensitivity_never_selected_or_applied",
        "window_preset": "high",
        "fit_window_npe": [70.0, 155.0],
        "background_alpha_scale": 1.0,
        "bootstrap_replicates": 0,
        "gof_toys": 0,
    },
    {
        "id": "diagnostic_alpha1_window45_170",
        "role": "predeclared_window_sensitivity_never_selected_or_applied",
        "window_preset": "broad",
        "fit_window_npe": [45.0, 170.0],
        "background_alpha_scale": 1.0,
        "bootstrap_replicates": 0,
        "gof_toys": 0,
    },
]


class ContractError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def static_paths() -> dict[str, Path]:
    return {
        "runner": RUNNER,
        "fitter": FITTER,
        "mc_root": MC_ROOT,
        "mc_manifest": MC_MANIFEST,
        "mc_validation": MC_VALIDATION,
        "mc_run_manifest": MC_RUN_MANIFEST,
        "mc_preparation": MC_PREPARATION,
        "cs1_manifest": CS1_MANIFEST,
        "cs1_root": CS1_ROOT,
        "cs2_manifest": CS2_MANIFEST,
        "cs2_root": CS2_ROOT,
    }


def static_hashes() -> dict[str, str]:
    observed = {name: sha256(path) for name, path in static_paths().items()}
    if observed != EXPECTED_STATIC_HASHES:
        differences = {
            key: [observed.get(key), EXPECTED_STATIC_HASHES.get(key)]
            for key in sorted(set(observed) | set(EXPECTED_STATIC_HASHES))
            if observed.get(key) != EXPECTED_STATIC_HASHES.get(key)
        }
        raise ContractError(f"frozen Co code/MC hashes changed: {differences}")
    return observed


def load_runner() -> Any:
    spec = importlib.util.spec_from_file_location("co60_frozen_runner", RUNNER)
    if spec is None or spec.loader is None:
        raise ContractError("cannot import frozen Co holdout runner")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def manifest_declared_assets(runner: Any) -> tuple[dict[str, Path], dict[str, str]]:
    paths: dict[str, Path] = {}
    hashes: dict[str, str] = {}
    for manifest_label, manifest_path in (
        ("co", MC_MANIFEST),
        ("cs_seed1", CS1_MANIFEST),
        ("cs_seed2", CS2_MANIFEST),
    ):
        manifest = load_json(manifest_path)
        inputs = manifest.get("inputs", {})
        if not isinstance(inputs, dict):
            raise ContractError(f"manifest inputs missing: {manifest_path}")
        categories = (
            "chain",
            "compatibility_patch",
            "declared",
            "macro_snapshot",
            "user_macro",
        )
        for category in categories:
            raw_records = inputs.get(category)
            records = raw_records if isinstance(raw_records, list) else [raw_records]
            if not records or any(not isinstance(record, dict) for record in records):
                raise ContractError(
                    f"manifest input category {category} malformed: {manifest_path}"
                )
            for index, record in enumerate(records):
                recorded_path = record.get("path")
                recorded_hash = record.get("sha256")
                recorded_bytes = record.get("bytes")
                if not isinstance(recorded_path, str) or not isinstance(
                    recorded_hash, str
                ):
                    raise ContractError(
                        f"manifest input record malformed: {manifest_path} {category}"
                    )
                path = runner.resolve_recorded_path(recorded_path, manifest_path.parent)
                observed_hash = sha256(path)
                if observed_hash != recorded_hash or (
                    isinstance(recorded_bytes, int)
                    and path.stat().st_size != recorded_bytes
                ):
                    raise ContractError(
                        f"manifest-declared asset changed: {manifest_label}/{category}/{index}"
                    )
                key = f"{manifest_label}:{category}:{index}:{path.name}"
                paths[key] = path
                hashes[key] = observed_hash
    return paths, hashes


def validate_mc_contract(runner: Any) -> dict[str, Any]:
    primary = runner.validate_mc(
        MC_ROOT, R_EFF, ATTENUATION_SCALE, PMT0, PMT1, 300000, CS2_MANIFEST
    )
    co_manifest = runner.load_json(MC_MANIFEST)
    _, co_parameters = runner.parameters_from_manifest(co_manifest, MC_MANIFEST)
    seed1 = runner.validate_cs_reference(CS1_MANIFEST, co_manifest, co_parameters)
    run_manifest = load_json(MC_RUN_MANIFEST)
    runs = run_manifest.get("runs", [])
    if not (
        primary.get("entries") == 300000
        and primary.get("root_sha256") == EXPECTED_STATIC_HASHES["mc_root"]
        and primary.get("worker_count") == 24
        and primary.get("worker_seed_min_max") == [1190000001, 1190000024]
        and primary.get("expected_optical_point", {}).get(
            "R_eff_flat_wet_dry"
        )
        == R_EFF
        and primary.get("expected_optical_point", {}).get(
            "gdls_attenuation_scale"
        )
        == ATTENUATION_SCALE
        and primary.get("expected_optical_point", {}).get(
            "pmt_efficiency_corr_id0_id1"
        )
        == [PMT0, PMT1]
        and len(runs) == 1
        and runs[0].get("status") == "complete"
        and runs[0].get("events") == 300000
        and runs[0].get("jobs") == 24
        and runs[0].get("seed") == 1190000001
        and runs[0].get("seed_last_worker") == 1190000024
        and runs[0].get("output_sha256") == EXPECTED_STATIC_HASHES["mc_root"]
        and seed1.get("manifest_sha256") == EXPECTED_STATIC_HASHES["cs1_manifest"]
        and seed1.get("root_sha256") == EXPECTED_STATIC_HASHES["cs1_root"]
        and primary.get("final_center_cs_reference", {}).get("manifest_sha256")
        == EXPECTED_STATIC_HASHES["cs2_manifest"]
        and primary.get("final_center_cs_reference", {}).get("root_sha256")
        == EXPECTED_STATIC_HASHES["cs2_root"]
    ):
        raise ContractError("completed Co MC / two-seed center-Cs transfer gate failed")
    _, declared_hashes = manifest_declared_assets(runner)
    return {
        "co_and_seed2": primary,
        "independent_seed1_reference": seed1,
        "all_manifest_declared_asset_hashes": declared_hashes,
    }


def contract_payload() -> dict[str, Any]:
    return {
        "R_eff_fixed": R_EFF,
        "a_extra_fixed_physical_boundary": A_EXTRA,
        "legacy_a_0p11_forbidden_in_primary": True,
        "gain_fixed_primary": 1.0,
        "fit_window_npe": FIT_WINDOW,
        "only_profiled_source_parameter": "normalization",
        "binwise_off_means_profiled_by_exact_on_off_W_stat": True,
        "diagnostic_gain_profile_never_applied": True,
        "diagnostic_two_shoulder_gains_never_applied": True,
        "gdls_attenuation_scale_fixed": ATTENUATION_SCALE,
        "pmt_efficiency_corr_id0_id1_fixed": [PMT0, PMT1],
        "background_alpha_scale": BACKGROUND_ALPHA_SCALE,
        "npe_per_charge": NPE_PER_CHARGE,
        "bin_width_npe": BIN_WIDTH,
        "xmax_npe": XMAX,
        "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "parametric_gof_toys": GOF_TOYS,
        "parametric_gof_seed": GOF_SEED,
        "variants": VARIANTS,
        "variant_policy": (
            "only primary_alpha1_window65_150 is primary; alpha/window variants "
            "are separate diagnostic outputs and are never selected or applied"
        ),
    }


def preflight_payload(
    frozen: dict[str, str], mc_validation: dict[str, Any]
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "status": "frozen_waiting_for_seed3_adjudication_before_unblinding",
        "data_blindness": {
            "co_data_path_recorded_only": str(DATA_PATH),
            "background_path_recorded_only": str(BACKGROUND_PATH),
            "real_data_or_background_statted_hashed_or_opened": False,
            "real_data_hashes": None,
        },
        "production_contract": contract_payload(),
        "completed_mc_validation": mc_validation,
        "frozen_static_hashes": frozen,
        "one_shot_wrapper_sha256": sha256(SCRIPT),
        "output_directory": str(OUTPUT_DIR),
        "output_absent": not OUTPUT_DIR.exists(),
        "seed3_completion_gate": {
            "required_before_run": True,
            "adjudication_wrapper_sha256": EXPECTED_SEED3_WRAPPER_SHA256,
            "adjudication_preflight_sha256": EXPECTED_SEED3_PREFLIGHT_SHA256,
            "adjudication_result_hash_not_known_before_seed3": True,
        },
    }


def validate_preflight(
    expected_sha256: str, frozen: dict[str, str], path: Path = PREFLIGHT_PATH
) -> tuple[dict[str, Any], str]:
    if len(expected_sha256) != 64 or any(
        character not in "0123456789abcdef" for character in expected_sha256
    ):
        raise ContractError("preflight SHA must be lowercase 64-hex")
    if not path.is_file():
        raise ContractError("Co a=0 preflight is missing")
    observed = sha256(path)
    if observed != expected_sha256:
        raise ContractError(f"Co a=0 preflight SHA mismatch: {observed}")
    payload = load_json(path)
    blindness = payload.get("data_blindness", {})
    seed3 = payload.get("seed3_completion_gate", {})
    if not (
        payload.get("schema_version") == 1
        and payload.get("status")
        == "frozen_waiting_for_seed3_adjudication_before_unblinding"
        and payload.get("production_contract") == contract_payload()
        and payload.get("frozen_static_hashes") == frozen
        and payload.get("one_shot_wrapper_sha256") == sha256(SCRIPT)
        and payload.get("output_directory") == str(OUTPUT_DIR)
        and payload.get("output_absent") is True
        and blindness.get("co_data_path_recorded_only") == str(DATA_PATH)
        and blindness.get("background_path_recorded_only") == str(BACKGROUND_PATH)
        and blindness.get("real_data_or_background_statted_hashed_or_opened")
        is False
        and blindness.get("real_data_hashes") is None
        and seed3.get("required_before_run") is True
        and seed3.get("adjudication_wrapper_sha256")
        == EXPECTED_SEED3_WRAPPER_SHA256
        and seed3.get("adjudication_preflight_sha256")
        == EXPECTED_SEED3_PREFLIGHT_SHA256
    ):
        raise ContractError("Co a=0 preflight content mismatch")
    return payload, observed


def validate_seed3_completion(path: Path, expected_sha256: str) -> dict[str, Any]:
    if not path.is_file() or sha256(path) != expected_sha256:
        raise ContractError("completed seed3 adjudication contract/hash is required")
    payload = load_json(path)
    summary_record = payload.get("summary", {})
    summary_path_text = summary_record.get("path")
    if not isinstance(summary_path_text, str):
        raise ContractError("seed3 adjudication summary path is missing")
    summary_path = Path(summary_path_text).resolve()
    if not summary_path.is_file() or sha256(summary_path) != summary_record.get(
        "sha256"
    ):
        raise ContractError("seed3 adjudication summary hash mismatch")
    summary = load_json(summary_path)
    expected_summary_status = (
        "quality_gate_pass"
        if payload.get("status") == "production_complete_quality_gate_pass"
        else "quality_gate_failed"
    )
    if not (
        payload.get("status")
        in {
            "production_complete_quality_gate_pass",
            "production_complete_quality_gate_failed",
        }
        and payload.get("wrapper_sha256") == EXPECTED_SEED3_WRAPPER_SHA256
        and payload.get("preflight_sha256") == EXPECTED_SEED3_PREFLIGHT_SHA256
        and isinstance(summary_record.get("sha256"), str)
        and summary.get("status") == expected_summary_status
        and summary.get("provenance", {}).get("wrapper_sha256")
        == EXPECTED_SEED3_WRAPPER_SHA256
        and summary.get("provenance", {}).get("frozen_preflight", {}).get(
            "sha256"
        )
        == EXPECTED_SEED3_PREFLIGHT_SHA256
    ):
        raise ContractError("seed3 adjudication is not a completed frozen run")
    return {
        "contract": payload,
        "summary_path": summary_path,
        "summary_sha256": summary_record["sha256"],
    }


def replace_path_strings(value: Any, old: str, new: str) -> Any:
    if isinstance(value, str):
        return value.replace(old, new)
    if isinstance(value, list):
        return [replace_path_strings(item, old, new) for item in value]
    if isinstance(value, dict):
        return {key: replace_path_strings(item, old, new) for key, item in value.items()}
    return value


def require_output_absent(path: Path = OUTPUT_DIR) -> None:
    if path.exists():
        raise ContractError(f"one-shot output exists; never overwrite: {path}")


def validate_numeric_tsv(path: Path, first_column: str, expected_rows: int) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    if len(lines) != expected_rows + 1:
        raise ContractError(f"TSV row count mismatch: {path}")
    header = lines[0].split("\t")
    if not header or header[0] != first_column or len(header) < 2:
        raise ContractError(f"TSV header mismatch: {path}")
    identifiers: list[int] = []
    for line in lines[1:]:
        fields = line.split("\t")
        if len(fields) != len(header):
            raise ContractError(f"TSV column count mismatch: {path}")
        try:
            identifiers.append(int(fields[0]))
            values = [float(value) for value in fields[1:]]
        except ValueError as error:
            raise ContractError(f"non-numeric TSV row: {path}") from error
        if not all(math.isfinite(value) for value in values):
            raise ContractError(f"non-finite TSV row: {path}")
    if identifiers != list(range(expected_rows)):
        raise ContractError(f"TSV identifiers are not exact 0..N-1: {path}")


def command_flags(command: list[Any]) -> dict[str, str]:
    if len(command) < 3 or (len(command) - 1) % 2:
        raise ContractError("runner provenance command is not flag/value pairs")
    result: dict[str, str] = {}
    for index in range(1, len(command), 2):
        flag = str(command[index])
        if not flag.startswith("--") or flag in result:
            raise ContractError("runner provenance command has malformed flags")
        result[flag] = str(command[index + 1])
    return result


def validate_holdout_output(
    directory: Path,
    variant: dict[str, Any],
    expected_events: int = 300000,
    recorded_output_directory: Path | None = None,
) -> dict[str, Any]:
    result = load_json(directory / "holdout_result.json")
    provenance = load_json(directory / "PROVENANCE.json")
    contract = result.get("contract", {})
    inputs = result.get("inputs", {})
    blind = provenance.get("blind_contract", {})
    software = provenance.get("software", {})
    diagnostic = result.get("diagnostic_gain_profile_not_applied", {})
    shoulders = result.get("diagnostic_two_shoulder_transfer_not_applied", {})
    flags = command_flags(software.get("command", []))
    numeric_flags = {
        "--R-eff": R_EFF,
        "--a-extra": A_EXTRA,
        "--fit-low": float(variant["fit_window_npe"][0]),
        "--fit-high": float(variant["fit_window_npe"][1]),
        "--npe-per-charge": NPE_PER_CHARGE,
        "--bin-width": BIN_WIDTH,
        "--xmax": XMAX,
        "--background-alpha-scale": float(variant["background_alpha_scale"]),
        "--bootstrap-replicates": int(variant["bootstrap_replicates"]),
        "--bootstrap-seed": BOOTSTRAP_SEED,
        "--gof-toys": int(variant["gof_toys"]),
        "--gof-seed": GOF_SEED,
    }
    if any(
        flag not in flags or float(flags[flag]) != float(expected)
        for flag, expected in numeric_flags.items()
    ):
        raise ContractError("runner provenance command numeric contract mismatch")
    recorded_output = recorded_output_directory or directory
    for flag, expected in (
        ("--data", inputs.get("data")),
        ("--background", inputs.get("background")),
        ("--mc", inputs.get("mc")),
        ("--output", str(recorded_output)),
    ):
        if flag not in flags or Path(flags[flag]).resolve() != Path(str(expected)).resolve():
            raise ContractError(f"runner provenance command path mismatch: {flag}")
    if not (
        contract.get("R_eff_fixed") == R_EFF
        and contract.get("a_extra_fixed") == A_EXTRA
        and contract.get("gain_fixed_primary") == 1.0
        and contract.get("fit_window_npe") == variant["fit_window_npe"]
        and contract.get("statistic")
        == "raw on/off W-stat; source area and binwise off means profiled"
        and inputs.get("background_alpha_scale")
        == variant["background_alpha_scale"]
        and inputs.get("mc_generated_nonzero", [None])[0] == expected_events
        and diagnostic.get("applied_to_primary_prediction") is False
        and shoulders.get("applied_to_primary_prediction") is False
        and blind.get("R_eff_fixed") == R_EFF
        and blind.get("a_extra_fixed") == A_EXTRA
        and blind.get("gain_fixed") == 1.0
        and blind.get("window_preset") == variant["window_preset"]
        and blind.get("fit_window_npe") == variant["fit_window_npe"]
        and blind.get("only_profiled_source_parameter") == "normalization"
        and blind.get("diagnostic_gain_never_applied") is True
        and blind.get("background_alpha_scale")
        == variant["background_alpha_scale"]
        and blind.get("gdls_attenuation_scale_fixed") == ATTENUATION_SCALE
        and blind.get("pmt_efficiency_corr_id0_id1_fixed") == [PMT0, PMT1]
        and blind.get("bootstrap_replicates")
        == variant["bootstrap_replicates"]
        and blind.get("parametric_gof_toys") == variant["gof_toys"]
        and software.get("source_sha256") == EXPECTED_STATIC_HASHES["fitter"]
        and software.get("wrapper_sha256") == EXPECTED_STATIC_HASHES["runner"]
    ):
        raise ContractError("Co output violated the frozen a=0 primary contract")
    required = {
        "holdout_result.json",
        "PROVENANCE.json",
        "diagnostic_gain_profile.tsv",
        "diagnostic_gain_profile_low_shoulder.tsv",
        "diagnostic_gain_profile_high_shoulder.tsv",
        "co60_holdout_overlay.png",
        "diagnostics.root",
        "pulls.tsv",
    }
    if not all((directory / name).is_file() for name in required):
        raise ContractError("Co output artifact set is incomplete")
    if int(variant["bootstrap_replicates"]) > 0:
        bootstrap = load_json(directory / "bootstrap_summary.json")
        if bootstrap.get("replicates") != variant["bootstrap_replicates"]:
            raise ContractError("bootstrap summary replicate mismatch")
        validate_numeric_tsv(
            directory / "bootstrap.tsv",
            "replicate",
            int(variant["bootstrap_replicates"]),
        )
    elif (directory / "bootstrap.tsv").exists() or (
        directory / "bootstrap_summary.json"
    ).exists():
        raise ContractError("diagnostic variant unexpectedly ran bootstrap")
    if int(variant["gof_toys"]) > 0:
        gof = load_json(directory / "parametric_gof_summary.json")
        if gof.get("toys") != variant["gof_toys"]:
            raise ContractError("GOF summary toy mismatch")
        validate_numeric_tsv(
            directory / "parametric_gof_toys.tsv",
            "toy",
            int(variant["gof_toys"]),
        )
    elif (directory / "parametric_gof_toys.tsv").exists() or (
        directory / "parametric_gof_summary.json"
    ).exists():
        raise ContractError("diagnostic variant unexpectedly ran GOF toys")
    return {"result": result, "runner_provenance": provenance}


def production_command(staging: Path, variant: dict[str, Any]) -> list[str]:
    return [
        sys.executable,
        str(RUNNER),
        "--mc-root",
        str(MC_ROOT),
        "--cs-reference-manifest",
        str(CS2_MANIFEST),
        "--data",
        str(DATA_PATH),
        "--background",
        str(BACKGROUND_PATH),
        "--R-eff",
        "0.56",
        "--a-extra",
        "0",
        "--expected-gdls-attenuation-scale",
        "2",
        "--expected-pmt0-efficiency-corr",
        "1.1545479515879176",
        "--expected-pmt1-efficiency-corr",
        "0.8661398590025138",
        "--window-preset",
        str(variant["window_preset"]),
        "--npe-per-charge",
        "0.003047797883",
        "--bin-width",
        "1",
        "--xmax",
        "300",
        "--background-alpha-scale",
        f"{float(variant['background_alpha_scale']):.17g}",
        "--bootstrap-replicates",
        str(int(variant["bootstrap_replicates"])),
        "--bootstrap-seed",
        "2026082101",
        "--gof-toys",
        str(int(variant["gof_toys"])),
        "--gof-seed",
        "2026082102",
        "--minimum-mc-events",
        "300000",
        "--output-dir",
        str(staging),
    ]


def runtime_snapshot(
    seed3_contract: Path,
    seed3_summary: Path,
    declared_assets: dict[str, Path],
) -> dict[str, str]:
    paths = {
        **static_paths(),
        "one_shot_wrapper": SCRIPT,
        "preflight": PREFLIGHT_PATH,
        "seed3_adjudication_contract": seed3_contract,
        "seed3_adjudication_summary": seed3_summary,
        "co_data": DATA_PATH,
        "background": BACKGROUND_PATH,
    }
    paths.update(
        {f"manifest_declared_asset:{key}": path for key, path in declared_assets.items()}
    )
    return {name: sha256(path) for name, path in paths.items()}


def run_production(
    expected_preflight_sha256: str,
    seed3_contract: Path,
    expected_seed3_sha256: str,
) -> None:
    require_output_absent()
    frozen = static_hashes()
    preflight, preflight_sha = validate_preflight(
        expected_preflight_sha256, frozen
    )
    seed3_payload = validate_seed3_completion(
        seed3_contract, expected_seed3_sha256
    )
    runner = load_runner()
    mc_validation = validate_mc_contract(runner)
    declared_assets, declared_hashes = manifest_declared_assets(runner)
    if declared_hashes != mc_validation["all_manifest_declared_asset_hashes"]:
        raise ContractError("manifest-declared asset snapshot mismatch")
    if mc_validation != preflight.get("completed_mc_validation"):
        raise ContractError("Co MC validation differs from frozen preflight")
    # Real files are first touched here, after the completed seed3 gate.
    if not DATA_PATH.is_file() or not BACKGROUND_PATH.is_file():
        raise ContractError("real Co/background files are missing at authorized run time")
    seed3_summary = seed3_payload["summary_path"]
    initial = runtime_snapshot(seed3_contract, seed3_summary, declared_assets)
    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(
        tempfile.mkdtemp(prefix=".co60_a0_one_shot_staging_", dir=OUTPUT_DIR.parent)
    )
    published = False
    try:
        validated_outputs: dict[str, dict[str, Any]] = {}
        commands: dict[str, list[str]] = {}
        runner_provenance_hashes: dict[str, str] = {}
        for variant in VARIANTS:
            identifier = str(variant["id"])
            variant_staging = staging / identifier
            variant_final = OUTPUT_DIR / identifier
            command = production_command(variant_staging, variant)
            subprocess.run(command, cwd=REPO, check=True)
            runner_provenance_path = variant_staging / "PROVENANCE.json"
            runner_provenance = load_json(runner_provenance_path)
            runner_provenance = replace_path_strings(
                runner_provenance, str(variant_staging), str(variant_final)
            )
            write_json(runner_provenance_path, runner_provenance)
            validated_outputs[identifier] = validate_holdout_output(
                variant_staging,
                variant,
                recorded_output_directory=variant_final,
            )
            commands[identifier] = replace_path_strings(
                command, str(variant_staging), str(variant_final)
            )
            runner_provenance_hashes[identifier] = sha256(
                runner_provenance_path
            )
        final = runtime_snapshot(seed3_contract, seed3_summary, declared_assets)
        if final != initial or static_hashes() != frozen:
            raise ContractError("Co source/MC/Data input changed during one-shot run")
        one_shot = {
            "schema_version": 1,
            "status": "blind_holdout_complete_no_Co_parameter_transferred",
            "frozen_contract": contract_payload(),
            "preflight": {
                "path": str(PREFLIGHT_PATH),
                "sha256": preflight_sha,
                "data_unopened_when_frozen": True,
            },
            "seed3_adjudication_completion": {
                "path": str(seed3_contract),
                "sha256": expected_seed3_sha256,
                "status": seed3_payload["contract"]["status"],
                "summary_path": str(seed3_summary),
                "summary_sha256": seed3_payload["summary_sha256"],
            },
            "runtime_input_hashes": initial,
            "runtime_input_hashes_before_after_identical": True,
            "runner_output_contract_validated": True,
            "diagnostic_gains_applied_to_primary": False,
            "diagnostic_variants_selected_or_applied_to_primary": False,
            "one_shot_wrapper_sha256": sha256(SCRIPT),
            "production_commands_by_variant": commands,
            "runner_provenance_sha256_by_variant": runner_provenance_hashes,
            "output_hashes_before_this_manifest": {
                str(path.relative_to(staging)): sha256(path)
                for path in sorted(staging.rglob("*"))
                if path.is_file()
            },
            "primary_result": validated_outputs[
                "primary_alpha1_window65_150"
            ]["result"][
                "primary_frozen_prediction"
            ],
            "diagnostic_results": {
                identifier: {
                    "role": next(
                        variant["role"]
                        for variant in VARIANTS
                        if variant["id"] == identifier
                    ),
                    "contract": value["result"]["contract"],
                    "frozen_g1_fit_diagnostic": value["result"][
                        "primary_frozen_prediction"
                    ],
                    "gain_profile_not_applied": value["result"][
                        "diagnostic_gain_profile_not_applied"
                    ],
                    "two_shoulder_gains_not_applied": value["result"][
                        "diagnostic_two_shoulder_transfer_not_applied"
                    ],
                }
                for identifier, value in validated_outputs.items()
                if identifier != "primary_alpha1_window65_150"
            },
        }
        write_json(staging / "A0_ONE_SHOT_PROVENANCE.json", one_shot)
        if runtime_snapshot(seed3_contract, seed3_summary, declared_assets) != initial or sha256(SCRIPT) != initial[
            "one_shot_wrapper"
        ]:
            raise ContractError("input changed while publishing Co one-shot output")
        require_output_absent()
        staging.rename(OUTPUT_DIR)
        published = True
    finally:
        if not published and staging.exists():
            shutil.rmtree(staging)


def expect_error(callback: Any, phrase: str) -> None:
    try:
        callback()
    except ContractError as error:
        if phrase not in str(error):
            raise AssertionError((phrase, str(error))) from error
    else:
        raise AssertionError(f"expected ContractError containing {phrase!r}")


def run_self_test() -> None:
    frozen = static_hashes()
    runner = load_runner()
    validation = validate_mc_contract(runner)
    with tempfile.TemporaryDirectory(prefix="md_co60_a0_one_shot_test_") as raw:
        root = Path(raw)
        cflags = subprocess.check_output(["root-config", "--cflags"], text=True).split()
        libs = subprocess.check_output(["root-config", "--libs"], text=True).split()
        maker = root / "make_inputs"
        subprocess.run(
            [
                os.environ.get("CXX", "g++"),
                "-std=c++17",
                "-O2",
                *cflags,
                str(HERE / "tests/make_synthetic_inputs.cpp"),
                "-o",
                str(maker),
                *libs,
            ],
            check=True,
        )
        synthetic = root / "inputs"
        subprocess.run([str(maker), str(synthetic)], check=True)
        output = root / "result"
        command = [
            sys.executable,
            str(RUNNER),
            "--mc-root",
            str(synthetic / "Co60.root"),
            "--data",
            str(synthetic / "Co60_data.root"),
            "--background",
            str(synthetic / "background.root"),
            "--R-eff",
            "0.56",
            "--a-extra",
            "0",
            "--expected-gdls-attenuation-scale",
            "2",
            "--expected-pmt0-efficiency-corr",
            str(PMT0),
            "--expected-pmt1-efficiency-corr",
            str(PMT1),
            "--window-preset",
            "primary",
            "--bootstrap-replicates",
            "3",
            "--gof-toys",
            "4",
            "--allow-unvalidated-mc",
            "--output-dir",
            str(output),
        ]
        subprocess.run(command, cwd=REPO, check=True)
        synthetic_variant = {
            "id": "synthetic_primary_alpha1_window65_150",
            "role": "synthetic_primary",
            "window_preset": "primary",
            "fit_window_npe": [65.0, 150.0],
            "background_alpha_scale": 1.0,
            "bootstrap_replicates": 3,
            "gof_toys": 4,
        }
        validated = validate_holdout_output(
            output, synthetic_variant, expected_events=150000
        )
        result = validated["result"]
        if not (
            result["contract"]["a_extra_fixed"] == 0.0
            and result["contract"]["R_eff_fixed"] == R_EFF
            and result["contract"]["gain_fixed_primary"] == 1.0
            and result["contract"]["fit_window_npe"] == FIT_WINDOW
            and result["diagnostic_gain_profile_not_applied"][
                "applied_to_primary_prediction"
            ]
            is False
            and result["diagnostic_two_shoulder_transfer_not_applied"][
                "applied_to_primary_prediction"
            ]
            is False
        ):
            raise AssertionError("synthetic a=0 primary/diagnostic contract failed")
        bad = copy.deepcopy(result)
        bad["contract"]["a_extra_fixed"] = 0.11
        expect_error(
            lambda: _validate_minimal_result_negative(bad), "frozen a=0"
        )

        unauthorized_variant = copy.deepcopy(synthetic_variant)
        unauthorized_variant["fit_window_npe"] = [64.0, 150.0]
        unauthorized_variant["background_alpha_scale"] = 0.999
        expect_error(
            lambda: validate_holdout_output(
                output, unauthorized_variant, expected_events=150000
            ),
            "numeric contract mismatch",
        )

        bootstrap_copy = root / "bad_bootstrap.tsv"
        bootstrap_lines = (output / "bootstrap.tsv").read_text(
            encoding="utf-8"
        ).splitlines()
        bootstrap_fields = bootstrap_lines[1].split("\t")
        bootstrap_fields[0] = "7"
        bootstrap_lines[1] = "\t".join(bootstrap_fields)
        bootstrap_copy.write_text(
            "\n".join(bootstrap_lines) + "\n", encoding="utf-8"
        )
        expect_error(
            lambda: validate_numeric_tsv(bootstrap_copy, "replicate", 3),
            "identifiers",
        )
        bootstrap_fields[0] = "0"
        bootstrap_fields[1] = "nan"
        bootstrap_lines[1] = "\t".join(bootstrap_fields)
        bootstrap_copy.write_text(
            "\n".join(bootstrap_lines) + "\n", encoding="utf-8"
        )
        expect_error(
            lambda: validate_numeric_tsv(bootstrap_copy, "replicate", 3),
            "non-finite",
        )

        diagnostic_output = root / "diagnostic_result"
        diagnostic_command = [
            sys.executable,
            str(RUNNER),
            "--mc-root",
            str(synthetic / "Co60.root"),
            "--data",
            str(synthetic / "Co60_data.root"),
            "--background",
            str(synthetic / "background.root"),
            "--R-eff",
            "0.56",
            "--a-extra",
            "0",
            "--expected-gdls-attenuation-scale",
            "2",
            "--expected-pmt0-efficiency-corr",
            str(PMT0),
            "--expected-pmt1-efficiency-corr",
            str(PMT1),
            "--window-preset",
            "primary",
            "--background-alpha-scale",
            "0.988",
            "--bootstrap-replicates",
            "0",
            "--gof-toys",
            "0",
            "--allow-unvalidated-mc",
            "--output-dir",
            str(diagnostic_output),
        ]
        subprocess.run(diagnostic_command, cwd=REPO, check=True)
        diagnostic_variant = {
            "id": "synthetic_diagnostic_alpha0p988_window65_150",
            "role": "synthetic_diagnostic_never_applied",
            "window_preset": "primary",
            "fit_window_npe": [65.0, 150.0],
            "background_alpha_scale": 0.988,
            "bootstrap_replicates": 0,
            "gof_toys": 0,
        }
        validate_holdout_output(
            diagnostic_output, diagnostic_variant, expected_events=150000
        )
        (diagnostic_output / "bootstrap.tsv").write_text(
            "replicate\tvalue\n", encoding="utf-8"
        )
        expect_error(
            lambda: validate_holdout_output(
                diagnostic_output, diagnostic_variant, expected_events=150000
            ),
            "unexpectedly ran bootstrap",
        )
        (diagnostic_output / "bootstrap.tsv").unlink()
        (diagnostic_output / "parametric_gof_summary.json").write_text(
            "{}\n", encoding="utf-8"
        )
        expect_error(
            lambda: validate_holdout_output(
                diagnostic_output, diagnostic_variant, expected_events=150000
            ),
            "unexpectedly ran GOF",
        )

        occupied = root / "occupied_output"
        occupied.mkdir()
        expect_error(lambda: require_output_absent(occupied), "never overwrite")
        race_input = root / "race_input.txt"
        race_input.write_text("before\n", encoding="utf-8")
        before_race_hash = sha256(race_input)
        race_input.write_text("after\n", encoding="utf-8")
        if sha256(race_input) == before_race_hash:
            raise AssertionError("runtime input race hash test failed")

        fixture = root / "preflight.json"
        write_json(fixture, preflight_payload(frozen, validation))
        validate_preflight(sha256(fixture), frozen, fixture)
        expect_error(
            lambda: validate_preflight("0" * 64, frozen, fixture), "SHA mismatch"
        )
        modified = load_json(fixture)
        modified["production_contract"]["a_extra_fixed_physical_boundary"] = 0.11
        bad_fixture = root / "bad_preflight.json"
        write_json(bad_fixture, modified)
        expect_error(
            lambda: validate_preflight(sha256(bad_fixture), frozen, bad_fixture),
            "content mismatch",
        )
        modified_variant = load_json(fixture)
        modified_variant["production_contract"]["variants"][1][
            "background_alpha_scale"
        ] = 0.987
        bad_variant_fixture = root / "bad_variant_preflight.json"
        write_json(bad_variant_fixture, modified_variant)
        expect_error(
            lambda: validate_preflight(
                sha256(bad_variant_fixture), frozen, bad_variant_fixture
            ),
            "content mismatch",
        )
    if OUTPUT_DIR.exists() or PREFLIGHT_PATH.exists():
        raise AssertionError("self-test must not create production output/preflight")
    print(
        "SELF-TEST PASS: completed Co/dual-Cs MC provenance, blind preflight, "
        "a=0/g=1/norm-only primary, seven predeclared diagnostic-only variants, "
        "TSV/command/seed, SHA/race/no-overwrite gates"
    )


def _validate_minimal_result_negative(result: dict[str, Any]) -> None:
    if result.get("contract", {}).get("a_extra_fixed") != A_EXTRA:
        raise ContractError("frozen a=0 primary was changed")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("self-test", "preflight", "run"))
    parser.add_argument("--preflight-sha256")
    parser.add_argument("--seed3-adjudication-contract", type=Path)
    parser.add_argument("--seed3-adjudication-sha256")
    args = parser.parse_args()
    if args.command == "self-test":
        run_self_test()
        return 0
    frozen = static_hashes()
    runner = load_runner()
    validation = validate_mc_contract(runner)
    if args.command == "preflight":
        if PREFLIGHT_PATH.exists():
            raise ContractError(f"Co preflight exists; never overwrite: {PREFLIGHT_PATH}")
        if OUTPUT_DIR.exists():
            raise ContractError("Co output already exists before preflight")
        write_json(PREFLIGHT_PATH, preflight_payload(frozen, validation))
        print(f"{PREFLIGHT_PATH}\t{sha256(PREFLIGHT_PATH)}")
        return 0
    if not (
        args.preflight_sha256
        and args.seed3_adjudication_contract
        and args.seed3_adjudication_sha256
    ):
        raise ContractError(
            "run requires preflight SHA and completed seed3 adjudication path/SHA"
        )
    run_production(
        args.preflight_sha256,
        args.seed3_adjudication_contract.resolve(),
        args.seed3_adjudication_sha256,
    )
    print(OUTPUT_DIR / "A0_ONE_SHOT_PROVENANCE.json")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ContractError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
