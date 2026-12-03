#!/usr/bin/env python3
"""One-shot approximate L1/R=.57 center high-energy MC pilot.

This isolated workflow is deliberately smaller than the frozen two-seed L2
study.  It reports a single-seed, fixed-a=0, truth-contained MC diagnostic with
event-bootstrap propagation only.  It uses no detector Data and cannot rescue,
replace, or relax any prior failed quality gate.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
from typing import Any, Sequence


SCRIPT = Path(__file__).resolve()
STUDY_DIR = SCRIPT.parent
PROJECT_ROOT = STUDY_DIR.parents[2]
DRIVER = STUDY_DIR / "approx_l1_r057_high_energy_pilot.py"
EXECUTOR = STUDY_DIR / "execute_approx_l1_r057_high_energy_pilot.py"
BACKEND = STUDY_DIR / "analyze_approx_l1_r057_high_energy.cpp"
PLOTTER = STUDY_DIR / "plot_approx_l1_r057_high_energy.cpp"
BASE_ANALYZER = STUDY_DIR / "analyze_mono_e_response.cpp"
PROTOCOL = STUDY_DIR / "APPROX_L1_R057_HIGH_ENERGY_PROTOCOL.md"
DESIGN_DIR = (
    STUDY_DIR
    / "generated/approx_l1_r057_gm1_high_energy_center_5000evt_v1"
)
DESIGN = DESIGN_DIR / "design.json"
DRY_MANIFEST = DESIGN_DIR / "dry_manifests/seed1_run_manifest.json"
PRE_RAT_AUDIT = DESIGN_DIR / "PRE_RAT_HOLD.json"
SUPERSEDED_UNCREATED_PREFLIGHT = (
    DESIGN_DIR / "APPROX_L1_R057_HIGH_ENERGY_ANALYSIS_PREFLIGHT.json"
)
PREFLIGHT = DESIGN_DIR / "APPROX_L1_R057_HIGH_ENERGY_ANALYSIS_PREFLIGHT_V2.json"
RUN_DIR = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260825_approx_l1_r057_gm1_high_energy_center_5000evt_seed1"
)
RUN_MANIFEST = RUN_DIR / "run_manifest.json"
OUTPUT_DIR = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260825_approx_l1_r057_gm1_high_energy_center_resolution_v1"
)
PRIOR_STRICT_SUMMARY = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260824_conditional_l2_r056_gm1_high_energy_center_resolution_v1/"
    "HIGH_ENERGY_CENTER_RESOLUTION.json"
)

DRIVER_SHA256 = "ad1991cb3fc4ce9463243261ceac87141c1d6ee4a699f7c374f903af429bde62"
EXECUTOR_SHA256 = "8af0e9a276a96722371aaa26ac2ffeebdab81047e9b943a135fd8ea0a9fcb01c"
DESIGN_SHA256 = "c56657651d640e0343eec8f61c94e79d12d92e7d9ede6931e8b0b7de5cd519cb"
DRY_SHA256 = "10f9590cc53e4fb9b0012b231a4b6abef6afabe164f07e7b302fcbcd15313b62"
PRE_RAT_AUDIT_SHA256 = "42196f8c49bb468fa16e548091b56a6def074c2640fc59ea94729b8c2850a9aa"
PRIOR_STRICT_SUMMARY_SHA256 = "3a7c8869cae635315f1862f0f68eff88576cc598af32af1c264e4fe2e16c26fe"

ENERGIES_KEV = (
    950.0, 1000.0, 1050.0,
    1900.0, 2000.0, 2100.0,
    3800.0, 4000.0, 4200.0,
    7600.0, 8000.0, 8400.0,
)
NOMINAL_ENERGIES_MEV = (1.0, 2.0, 4.0, 8.0)
ROLES = ("low", "center", "high")
ROLE_FACTOR = {"low": 0.95, "center": 1.0, "high": 1.05}
EVENTS_PER_POINT = 5_000
JOBS_PER_POINT = 24
BASE_SEED = 1_808_250_001
POINT_SEED_SPACING = 100_000
EVENT_BOOTSTRAP = 1_000
EVENT_BOOTSTRAP_SEED = 2_026_082_501
Q16 = 0.15865525393145707
Q84 = 0.84134474606854293
EXPECTED_PMT = [1.1545479515879176, 0.8661398590025138]


class ContractError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def sha256(path: Path) -> str:
    require(path.is_file() and path.stat().st_size > 0, f"missing/empty file: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ContractError(f"cannot read JSON {path}: {error}") from error


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def write_text(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(path)


def load_module(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def record(path: Path) -> dict[str, Any]:
    path = path.resolve()
    return {"path": str(path), "sha256": sha256(path), "size": path.stat().st_size}


def source_paths() -> dict[str, Path]:
    return {
        "simulation_driver": DRIVER,
        "consume_only_executor": EXECUTOR,
        "analysis_backend": BACKEND,
        "analysis_wrapper": SCRIPT,
        "plotter": PLOTTER,
        "frozen_base_analyzer": BASE_ANALYZER,
        "protocol": PROTOCOL,
    }


def statistical_contract() -> dict[str, Any]:
    return {
        "status": "approximate_unvalidated_single_seed",
        "freeze_timing": (
            "design/dry/ROOT0 audit frozen before RAT; analysis method/source and V2 "
            "preflight frozen after RAT start but before any analysis physics-branch read"
        ),
        "estimand": (
            "truth-contained center mono-electron integer-PE RMS sigma_E/E, "
            "conditional on Lscale=1,R_eff=.57,GM1,a=0"
        ),
        "experimental_data_used": False,
        "measured_points": 0,
        "nodes": 12,
        "events_per_node": EVENTS_PER_POINT,
        "single_seed": True,
        "local_slope": "(mean_NPE(1.05E)-mean_NPE(.95E))/(.10E)",
        "truth_containment": (
            "finite scintEdep and abs(scintEdep-Ekin/1000)<=.001 MeV; "
            "zero-PE events retained"
        ),
        "primary": "population RMS at nominal energy divided by E times own local slope",
        "central68_diagnostic": {
            "definition": "type-7 half-width (q84-q16)/2 divided by E times own slope",
            "probabilities": [Q16, Q84],
        },
        "all_event_response": "diagnostic only; never substituted for truth-contained primary",
        "containment": "fraction plus exact two-sided Clopper-Pearson 95%; no pass threshold",
        "event_bootstrap": {
            "replicates": EVENT_BOOTSTRAP,
            "seed": EVENT_BOOTSTRAP_SEED,
            "independent_multinomial_histograms": 12,
            "required_successful": EVENT_BOOTSTRAP,
            "reported_interval": "type-7 q16/q84 propagation; not calibrated CI",
        },
        "response_transfer": {"a": 0.0, "gain": 1.0, "raw_a_propagation": False},
        "computability_gates": {
            "contained_events_per_node_minimum": 1000,
            "positive_own_slopes": True,
            "strict_branch_event_mcke_and_overshoot_accounting": True,
            "fresh_process_byte_replay": True,
        },
        "not_performed": [
            "seed homogeneity", "seed pooling", "seed closure", "systematic uncertainty",
            "containment-performance gate", "curvature gate", "Data comparison",
        ],
        "plot": (
            "four open truth-contained RMS markers, one solid eye-guide, "
            "event-bootstrap q16/q84 bars"
        ),
        "interpretation": (
            "approximate single-seed MC pilot only; not measured Data, not a final detector "
            "resolution, and not a rescue or relaxation of the prior strict L2/R=.56 failure"
        ),
    }


def immutable_assets(design: dict[str, Any]) -> set[Path]:
    assets = set(source_paths().values()) | {
        DESIGN, DRY_MANIFEST, PRE_RAT_AUDIT, PRIOR_STRICT_SUMMARY
    }
    assets.update(Path(path) for path in design["input_sha256"])
    for point in design["points"]:
        assets.update(Path(path) for path in point["artifact_sha256"])
    return {path.resolve() for path in assets}


def validate_dry_row(row: dict[str, Any], index: int, design: dict[str, Any]) -> None:
    point = design["points"][index]
    energy = ENERGIES_KEV[index]
    expected_output = RUN_DIR / point["id"] / "mono_e.root"
    expected_seed = BASE_SEED + POINT_SEED_SPACING * index
    require(row.get("point_index") == index, "dry point index differs")
    require(row.get("point") == point["id"], "dry point id differs")
    require(row.get("kinetic_energy_kev") == energy, "dry energy differs")
    require(row.get("events") == EVENTS_PER_POINT, "dry event count differs")
    require(row.get("jobs") == JOBS_PER_POINT, "dry jobs differ")
    require(row.get("seed") == expected_seed, "dry seed differs")
    require(row.get("seed_last_worker") == expected_seed + JOBS_PER_POINT - 1,
            "dry worker seed range differs")
    require(Path(row.get("output", "")).resolve() == expected_output.resolve(),
            "dry output differs")
    require(Path(row.get("macro", "")).resolve() == Path(point["macro"]).resolve(),
            "dry macro differs")
    require(Path(row.get("initializer", "")).resolve() == Path(point["initializer"]).resolve(),
            "dry initializer differs")
    require(Path(row.get("parameters_file", "")).resolve() == Path(point["parameters_file"]).resolve(),
            "dry parameter record differs")
    require(row.get("gdls_override") is None and row.get("status") == "dry_run",
            "dry override/status differs")


def rat_metadata_observation() -> dict[str, Any]:
    """Observe paths/status/sizes only; never open or hash an in-flight ROOT."""
    payload = load_json(RUN_MANIFEST)
    runs = payload.get("runs")
    require(isinstance(runs, list) and len(runs) == 12,
            "live RAT manifest must retain 12 rows")
    statuses: dict[str, int] = {}
    for row in runs:
        status = str(row.get("status", "missing"))
        statuses[status] = statuses.get(status, 0) + 1
    root_paths = sorted(RUN_DIR.rglob("*.root")) if RUN_DIR.exists() else []
    final_paths = [Path(row.get("output", "")).resolve() for row in runs]
    return {
        "observed_live_manifest_path": str(RUN_MANIFEST.resolve()),
        "observed_live_manifest_status": payload.get("status"),
        "observed_run_status_counts": statuses,
        "root_files_present": bool(root_paths),
        "all_root_path_count_metadata_only": len(root_paths),
        "declared_final_root_paths_present": sum(path.is_file() for path in final_paths),
        "partial_root_hashes_recorded": False,
        "physics_tree_or_branch_opened_by_analysis": False,
        "note": (
            "RAT generation had started before this V2 analysis preflight; only file "
            "paths/status/counts were observed. Partial worker/final ROOT bytes were "
            "not opened or hash-pinned."
        ),
    }


def validate_preflight_inputs() -> dict[str, Any]:
    require(sha256(DRIVER) == DRIVER_SHA256, "pilot driver hash changed")
    require(sha256(EXECUTOR) == EXECUTOR_SHA256, "consume-only executor hash changed")
    require(sha256(DESIGN) == DESIGN_SHA256, "pilot design hash changed")
    require(sha256(DRY_MANIFEST) == DRY_SHA256, "pilot dry manifest hash changed")
    require(sha256(PRE_RAT_AUDIT) == PRE_RAT_AUDIT_SHA256, "pre-RAT audit hash changed")
    require(sha256(PRIOR_STRICT_SUMMARY) == PRIOR_STRICT_SUMMARY_SHA256,
            "prior strict-failure summary hash changed")
    driver = load_module(DRIVER, "approx_l1_r057_driver_contract")
    try:
        design = driver.verify_design(DESIGN)
    except Exception as error:
        raise ContractError(f"schema-v4 pilot design validation failed: {error}") from error
    require(design.get("events_per_point_contract") == EVENTS_PER_POINT,
            "design event count differs")
    require(design.get("jobs_per_point_contract") == JOBS_PER_POINT,
            "design jobs differ")
    require(design.get("base_seed_contract") == BASE_SEED, "design seed differs")
    require(design.get("kinetic_energies_kev") == list(ENERGIES_KEV),
            "design energies differ")
    require(design.get("nominal_energies_mev") == list(NOMINAL_ENERGIES_MEV),
            "design nominal energies differ")
    require(design.get("bracket_factors") == [0.95, 1.0, 1.05],
            "design brackets differ")
    require(design.get("r_eff_flat_wet_dry") == 0.57, "design R differs")
    require(design.get("gdls_attenuation_scale") == 1.0, "design Lscale differs")
    require(design.get("gdls_override") is None, "design override appeared")
    require(design.get("gdls_full_record_override_loaded") is False,
            "design full-record override loaded")
    require(design.get("pmt_efficiency_corr_id0_id1") == EXPECTED_PMT,
            "design PMT pair differs")
    require(design.get("response_transfer") == {"r_extra_a": 0.0, "gain": 1.0},
            "design response transfer differs")
    for point in design["points"]:
        optics = point["optical_parameters"]
        require(optics.get("light_yield_ph_per_mev") == 8000.0,
                "point light yield differs")
        require(optics.get("gdls_attenuation_scale") == 1.0,
                "point Lscale differs")
        require(optics.get("gdls_force_full_record_override") is False,
                "point override force differs")
        require(optics.get("ptfe_wet_flat_reflectivity") == 0.57 and
                optics.get("ptfe_dry_flat_reflectivity") == 0.57,
                "point wet/dry R differs")
        require(optics.get("pmt0_efficiency_corr") == EXPECTED_PMT[0] and
                optics.get("pmt1_efficiency_corr") == EXPECTED_PMT[1],
                "point PMT pair differs")
    dry = load_json(DRY_MANIFEST)
    require(dry.get("schema_version") == 4, "dry schema differs")
    require(dry.get("study") == "approximate_pilot_fixed_center_high_energy_mono_e_resolution",
            "dry study differs")
    require(dry.get("status") == "dry_run_HOLD_pending_independent_QA",
            "dry status differs")
    require(dry.get("design_sha256") == DESIGN_SHA256, "dry design SHA differs")
    require(dry.get("events_per_point") == EVENTS_PER_POINT and
            dry.get("jobs_per_run") == JOBS_PER_POINT,
            "dry statistics differ")
    require(dry.get("base_seed") == BASE_SEED and
            dry.get("point_seed_spacing") == POINT_SEED_SPACING,
            "dry seed contract differs")
    require(dry.get("r_eff_flat_wet_dry") == 0.57 and
            dry.get("gdls_attenuation_scale") == 1.0 and
            dry.get("gdls_override") is None,
            "dry optical header differs")
    require(dry.get("pmt_efficiency_corr_id0_id1") == EXPECTED_PMT,
            "dry PMT pair differs")
    require(dry.get("response_transfer") == {"r_extra_a": 0.0, "gain": 1.0},
            "dry response transfer differs")
    runs = dry.get("runs")
    require(isinstance(runs, list) and len(runs) == 12, "dry must contain 12 runs")
    for index, row in enumerate(runs):
        validate_dry_row(row, index, design)
    require(len({seed for row in runs for seed in
                 range(row["seed"], row["seed_last_worker"] + 1)}) == 288,
            "dry worker seeds overlap")
    require(len({Path(row["output"]).resolve() for row in runs}) == 12,
            "dry output paths overlap")
    require(RUN_MANIFEST.is_file(), "live RAT manifest is missing")
    prior = load_json(PRIOR_STRICT_SUMMARY)
    require(prior.get("global_pool_eligibility", {}).get("pass") is False,
            "prior strict artifact is not the frozen failed result")
    assets = immutable_assets(design)
    snapshot = {str(path): record(path) for path in sorted(assets)}
    return {
        "source_hashes": {label: record(path) for label, path in source_paths().items()},
        "design": record(DESIGN),
        "dry_manifest": record(DRY_MANIFEST),
        "pre_rat_audit": record(PRE_RAT_AUDIT),
        "immutable_input_snapshot": snapshot,
        "worker_seeds_unique": 288,
        "output_paths_unique": 12,
    }


def command_preflight(_: argparse.Namespace) -> None:
    require(not PREFLIGHT.exists(), f"one-time preflight exists: {PREFLIGHT}")
    require(not SUPERSEDED_UNCREATED_PREFLIGHT.exists(),
            "superseded ROOT0 analysis preflight unexpectedly exists")
    require(not OUTPUT_DIR.exists(), f"analysis output exists: {OUTPUT_DIR}")
    before = validate_preflight_inputs()
    rat_observation = rat_metadata_observation()
    payload = {
        "schema_version": 2,
        "study": "approximate_l1_r057_high_energy_analysis_preflight",
        "status": "green_analysis_contract_frozen_before_physics_inspection_after_rat_start",
        "physics_tree_or_branch_opened": False,
        "analysis_output_absent": True,
        "analysis_output": str(OUTPUT_DIR.resolve()),
        "approved_run_dir": str(RUN_DIR.resolve()),
        "pre_rat_root0_evidence": {
            **record(PRE_RAT_AUDIT),
            "recorded_root_file_count": 0,
            "dry_manifest_sha256": DRY_SHA256,
        },
        "rat_state_at_analysis_freeze_metadata_only": rat_observation,
        "superseded_uncreated_root0_analysis_preflight": {
            "path": str(SUPERSEDED_UNCREATED_PREFLIGHT.resolve()),
            "exists": False,
            "reason": "RAT generation began before analysis source audit completed",
        },
        **before,
        "statistical_contract": statistical_contract(),
    }
    write_json(PREFLIGHT, payload)
    digest = sha256(PREFLIGHT)
    validate_preflight(PREFLIGHT, digest)
    after = validate_preflight_inputs()
    require(before == after, "preflight input race after write")
    require(not OUTPUT_DIR.exists(), "analysis output appeared during preflight")
    print(f"Approximate L1/R=.57 one-time preflight GREEN: {PREFLIGHT}")
    print(f"SHA256 {digest}")


def validate_preflight(path: Path, expected_sha: str) -> dict[str, Any]:
    require(path.resolve() == PREFLIGHT.resolve(), f"preflight path must be {PREFLIGHT}")
    require(len(expected_sha) == 64 and sha256(path) == expected_sha,
            "preflight SHA mismatch")
    payload = load_json(path)
    require(payload.get("schema_version") == 2, "preflight schema differs")
    require(payload.get("status") ==
            "green_analysis_contract_frozen_before_physics_inspection_after_rat_start",
            "preflight status differs")
    require(payload.get("physics_tree_or_branch_opened") is False,
            "preflight does not certify unopened physics branches")
    root0 = payload.get("pre_rat_root0_evidence", {})
    require(root0.get("sha256") == PRE_RAT_AUDIT_SHA256 and
            root0.get("recorded_root_file_count") == 0 and
            root0.get("dry_manifest_sha256") == DRY_SHA256,
            "preflight pre-RAT ROOT0 evidence differs")
    observation = payload.get("rat_state_at_analysis_freeze_metadata_only", {})
    require(observation.get("partial_root_hashes_recorded") is False and
            observation.get("physics_tree_or_branch_opened_by_analysis") is False,
            "preflight in-flight RAT observation semantics differ")
    superseded = payload.get("superseded_uncreated_root0_analysis_preflight", {})
    require(superseded.get("exists") is False and
            Path(superseded.get("path", "")).resolve() ==
            SUPERSEDED_UNCREATED_PREFLIGHT.resolve() and
            not SUPERSEDED_UNCREATED_PREFLIGHT.exists(),
            "superseded preflight provenance differs")
    require(payload.get("analysis_output_absent") is True and
            Path(payload.get("analysis_output", "")).resolve() == OUTPUT_DIR.resolve(),
            "preflight output contract differs")
    require(payload.get("statistical_contract") == statistical_contract(),
            "preflight statistical contract differs")
    require(payload.get("design") == record(DESIGN), "preflight design differs")
    require(payload.get("dry_manifest") == record(DRY_MANIFEST),
            "preflight dry manifest differs")
    require(payload.get("pre_rat_audit") == record(PRE_RAT_AUDIT),
            "preflight audit differs")
    require(payload.get("source_hashes") ==
            {label: record(source) for label, source in source_paths().items()},
            "preflight source hashes differ")
    for raw_path, expected in payload.get("immutable_input_snapshot", {}).items():
        require(record(Path(raw_path)) == expected, f"preflight input changed: {raw_path}")
    return payload


def compile_cpp(source: Path, output: Path) -> dict[str, Any]:
    compiler = shutil.which(os.environ.get("CXX", "g++"))
    root_config = shutil.which("root-config")
    require(compiler is not None and root_config is not None,
            "g++/root-config unavailable; source simulation/env.sh")
    cflags = subprocess.check_output([root_config, "--cflags"], text=True).split()
    libs = subprocess.check_output([root_config, "--libs"], text=True).split()
    command = [compiler, "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror",
               "-pedantic", *cflags, str(source), "-o", str(output), *libs]
    subprocess.run(command, check=True)
    return {
        "command": command,
        "binary_sha256": sha256(output),
        "compiler": subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
        "root_version": subprocess.check_output([root_config, "--version"], text=True).strip(),
    }


def read_tsv(path: Path) -> list[dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream, delimiter="\t"))
    except OSError as error:
        raise ContractError(f"cannot read TSV {path}: {error}") from error


def finite(row: dict[str, str], key: str) -> float:
    try:
        value = float(row[key])
    except (KeyError, ValueError) as error:
        raise ContractError(f"invalid numeric TSV field {key}") from error
    require(math.isfinite(value), f"non-finite TSV field {key}")
    return value


def optional_finite(row: dict[str, str], key: str) -> float | None:
    require(key in row, f"missing TSV field {key}")
    return None if row[key] == "null" else finite(row, key)


def integer(row: dict[str, str], key: str) -> int:
    try:
        text = row[key]
        value = int(text)
    except (KeyError, ValueError) as error:
        raise ContractError(f"invalid integer TSV field {key}") from error
    require(str(value) == text, f"non-canonical integer TSV field {key}")
    return value


def type7(values: Sequence[float], probability: float) -> float:
    require(values and 0.0 <= probability <= 1.0, "invalid type-7 request")
    ordered = sorted(float(value) for value in values)
    require(all(math.isfinite(value) for value in ordered), "non-finite bootstrap value")
    position = probability * (len(ordered) - 1)
    low = math.floor(position)
    high = math.ceil(position)
    fraction = position - low
    return ordered[low] + fraction * (ordered[high] - ordered[low])


def logsumexp(values: list[float]) -> float:
    maximum = max(values)
    return maximum + math.log(sum(math.exp(value - maximum) for value in values))


def binomial_range_probability(n: int, p: float, low: int, high: int) -> float:
    if low > high:
        return 0.0
    if p <= 0.0:
        return 1.0 if low <= 0 <= high else 0.0
    if p >= 1.0:
        return 1.0 if low <= n <= high else 0.0
    logs = [
        math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
        + k * math.log(p) + (n - k) * math.log1p(-p)
        for k in range(low, high + 1)
    ]
    return math.exp(logsumexp(logs))


def clopper_pearson(k: int, n: int) -> list[float]:
    require(0 <= k <= n and n > 0, "invalid CP inputs")
    tail = 0.025
    if k == 0:
        lower = 0.0
    else:
        lo, hi = 0.0, 1.0
        for _ in range(100):
            mid = (lo + hi) / 2
            if binomial_range_probability(n, mid, k, n) < tail:
                lo = mid
            else:
                hi = mid
        lower = (lo + hi) / 2
    if k == n:
        upper = 1.0
    else:
        lo, hi = 0.0, 1.0
        for _ in range(100):
            mid = (lo + hi) / 2
            if binomial_range_probability(n, mid, 0, k) > tail:
                lo = mid
            else:
                hi = mid
        upper = (lo + hi) / 2
    return [lower, upper]


def validate_backend(stage: Path) -> dict[str, Any]:
    samples_raw = read_tsv(stage / "backend_samples.tsv")
    nominal_raw = read_tsv(stage / "backend_nominal.tsv")
    bootstrap_raw = read_tsv(stage / "event_bootstrap_1000.tsv")
    status = load_json(stage / "backend_status.json")
    require(status == {
        "schema_version": 1,
        "estimand": "approximate_unvalidated_single_seed",
        "selection": "finite scintEdep and abs(scintEdep - Ekin/1000) <= 0.001 MeV",
        "zero_pe_retained": True,
        "population_rms": True,
        "response_transfer_a": 0.0,
        "central68_type7_probabilities": [Q16, Q84],
        "event_bootstrap_requested": EVENT_BOOTSTRAP,
        "event_bootstrap_seed": EVENT_BOOTSTRAP_SEED,
        "event_bootstrap_successful": EVENT_BOOTSTRAP,
    }, "backend status differs from exact pilot contract")

    require(len(samples_raw) == 12, "sample TSV must contain 12 rows")
    samples: list[dict[str, Any]] = []
    seen_samples: set[tuple[float, str]] = set()
    zero_fields = (
        "nonfinite_edep", "nonfinite_mcke", "mcke_mismatch", "negative_npe",
        "malformed_vector", "sum_mismatch", "unknown_pmt",
        "deficit_below_minus1kev",
    )
    for row in samples_raw:
        nominal = finite(row, "nominal_energy_mev")
        role = row.get("role", "")
        kinetic = finite(row, "kinetic_energy_mev")
        key = (nominal, role)
        require(nominal in NOMINAL_ENERGIES_MEV and role in ROLES and
                kinetic == nominal * ROLE_FACTOR[role] and key not in seen_samples,
                "sample TSV universe differs")
        seen_samples.add(key)
        total = integer(row, "total")
        contained = integer(row, "contained")
        excluded = integer(row, "excluded")
        fraction = finite(row, "containment_fraction")
        require(total == EVENTS_PER_POINT and contained >= 1000 and excluded >= 0 and
                contained + excluded == total,
                "sample count/computability contract failed")
        require(fraction == contained / total, "containment fraction differs")
        require(integer(row, "event_accounting_pass") == 1 and
                all(integer(row, field) == 0 for field in zero_fields),
                "strict branch/event/mcke/overshoot QA failed")
        deficit_keys = (
            "excluded_deficit_mean_kev", "excluded_deficit_min_kev",
            "excluded_deficit_q50_kev", "excluded_deficit_q90_kev",
            "excluded_deficit_q99_kev", "excluded_deficit_max_kev",
        )
        deficits = {field: optional_finite(row, field) for field in deficit_keys}
        excluded_mean = optional_finite(row, "excluded_mean_npe")
        excluded_rms = optional_finite(row, "excluded_rms_npe")
        if excluded == 0:
            require(all(value is None for value in deficits.values()) and
                    excluded_mean is None and excluded_rms is None,
                    "empty excluded sample has diagnostics")
        else:
            require(all(value is not None for value in deficits.values()) and
                    excluded_mean is not None and excluded_rms is not None,
                    "nonempty excluded sample lacks diagnostics")
        for field in ("all_mean_npe", "all_rms_npe", "contained_mean_npe",
                      "contained_rms_npe"):
            require(finite(row, field) >= 0.0, f"negative response diagnostic {field}")
        samples.append({
            "nominal_energy_mev": nominal,
            "role": role,
            "kinetic_energy_mev": kinetic,
            "total": total,
            "contained": contained,
            "excluded": excluded,
            "containment_fraction": fraction,
            "containment_clopper_pearson_exact_95": clopper_pearson(contained, total),
            "excluded_deficit_kev": deficits if excluded else None,
            "all_mean_npe": finite(row, "all_mean_npe"),
            "all_rms_npe": finite(row, "all_rms_npe"),
            "contained_mean_npe": finite(row, "contained_mean_npe"),
            "contained_rms_npe": finite(row, "contained_rms_npe"),
            "excluded_mean_npe": excluded_mean,
            "excluded_rms_npe": excluded_rms,
            "strict_qa_pass": True,
        })
    require(seen_samples == {(energy, role) for energy in NOMINAL_ENERGIES_MEV
                             for role in ROLES},
            "sample Cartesian product incomplete")

    require(len(nominal_raw) == 8, "nominal TSV must contain eight rows")
    nominal: dict[tuple[str, float], dict[str, float]] = {}
    for row in nominal_raw:
        kind = row.get("kind", "")
        replicate = integer(row, "replicate")
        energy = finite(row, "nominal_energy_mev")
        key = (kind, energy)
        require(kind in ("truth_contained", "all_event_diagnostic") and
                replicate == -1 and energy in NOMINAL_ENERGIES_MEV and key not in nominal,
                "nominal TSV universe differs")
        values = {
            "slope_npe_per_mev": finite(row, "slope_npe_per_mev"),
            "signed_curvature_ratio": finite(row, "signed_curvature_ratio"),
            "rms_sigma_e_over_e": finite(row, "sigma_e_over_e_rms"),
            "central68_sigma_e_over_e": finite(row, "sigma_e_over_e_central68"),
        }
        require(values["slope_npe_per_mev"] > 0.0 and
                values["rms_sigma_e_over_e"] >= 0.0 and
                values["central68_sigma_e_over_e"] >= 0.0,
                "nominal metric is not computable")
        nominal[key] = values
    require(set(nominal) == {(kind, energy)
                             for kind in ("truth_contained", "all_event_diagnostic")
                             for energy in NOMINAL_ENERGIES_MEV},
            "nominal Cartesian product incomplete")

    require(len(bootstrap_raw) == EVENT_BOOTSTRAP * 4,
            "bootstrap TSV row count differs")
    bootstrap: dict[tuple[int, float], dict[str, float]] = {}
    for row in bootstrap_raw:
        require(row.get("kind") == "truth_contained", "bootstrap kind differs")
        replicate = integer(row, "replicate")
        energy = finite(row, "nominal_energy_mev")
        key = (replicate, energy)
        require(0 <= replicate < EVENT_BOOTSTRAP and
                energy in NOMINAL_ENERGIES_MEV and key not in bootstrap,
                "bootstrap row universe differs")
        values = {
            "slope": finite(row, "slope_npe_per_mev"),
            "curvature": finite(row, "signed_curvature_ratio"),
            "rms": finite(row, "sigma_e_over_e_rms"),
            "central68": finite(row, "sigma_e_over_e_central68"),
        }
        require(values["slope"] > 0.0 and values["rms"] >= 0.0 and
                values["central68"] >= 0.0,
                "bootstrap metric is not computable")
        bootstrap[key] = values
    require(set(bootstrap) == {(replicate, energy)
                               for replicate in range(EVENT_BOOTSTRAP)
                               for energy in NOMINAL_ENERGIES_MEV},
            "bootstrap Cartesian product incomplete")

    primary: list[dict[str, Any]] = []
    all_event: list[dict[str, Any]] = []
    for energy in NOMINAL_ENERGIES_MEV:
        values_rms = [bootstrap[(replicate, energy)]["rms"]
                      for replicate in range(EVENT_BOOTSTRAP)]
        values_c68 = [bootstrap[(replicate, energy)]["central68"]
                      for replicate in range(EVENT_BOOTSTRAP)]
        values_slope = [bootstrap[(replicate, energy)]["slope"]
                        for replicate in range(EVENT_BOOTSTRAP)]
        values_curvature = [bootstrap[(replicate, energy)]["curvature"]
                            for replicate in range(EVENT_BOOTSTRAP)]
        point = dict(nominal[("truth_contained", energy)])
        point.update({
            "energy_mev": energy,
            "event_bootstrap_68": {
                "rms_sigma_e_over_e": [type7(values_rms, Q16), type7(values_rms, Q84)],
                "central68_sigma_e_over_e": [type7(values_c68, Q16), type7(values_c68, Q84)],
                "slope_npe_per_mev": [type7(values_slope, Q16), type7(values_slope, Q84)],
                "signed_curvature_ratio": [type7(values_curvature, Q16),
                                             type7(values_curvature, Q84)],
            },
            "event_bootstrap_sample_sd": {
                "rms_sigma_e_over_e": statistics.stdev(values_rms),
                "central68_sigma_e_over_e": statistics.stdev(values_c68),
            },
        })
        primary.append(point)
        all_point = dict(nominal[("all_event_diagnostic", energy)])
        all_point["energy_mev"] = energy
        all_event.append(all_point)
    return {
        "samples": samples,
        "primary_truth_contained": primary,
        "all_event_response_diagnostic": all_event,
        "quality_gates": {
            "all_12_exact_5000_events": True,
            "all_12_contained_at_least_1000": True,
            "all_branch_event_mcke_overshoot_accounting_zero_failures": True,
            "all_truth_contained_and_all_event_slopes_positive": True,
            "event_bootstrap_exactly_1000_of_1000_finite": True,
        },
    }


def write_specs(path: Path, runs: list[dict[str, Any]]) -> None:
    lines = ["# nominal_energy_kev\trole\tkinetic_energy_kev\troot\texpected_entries"]
    for index, row in enumerate(runs):
        nominal = NOMINAL_ENERGIES_MEV[index // 3] * 1000.0
        role = ROLES[index % 3]
        lines.append(
            f"{nominal:.17g}\t{role}\t{float(row['kinetic_energy_kev']):.17g}\t"
            f"{Path(row['output']).resolve()}\t{EVENTS_PER_POINT}"
        )
    write_text(path, "\n".join(lines) + "\n")


def backend_command(binary: Path, specs: Path, directory: Path) -> list[str]:
    directory.mkdir(parents=True, exist_ok=True)
    return [
        str(binary), "--specs", str(specs),
        "--samples-out", str(directory / "backend_samples.tsv"),
        "--nominal-out", str(directory / "backend_nominal.tsv"),
        "--bootstrap-out", str(directory / "event_bootstrap_1000.tsv"),
        "--status-out", str(directory / "backend_status.json"),
    ]


def write_curve_csv(path: Path, primary: list[dict[str, Any]]) -> None:
    lines = [
        "# experimental_data_used=false",
        "# status=approximate_unvalidated_single_seed",
        "# benchmark=Lscale=1,R_eff=0.57,GM1,x=0,a=0",
        "# selection=truth-contained abs(scintEdep-Ekin/1000)<=0.001MeV",
        "# uncertainty=event-multinomial-bootstrap type7 q16/q84 only",
        "energy_mev,rms_sigma_e_over_e,event68_low,event68_high",
    ]
    for row in primary:
        low, high = row["event_bootstrap_68"]["rms_sigma_e_over_e"]
        lines.append(
            f"{row['energy_mev']:.17g},{row['rms_sigma_e_over_e']:.17g},"
            f"{low:.17g},{high:.17g}"
        )
    write_text(path, "\n".join(lines) + "\n")


def verified_complete_runs() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    design = load_json(DESIGN)
    dry = load_json(DRY_MANIFEST)
    final = load_json(RUN_MANIFEST)
    executor_record = final.get("execution_driver", {})
    require(Path(executor_record.get("path", "")).resolve() == EXECUTOR.resolve() and
            executor_record.get("sha256") == EXECUTOR_SHA256 and
            sha256(EXECUTOR) == EXECUTOR_SHA256,
            "final manifest consume-only executor lock differs")
    require(final.get("approved_dry_manifest") == {
                "path": str(DRY_MANIFEST.resolve()), "sha256": DRY_SHA256},
            "final manifest dry approval lock differs")
    require(final.get("pre_rat_audit") == {
                "path": str(PRE_RAT_AUDIT.resolve()), "sha256": PRE_RAT_AUDIT_SHA256},
            "final manifest pre-RAT audit lock differs")
    for key in (
        "schema_version", "study", "design", "design_sha256", "events_per_point",
        "jobs_per_run", "base_seed", "point_seed_spacing", "r_eff_flat_wet_dry",
        "gdls_attenuation_scale", "gdls_override", "pmt_efficiency_corr_id0_id1",
        "response_transfer",
    ):
        require(final.get(key) == dry.get(key), f"final manifest header differs: {key}")
    rows = final.get("runs")
    require(isinstance(rows, list) and len(rows) == 12, "final manifest must have 12 runs")
    dry_rows = dry["runs"]
    hashes: set[str] = set()
    mono = load_module(STUDY_DIR / "mono_e_study.py", "approx_runtime_validator")
    for index, (row, expected) in enumerate(zip(rows, dry_rows)):
        for key, value in expected.items():
            if key == "status":
                continue
            require(row.get(key) == value, f"final run row differs at {index}:{key}")
        require(row.get("status") == "complete", f"run {index} is incomplete")
        output = Path(row["output"]).resolve()
        digest = sha256(output)
        require(row.get("output_sha256") == digest, f"run {index} output SHA differs")
        valid, reason = mono.validate_run_artifacts(row, DESIGN)
        require(valid, f"strict RAT artifact validation failed at row {index}: {reason}")
        for sidecar in (output.with_suffix(".validation.json"),
                        output.with_suffix(".manifest.json")):
            require(sidecar.is_file() and sidecar.stat().st_size > 0,
                    f"missing strict RAT sidecar: {sidecar}")
        hashes.add(digest)
    require(len(hashes) == 12, "ROOT output hashes are not unique")
    require(len(list(RUN_DIR.rglob("*.root"))) == 12, "run directory ROOT count differs")
    return final, rows


def runtime_snapshot(final: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    design = load_json(DESIGN)
    assets = immutable_assets(design) | {PREFLIGHT.resolve(), RUN_MANIFEST.resolve()}
    for row in rows:
        output = Path(row["output"]).resolve()
        assets.update({output, output.with_suffix(".validation.json"),
                       output.with_suffix(".manifest.json")})
    return {str(path): record(path) for path in sorted(assets)}


def png_dimensions(path: Path) -> list[int]:
    data = path.read_bytes()[:24]
    require(len(data) == 24 and data[:8] == b"\x89PNG\r\n\x1a\n",
            "invalid PNG signature")
    width, height = struct.unpack(">II", data[16:24])
    return [width, height]


def command_run(arguments: argparse.Namespace) -> None:
    require(not OUTPUT_DIR.exists(), f"versioned output exists; never overwrite: {OUTPUT_DIR}")
    preflight_sha = arguments.preflight_sha256
    preflight = validate_preflight(Path(arguments.preflight), preflight_sha)
    final_manifest, runs = verified_complete_runs()
    initial_snapshot = runtime_snapshot(final_manifest, runs)
    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.staging.",
                                  dir=OUTPUT_DIR.parent))
    try:
        analyzer_binary = stage / "analyze_approx_l1_r057_high_energy"
        plot_binary = stage / "plot_approx_l1_r057_high_energy"
        analyzer_build = compile_cpp(BACKEND, analyzer_binary)
        plot_build = compile_cpp(PLOTTER, plot_binary)
        subprocess.run([str(analyzer_binary), "--self-test"], check=True)
        specs = stage / "input_specs.tsv"
        write_specs(specs, runs)
        main_command = backend_command(analyzer_binary, specs, stage)
        subprocess.run(main_command, check=True)
        replay_dir = stage / "fresh_process_replay"
        replay_command = backend_command(analyzer_binary, specs, replay_dir)
        subprocess.run(replay_command, check=True)
        replay_files = (
            "backend_samples.tsv", "backend_nominal.tsv",
            "event_bootstrap_1000.tsv", "backend_status.json",
        )
        for name in replay_files:
            require((stage / name).read_bytes() == (replay_dir / name).read_bytes(),
                    f"fresh-process replay differs: {name}")
        evaluated = validate_backend(stage)
        replay_evaluated = validate_backend(replay_dir)
        require(evaluated == replay_evaluated, "fresh replay evaluated payload differs")
        curve_csv = stage / "APPROX_L1_R057_HIGH_ENERGY_RMS.csv"
        write_curve_csv(curve_csv, evaluated["primary_truth_contained"])
        png = stage / "APPROX_L1_R057_HIGH_ENERGY_RMS.png"
        pdf = stage / "APPROX_L1_R057_HIGH_ENERGY_RMS.pdf"
        plot_command = [str(plot_binary), "--csv", str(curve_csv),
                        "--png", str(png), "--pdf", str(pdf)]
        subprocess.run(plot_command, check=True)
        prior = load_json(PRIOR_STRICT_SUMMARY)
        summary = {
            "schema_version": 1,
            "study": "approximate_l1_r057_gm1_high_energy_center_resolution",
            "status": "complete_approximate_unvalidated_single_seed",
            "experimental_data_used": False,
            "measured_points": 0,
            "conditional_benchmark": {
                "x_mm": 0.0,
                "gdls_attenuation_scale": 1.0,
                "R_eff_wet_dry": 0.57,
                "PMT_efficiency_corr_id0_id1": EXPECTED_PMT,
                "light_yield_ph_per_mev": 8000.0,
                "GdLS_full_record_override": False,
                "a": 0.0,
                "gain": 1.0,
            },
            "statistical_contract": statistical_contract(),
            **evaluated,
            "fresh_process_byte_replay": {
                "pass": True,
                "files": {name: sha256(stage / name) for name in replay_files},
                "replay_files": {name: sha256(replay_dir / name) for name in replay_files},
            },
            "plot": {
                "curve": "truth-contained RMS only",
                "markers": "open circles",
                "line": "solid visual guide, not fit/interpolation",
                "error_bars": "event-bootstrap type-7 q16/q84 only",
                "png_dimensions_pixels": png_dimensions(png),
            },
            "prior_strict_l2_r056_reference": {
                "path": str(PRIOR_STRICT_SUMMARY),
                "sha256": PRIOR_STRICT_SUMMARY_SHA256,
                "status": prior["status"],
                "global_pool_eligible": False,
                "relation": (
                    "immutable, unrelated strict failure; this approximate L1/R=.57 "
                    "pilot is not a rescue, replacement, or threshold relaxation"
                ),
            },
            "interpretation": (
                "Approximate unvalidated single-seed conditional MC only; no Data, "
                "cross-seed closure, raw-a propagation, or systematic uncertainty."
            ),
        }
        summary_path = stage / "APPROX_L1_R057_HIGH_ENERGY_SUMMARY.json"
        write_json(summary_path, summary)
        readme = stage / "README.md"
        write_text(
            readme,
            "# Approximate L1/R=.57 high-energy center pilot\n\n"
            "This versioned artifact is a single-seed conditional MC diagnostic at "
            "x=0, Lscale=1, R_eff=.57, GM1 and a=0. The primary curve uses only "
            "events with `abs(scintEdep-Ekin)<=1 keV`, retains zero-PE events, and "
            "uses an own ±5% local slope at 1, 2, 4 and 8 MeV. Error bars are the "
            "type-7 q16/q84 propagation from 1000 event-multinomial replicates.\n\n"
            "It is approximate/unvalidated, is not measured Data or a final detector "
            "resolution, has no cross-seed/systematic uncertainty, and does not rescue "
            "or modify the prior strict L2/R=.56 failed artifact.\n"
        )
        final_snapshot = runtime_snapshot(final_manifest, runs)
        require(initial_snapshot == final_snapshot, "input/source/ROOT race during analysis")
        require(sha256(PREFLIGHT) == preflight_sha, "preflight changed during analysis")
        require(validate_preflight(PREFLIGHT, preflight_sha) == preflight,
                "preflight payload changed during analysis")
        inventory = {
            path.relative_to(stage).as_posix(): record(path)
            for path in sorted(stage.rglob("*")) if path.is_file()
        }
        provenance = {
            "schema_version": 1,
            "status": "artifact_integrity_pass",
            "preflight": {**record(PREFLIGHT), "verified_before_and_after": True},
            "source_hashes": preflight["source_hashes"],
            "input_snapshot_initial": initial_snapshot,
            "input_snapshot_final_equal": True,
            "run_manifest": record(RUN_MANIFEST),
            "root_files": [record(Path(row["output"])) for row in runs],
            "analyzer_build": analyzer_build,
            "plot_build": plot_build,
            "analysis_command": main_command,
            "fresh_process_replay_command": replay_command,
            "plot_command": plot_command,
            "fresh_process_byte_replay_pass": True,
            "artifact_inventory_before_provenance": inventory,
        }
        write_json(stage / "ANALYSIS_PROVENANCE.json", provenance)
        require(runtime_snapshot(final_manifest, runs) == initial_snapshot,
                "final provenance input race")
        require(sha256(PREFLIGHT) == preflight_sha, "final preflight race")
        require(not OUTPUT_DIR.exists(), "final output appeared during staging")
        stage.replace(OUTPUT_DIR)
    except Exception:
        if stage.exists():
            shutil.rmtree(stage)
        raise
    print(f"Approximate L1/R=.57 high-energy analysis complete: {OUTPUT_DIR}")
    print(f"Summary SHA256 {sha256(OUTPUT_DIR / 'APPROX_L1_R057_HIGH_ENERGY_SUMMARY.json')}")
    print(f"PNG SHA256 {sha256(OUTPUT_DIR / 'APPROX_L1_R057_HIGH_ENERGY_RMS.png')}")
    print(f"PDF SHA256 {sha256(OUTPUT_DIR / 'APPROX_L1_R057_HIGH_ENERGY_RMS.pdf')}")


SYNTHETIC_WRITER = r'''
#include <TFile.h>
#include <TTree.h>
#include <TRandom3.h>
#include <array>
#include <cmath>
#include <filesystem>
#include <string>
#include <vector>
int main(int argc, char **argv) {
    if (argc != 2) return 1;
    const std::array<int,12> energies = {950,1000,1050,1900,2000,2100,
                                         3800,4000,4200,7600,8000,8400};
    std::filesystem::create_directories(argv[1]);
    for (std::size_t index=0; index<energies.size(); ++index) {
        const int energy = energies[index];
        const std::string path = std::string(argv[1]) + "/" + std::to_string(energy) + ".root";
        TFile file(path.c_str(), "RECREATE");
        TTree tree("output", "output");
        int mcpecount=0; double mcke=0.0, scintEdep=0.0;
        std::vector<int> ids; std::vector<int> npes;
        tree.Branch("mcpecount", &mcpecount);
        tree.Branch("mcke", &mcke);
        tree.Branch("scintEdep", &scintEdep);
        tree.Branch("mcPMTID", &ids);
        tree.Branch("mcPMTNPE", &npes);
        TRandom3 random(2501 + static_cast<unsigned>(index));
        for (int event=0; event<5000; ++event) {
            mcke = energy/1000.0;
            scintEdep = mcke - (event%137==0 ? 0.05 : 0.0);
            mcpecount = static_cast<int>(random.PoissonD(0.20*energy));
            const int first = mcpecount*11/20;
            ids = {0,1}; npes = {first,mcpecount-first};
            tree.Fill();
        }
        tree.Write(); file.Close();
    }
    return 0;
}
'''


def command_self_test(_: argparse.Namespace) -> None:
    require(abs(clopper_pearson(0, 2)[1] - 0.841886116991581) < 2e-12,
            "Clopper-Pearson known-value regression failed")
    require(type7([0.0, 1.0, 2.0, 3.0], 0.5) == 1.5,
            "type-7 known-value regression failed")
    with tempfile.TemporaryDirectory(prefix="approx_l1_r057_selftest.") as raw:
        directory = Path(raw)
        analyzer = directory / "analyzer"
        plotter = directory / "plotter"
        compile_cpp(BACKEND, analyzer)
        compile_cpp(PLOTTER, plotter)
        subprocess.run([str(analyzer), "--self-test"], check=True)
        writer_source = directory / "synthetic_writer.cpp"
        writer_binary = directory / "synthetic_writer"
        write_text(writer_source, SYNTHETIC_WRITER)
        compile_cpp(writer_source, writer_binary)
        roots = directory / "roots"
        subprocess.run([str(writer_binary), str(roots)], check=True)
        fake_runs = [
            {"kinetic_energy_kev": energy,
             "output": str(roots / f"{int(energy)}.root")}
            for energy in ENERGIES_KEV
        ]
        specs = directory / "specs.tsv"
        write_specs(specs, fake_runs)
        first = directory / "first"
        second = directory / "second"
        subprocess.run(backend_command(analyzer, specs, first), check=True)
        subprocess.run(backend_command(analyzer, specs, second), check=True)
        for name in ("backend_samples.tsv", "backend_nominal.tsv",
                     "event_bootstrap_1000.tsv", "backend_status.json"):
            require((first / name).read_bytes() == (second / name).read_bytes(),
                    f"synthetic fresh replay failed: {name}")
        evaluated = validate_backend(first)
        require(all(evaluated["quality_gates"].values()),
                "synthetic computability gate failed")
        curve = directory / "curve.csv"
        png = directory / "curve.png"
        pdf = directory / "curve.pdf"
        write_curve_csv(curve, evaluated["primary_truth_contained"])
        subprocess.run([str(plotter), "--csv", str(curve),
                        "--png", str(png), "--pdf", str(pdf)], check=True)
        require(png_dimensions(png)[0] > 1000 and png_dimensions(png)[1] > 700,
                "synthetic plot dimensions too small")
        bad_status = dict(load_json(first / "backend_status.json"))
        bad_status["event_bootstrap_successful"] = 999
        write_json(first / "backend_status.json", bad_status)
        try:
            validate_backend(first)
        except ContractError:
            pass
        else:
            raise ContractError("bootstrap-count negative regression did not fail")
        write_json(first / "backend_status.json", load_json(second / "backend_status.json"))
        sample_lines = (first / "backend_samples.tsv").read_text(encoding="utf-8").splitlines()
        fields = sample_lines[1].split("\t")
        fields[4] = "999"
        fields[5] = str(EVENTS_PER_POINT - 999)
        sample_lines[1] = "\t".join(fields)
        write_text(first / "backend_samples.tsv", "\n".join(sample_lines) + "\n")
        try:
            validate_backend(first)
        except ContractError:
            pass
        else:
            raise ContractError("contained-count negative regression did not fail")
    print("run_approx_l1_r057_high_energy self-test PASS")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("self-test")
    subparsers.add_parser("preflight")
    run = subparsers.add_parser("run")
    run.add_argument("--preflight", required=True)
    run.add_argument("--preflight-sha256", required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        arguments = parse_args(argv)
        if arguments.command == "self-test":
            command_self_test(arguments)
        elif arguments.command == "preflight":
            command_preflight(arguments)
        else:
            command_run(arguments)
        return 0
    except (ContractError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
