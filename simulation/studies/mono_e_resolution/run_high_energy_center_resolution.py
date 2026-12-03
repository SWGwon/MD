#!/usr/bin/env python3
"""Frozen high-energy center truth-contained resolution analysis and plot.

The new 1, 2, 4, and 8 MeV samples are never opened before the one-time
zero-ROOT preflight is frozen.  Pooling is global across all four energies and
is allowed only when every prospectively declared homogeneity, closure, and
linearity gate passes.  This is a conditional MC prediction, not measured
detector Data or a finalized global energy resolution.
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
import subprocess
import sys
import tempfile
from typing import Any, Iterable, Sequence


SCRIPT = Path(__file__).resolve()
STUDY_DIR = SCRIPT.parent
PROJECT_ROOT = STUDY_DIR.parents[2]
DRIVER = STUDY_DIR / "high_energy_mono_e_study.py"
BACKEND = STUDY_DIR / "analyze_high_energy_center_resolution.cpp"
PLOTTER = STUDY_DIR / "plot_high_energy_center_resolution.cpp"
FROZEN_BASE_ANALYZER = STUDY_DIR / "analyze_mono_e_response.cpp"
DESIGN_DIR = (
    STUDY_DIR
    / "generated/conditional_l2_r056_gm1_high_energy_center_schema4_v2"
)
DESIGN = DESIGN_DIR / "design.json"
PREFLIGHT = DESIGN_DIR / "HIGH_ENERGY_CENTER_RESOLUTION_PREFLIGHT.json"
DRY_MANIFESTS = {
    "seed1": DESIGN_DIR / "dry_manifests/seed1_run_manifest.json",
    "seed2": DESIGN_DIR / "dry_manifests/seed2_run_manifest.json",
}
RUN_DIRS = {
    "seed1": PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260824_conditional_l2_r056_gm1_high_energy_center_20000evt_seed1",
    "seed2": PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260824_conditional_l2_r056_gm1_high_energy_center_20000evt_seed2",
}
BASE_SEEDS = {"seed1": 1_308_240_001, "seed2": 1_508_240_001}
RAW_A = (
    PROJECT_ROOT
    / "results/data_mc/template_fit/"
    "20260820_cs137_l2_pooled200k_common_w0_alpha0988_fixed_r056_bootstrap500_b26/"
    "bootstrap_r_extra_fixed_R_eff.txt"
)
RAW_A_SHA256 = "aaee5cd1d04b4420873906c623fbf84c7c0b25ecb1fb7adac55df6a9acac8a57"
DIAGNOSTIC_477 = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_truth_contained_abs1kev_energy/"
    "CONTAINED_ENERGY_RESOLUTION_SUMMARY.json"
)
DIAGNOSTIC_477_SHA256 = "44ef11a7bc389983681564f0cadec7e301a135319508f03fb2a6faf24b6e5199"
OUTPUT_DIR = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260824_conditional_l2_r056_gm1_high_energy_center_resolution_v1"
)

EXPECTED_ENERGIES_KEV = (
    950.0, 1000.0, 1050.0,
    1900.0, 2000.0, 2100.0,
    3800.0, 4000.0, 4200.0,
    7600.0, 8000.0, 8400.0,
)
NOMINAL_ENERGIES_MEV = (1.0, 2.0, 4.0, 8.0)
EXPECTED_PMT = [1.1545479515879176, 0.8661398590025138]
EVENTS_PER_POINT = 20_000
JOBS_PER_POINT = 24
EVENT_BOOTSTRAP_REPLICATES = 10_000
EVENT_BOOTSTRAP_SEED = 2_026_082_401
RAW_BOOTSTRAP_REPLICATES = 500
RAW_BOOTSTRAP_SEED = 2_026_082_402
EVENT_SUCCESS_MINIMUM = 9_990
Q16 = 0.15865525393145707
Q84 = 0.84134474606854293
BONFERRONI_LOW = 0.003125
BONFERRONI_HIGH = 0.996875
POOL_CURVATURE_ABS_QUANTILE = 0.9875
MAX_ABS_CURVATURE = 0.05
FISHER_FWER = 0.05
SENSITIVITY_A = 0.11


class ContractError(RuntimeError):
    pass


def sha256(path: Path) -> str:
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
    if spec is None or spec.loader is None:
        raise ContractError(f"cannot load module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source_paths() -> dict[str, Path]:
    return {
        "simulation_driver": DRIVER,
        "analysis_backend": BACKEND,
        "analysis_wrapper": SCRIPT,
        "plotter": PLOTTER,
        "frozen_base_analyzer": FROZEN_BASE_ANALYZER,
    }


def path_record(path: Path) -> dict[str, Any]:
    path = path.resolve()
    if not path.is_file():
        raise ContractError(f"missing frozen input: {path}")
    return {"path": str(path), "sha256": sha256(path)}


def raw_a_draws() -> list[float]:
    if sha256(RAW_A) != RAW_A_SHA256:
        raise ContractError("raw fixed-R a500 artifact hash changed")
    values: list[float] = []
    for line in RAW_A.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        value = float(line)
        if not math.isfinite(value) or value < 0.0:
            raise ContractError("raw-a file contains invalid value")
        values.append(value)
    if len(values) != RAW_BOOTSTRAP_REPLICATES:
        raise ContractError("raw-a file must contain exactly 500 ordered draws")
    return values


def count_roots() -> dict[str, int]:
    return {
        seed: len(list(path.glob("**/*.root"))) if path.exists() else 0
        for seed, path in RUN_DIRS.items()
    }


def validate_dry_manifest(
    seed: str, payload: dict[str, Any], driver: Any | None = None,
    design: dict[str, Any] | None = None,
) -> None:
    if driver is None:
        driver = load_module(DRIVER, f"high_energy_driver_dry_{seed}")
    if design is None:
        design = load_json(DESIGN)
    expected_base = BASE_SEEDS[seed]
    runs = payload.get("runs")
    if not (
        payload.get("schema_version") == 4
        and payload.get("study") == "fixed_center_high_energy_mono_e_resolution"
        and payload.get("events_per_point") == EVENTS_PER_POINT
        and payload.get("jobs_per_run") == JOBS_PER_POINT
        and payload.get("base_seed") == expected_base
        and payload.get("point_seed_spacing") == 100_000
        and payload.get("r_eff_flat_wet_dry") == 0.56
        and payload.get("gdls_attenuation_scale") == 2.0
        and payload.get("gdls_force_full_record_override") is False
        and payload.get("gdls_full_record_override_loaded") is True
        and payload.get("pmt_efficiency_corr_id0_id1") == EXPECTED_PMT
        and Path(payload.get("design", "")).resolve() == DESIGN.resolve()
        and payload.get("design_sha256") == sha256(DESIGN)
        and payload.get("production_preflight_required") is True
        and isinstance(runs, list)
        and len(runs) == 12
    ):
        raise ContractError(f"{seed} dry manifest header differs")
    expected_specs = driver.build_run_specs(design, RUN_DIRS[seed].resolve(), expected_base)
    if len(expected_specs) != 12:
        raise ContractError(f"{seed} canonical dry spec count differs")
    for index, (row, expected, energy) in enumerate(
        zip(runs, expected_specs, EXPECTED_ENERGIES_KEV)
    ):
        expected_seed = expected_base + 100_000 * index
        expected_output = RUN_DIRS[seed] / row.get("point", "") / "mono_e.root"
        if not (
            row.get("point_index") == index
            and row.get("kinetic_energy_kev") == energy
            and row.get("events") == EVENTS_PER_POINT
            and row.get("jobs") == JOBS_PER_POINT
            and row.get("seed") == expected_seed
            and row.get("seed_last_worker") == expected_seed + JOBS_PER_POINT - 1
            and Path(row.get("output", "")).resolve() == expected_output.resolve()
            and row.get("status") == "dry_run"
            and all(
                row.get(key) == value
                for key, value in expected.items()
                if key != "status"
            )
        ):
            raise ContractError(f"{seed} dry manifest row {index} differs")


def audit_global_seed_and_output_contract(
    dry_payloads: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    candidate_seeds: set[int] = set()
    outputs: set[Path] = set()
    for seed in ("seed1", "seed2"):
        for row in dry_payloads[seed]["runs"]:
            worker_range = set(range(int(row["seed"]), int(row["seed_last_worker"]) + 1))
            if candidate_seeds & worker_range:
                raise ContractError("new high-energy dry worker seeds overlap")
            candidate_seeds |= worker_range
            output = Path(row["output"]).resolve()
            if output in outputs:
                raise ContractError("new high-energy dry output path is duplicated")
            outputs.add(output)
    if len(candidate_seeds) != 576 or len(outputs) != 24:
        raise ContractError("new high-energy dry global counts differ")
    collisions: list[dict[str, Any]] = []
    scanned = 0
    for manifest_path in (PROJECT_ROOT / "results/simulation").rglob("run_manifest.json"):
        if manifest_path.resolve() in {
            (RUN_DIRS["seed1"] / "run_manifest.json").resolve(),
            (RUN_DIRS["seed2"] / "run_manifest.json").resolve(),
        }:
            continue
        try:
            payload = load_json(manifest_path)
        except ContractError:
            continue
        rows = payload.get("runs")
        if not isinstance(rows, list) or not rows:
            continue
        # Superseded or preparation-only dry manifests did not consume seeds.
        if all(row.get("status") == "dry_run" for row in rows if isinstance(row, dict)):
            continue
        scanned += 1
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                low = int(row["seed"])
                high = int(row.get("seed_last_worker", low))
            except (KeyError, TypeError, ValueError):
                continue
            overlap = candidate_seeds.intersection(range(low, high + 1))
            if overlap:
                collisions.append(
                    {
                        "manifest": str(manifest_path),
                        "range": [low, high],
                        "first_overlap": min(overlap),
                    }
                )
    if collisions:
        raise ContractError(f"new high-energy seed collision(s): {collisions[:3]}")
    return {
        "worker_seeds_unique": 576,
        "output_paths_unique": 24,
        "other_nondry_run_manifests_scanned": scanned,
        "global_collisions": 0,
    }


def statistical_contract() -> dict[str, Any]:
    return {
        "estimand": (
            "truth-contained abs(Edep-Ekin)<=1keV center-only mono-electron MC "
            "resolution conditional on Lscale=2,R_eff=0.56,GM1"
        ),
        "experimental_data_used": False,
        "measured_points": 0,
        "new_nominal_energies_mev": list(NOMINAL_ENERGIES_MEV),
        "local_slope_brackets": "fixed nominal +/-5%",
        "population_rms": True,
        "central68": {
            "type7_probabilities": [Q16, Q84],
            "definition": "half width of q84-q16 divided by E times local slope",
        },
        "event_bootstrap": {
            "replicates": EVENT_BOOTSTRAP_REPLICATES,
            "seed": EVENT_BOOTSTRAP_SEED,
            "independent_histograms": 24,
            "pooling": "seed1+seed2 resampled histograms summed binwise",
            "minimum_successful": EVENT_SUCCESS_MINIMUM,
            "reported_interval": "type7 q16/q84 68% propagation; not calibrated CI",
        },
        "raw_a_plus_mc": {
            "replicates": RAW_BOOTSTRAP_REPLICATES,
            "seed": RAW_BOOTSTRAP_SEED,
            "draw_order": "each frozen fixed-R raw a draw exactly once in file order",
            "required_successful": RAW_BOOTSTRAP_REPLICATES,
            "reported_interval": "type7 q2.5/q97.5 propagation; not calibrated CI",
            "fresh_process_byte_replay_required": True,
        },
        "containment_homogeneity": {
            "coordinates": 12,
            "fisher": "exact conditional hypergeometric probability-ordering, P<=Pobs*(1+1e-12)",
            "multiple_testing": "Holm step-down FWER 0.05, stable coordinate order",
            "also_requires": "unpooled plug-in 3SE difference bound",
            "no_absolute_efficiency_threshold": True,
        },
        "slope_curvature_homogeneity": {
            "family_size": 8,
            "statistics": ["ln(S2/S1) at four energies", "c2-c1 at four energies"],
            "central_bonferroni_interval": [BONFERRONI_LOW, BONFERRONI_HIGH],
            "requires_zero_contained": True,
        },
        "resolution_closure": {
            "rows": 8,
            "metrics": ["RMS sigmaE/E", "central68 sigmaE/E"],
            "criterion": "abs(r2-r1)/r1 <= max(1%,2*hypot(SE1,SE2)/r1)",
        },
        "pool_linearity": {
            "all_four_point_abs_signed_curvature_max": MAX_ABS_CURVATURE,
            "all_four_event_bootstrap_abs_curvature_q9875_max": MAX_ABS_CURVATURE,
        },
        "pooling_policy": (
            "global-only: all four energies pool or none; compute failed pool only "
            "as unquoted diagnostic; eligible pool uses filled markers only with no "
            "interpolation line, failed pool is never filled or quoted"
        ),
        "failure_stop_rule": {
            "no_posthoc_rescue": True,
            "no_threshold_relaxation": True,
            "no_third_seed": True,
            "failure_action": "leave all new pooled curve points unquoted",
        },
        "diagnostic_477334": (
            "existing seed1 center result, open marker, excluded from all new gates, "
            "pooling, guide, and physical-fit claims"
        ),
        "sensitivity_a011": "fixed-a=0.11 diagnostic only; nonselected and unquoted",
    }


def validate_preflight_inputs(require_root_zero: bool) -> dict[str, Any]:
    driver = load_module(DRIVER, "high_energy_driver_contract")
    design = load_json(DESIGN)
    try:
        driver.verify_design(design, DESIGN)
    except Exception as error:
        raise ContractError(f"canonical schema-v4 design validation failed: {error}") from error
    dry_records: dict[str, Any] = {}
    dry_payloads: dict[str, dict[str, Any]] = {}
    for seed, path in DRY_MANIFESTS.items():
        payload = load_json(path)
        validate_dry_manifest(seed, payload, driver, design)
        dry_payloads[seed] = payload
        dry_records[seed] = {
            **path_record(path),
            "base_seed": BASE_SEEDS[seed],
            "rows": 12,
            "all_status_dry_run": True,
        }
    roots = count_roots()
    if require_root_zero and roots != {"seed1": 0, "seed2": 0}:
        raise ContractError(f"preflight requires zero new ROOT files: {roots}")
    if sha256(RAW_A) != RAW_A_SHA256 or len(raw_a_draws()) != 500:
        raise ContractError("raw-a artifact contract changed")
    if not DIAGNOSTIC_477.is_file() or sha256(DIAGNOSTIC_477) != DIAGNOSTIC_477_SHA256:
        raise ContractError("existing 0.477334-MeV diagnostic hash changed")
    return {
        "source_hashes": {
            label: path_record(path) for label, path in source_paths().items()
        },
        "design": path_record(DESIGN),
        "dry_manifests": dry_records,
        "raw_a": {**path_record(RAW_A), "count": 500, "ordered": True},
        "diagnostic_477": path_record(DIAGNOSTIC_477),
        "root_counts": roots,
        "global_seed_and_output_audit": audit_global_seed_and_output_contract(dry_payloads),
    }


def command_preflight(_: argparse.Namespace) -> None:
    if PREFLIGHT.exists():
        raise ContractError(f"one-time preflight already exists; never overwrite: {PREFLIGHT}")
    if OUTPUT_DIR.exists():
        raise ContractError(f"analysis output already exists: {OUTPUT_DIR}")
    records = validate_preflight_inputs(require_root_zero=True)
    payload = {
        "schema_version": 1,
        "study": "conditional_high_energy_center_resolution_preflight",
        "status": "green_frozen_before_production_root",
        "root_files_present": False,
        "root_file_count": 0,
        "analysis_output_absent": True,
        "analysis_output": str(OUTPUT_DIR),
        **records,
        "approved_runs": {
            seed: {
                "output_dir": str(RUN_DIRS[seed]),
                "base_seed": BASE_SEEDS[seed],
                "expected_points": 12,
                "events_per_point": EVENTS_PER_POINT,
                "jobs": JOBS_PER_POINT,
                "root_count_at_preflight": 0,
            }
            for seed in ("seed1", "seed2")
        },
        "statistical_contract": statistical_contract(),
    }
    write_json(PREFLIGHT, payload)
    digest = sha256(PREFLIGHT)
    validate_preflight(PREFLIGHT, digest)
    after = validate_preflight_inputs(require_root_zero=True)
    for key in (
        "source_hashes", "design", "dry_manifests", "raw_a",
        "diagnostic_477", "root_counts", "global_seed_and_output_audit",
    ):
        if payload.get(key) != after.get(key):
            raise ContractError(f"preflight input race after write: {key}")
    if OUTPUT_DIR.exists():
        raise ContractError("analysis output appeared during preflight")
    print(f"High-energy one-time preflight GREEN: {PREFLIGHT}")
    print(f"SHA256 {digest}")


def type7(values: Sequence[float], probability: float) -> float:
    if not values or not 0.0 <= probability <= 1.0:
        raise ContractError("invalid type-7 quantile request")
    ordered = sorted(float(value) for value in values)
    if not all(math.isfinite(value) for value in ordered):
        raise ContractError("non-finite bootstrap value")
    position = probability * (len(ordered) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    fraction = position - lower
    return ordered[lower] + fraction * (ordered[upper] - ordered[lower])


def sample_sd(values: Sequence[float]) -> float:
    if len(values) < 2:
        raise ContractError("sample SD requires at least two values")
    return statistics.stdev(float(value) for value in values)


def fisher_probability_ordering(
    success_a: int, total_a: int, success_b: int, total_b: int
) -> float:
    """Exact orientation-invariant Fisher two-sided probability-ordering p."""
    if not (
        0 <= success_a <= total_a
        and 0 <= success_b <= total_b
        and total_a > 0
        and total_b > 0
    ):
        raise ContractError("invalid Fisher table")
    successes = success_a + success_b
    failures = total_a + total_b - successes
    draws = total_a
    low = max(0, draws - failures)
    high = min(draws, successes)
    observed_weight = math.comb(successes, success_a) * math.comb(
        failures, draws - success_a
    )
    weight = math.comb(successes, low) * math.comb(failures, draws - low)
    selected = 0
    scale = 10**12
    for value in range(low, high + 1):
        if weight * scale <= observed_weight * (scale + 1):
            selected += weight
        if value < high:
            numerator = (successes - value) * (draws - value)
            denominator = (value + 1) * (failures - draws + value + 1)
            next_numerator = weight * numerator
            if denominator <= 0 or next_numerator % denominator != 0:
                raise ContractError("non-exact Fisher recurrence")
            weight = next_numerator // denominator
    probability = selected / math.comb(total_a + total_b, total_a)
    return min(1.0, float(probability))


def holm(rows: list[dict[str, Any]], alpha: float = FISHER_FWER) -> list[dict[str, Any]]:
    ordered = sorted(rows, key=lambda row: (float(row["p_raw"]), int(row["order"])))
    running = 0.0
    active = True
    count = len(ordered)
    for rank, row in enumerate(ordered):
        adjusted = min(1.0, (count - rank) * float(row["p_raw"]))
        running = max(running, adjusted)
        row["holm_adjusted_p"] = running
        threshold = alpha / (count - rank)
        row["holm_step_threshold"] = threshold
        row["holm_reject"] = bool(active and float(row["p_raw"]) <= threshold)
        if not row["holm_reject"]:
            active = False
    return sorted(ordered, key=lambda row: int(row["order"]))


def read_tsv(path: Path) -> list[dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream, delimiter="\t"))
    except OSError as error:
        raise ContractError(f"cannot read TSV {path}: {error}") from error


def finite_float(row: dict[str, str], key: str) -> float:
    try:
        value = float(row[key])
    except (KeyError, ValueError) as error:
        raise ContractError(f"invalid TSV field {key}") from error
    if not math.isfinite(value):
        raise ContractError(f"non-finite TSV field {key}")
    return value


def optional_finite_float(row: dict[str, str], key: str) -> float | None:
    try:
        text = row[key]
    except KeyError as error:
        raise ContractError(f"missing optional TSV field {key}") from error
    if text == "null":
        return None
    return finite_float(row, key)


def integer(row: dict[str, str], key: str) -> int:
    try:
        text = row[key]
        value = int(text)
    except (KeyError, ValueError) as error:
        raise ContractError(f"invalid integer TSV field {key}") from error
    if str(value) != text:
        raise ContractError(f"non-canonical integer TSV field {key}")
    return value


def group_metrics(
    rows: Sequence[dict[str, str]], with_replicate: bool
) -> dict[tuple[Any, ...], dict[str, float]]:
    result: dict[tuple[Any, ...], dict[str, float]] = {}
    allowed_datasets = {
        "seed1", "seed2", "pool",
        "seed1_a011_sensitivity", "seed2_a011_sensitivity",
        "pool_a011_sensitivity",
    }
    for row in rows:
        dataset = row.get("dataset", "")
        energy = finite_float(row, "nominal_energy_mev")
        if dataset not in allowed_datasets or energy not in NOMINAL_ENERGIES_MEV:
            raise ContractError("unauthorized metric TSV row")
        replicate: int | None = integer(row, "replicate") if with_replicate else None
        key: tuple[Any, ...] = (
            (replicate, dataset, energy) if with_replicate else (dataset, energy)
        )
        if key in result:
            raise ContractError("duplicate metric TSV row")
        result[key] = {
            "fitted_a": finite_float(row, "fitted_a"),
            "slope": finite_float(row, "slope_npe_per_mev"),
            "curvature": finite_float(row, "signed_curvature_ratio"),
            "rms": finite_float(row, "sigma_e_over_e_rms"),
            "central68": finite_float(row, "sigma_e_over_e_central68"),
        }
        if not (
            result[key]["slope"] > 0.0
            and result[key]["rms"] >= 0.0
            and result[key]["central68"] >= 0.0
        ):
            raise ContractError("metric TSV has non-positive slope/negative resolution")
    return result


def evaluate_outputs(stage: Path) -> dict[str, Any]:
    sample_rows = read_tsv(stage / "backend_samples.tsv")
    nominal_rows = read_tsv(stage / "backend_nominal.tsv")
    event_rows = read_tsv(stage / "event_bootstrap_10000.tsv")
    raw_rows = read_tsv(stage / "raw_a_bootstrap_500.tsv")
    status = load_json(stage / "backend_status.json")
    event_success = int(status.get("event_bootstrap_successful", -1))
    raw_success = int(status.get("raw_a_bootstrap_successful", -1))
    if not (
        status.get("schema_version") == 1
        and status.get("selection")
        == "abs(scintEdep - Ekin/1000) <= 0.001 MeV"
        and status.get("population_rms") is True
        and status.get("central68_type7_probabilities") == [Q16, Q84]
        and status.get("event_bootstrap_requested") == EVENT_BOOTSTRAP_REPLICATES
        and status.get("event_bootstrap_seed") == EVENT_BOOTSTRAP_SEED
        and status.get("raw_a_bootstrap_requested") == RAW_BOOTSTRAP_REPLICATES
        and status.get("raw_a_bootstrap_seed") == RAW_BOOTSTRAP_SEED
        and EVENT_SUCCESS_MINIMUM <= event_success <= EVENT_BOOTSTRAP_REPLICATES
        and raw_success == RAW_BOOTSTRAP_REPLICATES
    ):
        raise ContractError("backend bootstrap status violates frozen gates")
    if len(sample_rows) != 24:
        raise ContractError("backend sample TSV must contain exactly 24 rows")
    samples: dict[tuple[int, float, str], dict[str, Any]] = {}
    roles = ("low", "center", "high")
    qa_pass = True
    for row in sample_rows:
        seed = integer(row, "seed")
        nominal = finite_float(row, "nominal_energy_mev")
        role = row.get("role", "")
        energy = finite_float(row, "kinetic_energy_mev")
        key = (seed, nominal, role)
        if not (
            seed in (1, 2)
            and nominal in NOMINAL_ENERGIES_MEV
            and role in roles
            and energy == nominal * {"low": 0.95, "center": 1.0, "high": 1.05}[role]
            and key not in samples
        ):
            raise ContractError("sample TSV universe differs")
        total = integer(row, "total")
        contained = integer(row, "contained")
        excluded = integer(row, "excluded")
        zero_fields = (
            "nonfinite_edep", "nonfinite_mcke", "mcke_mismatch", "negative_npe",
            "malformed_vector", "sum_mismatch", "unknown_pmt",
            "deficit_below_minus1kev",
        )
        row_qa = (
            total == EVENTS_PER_POINT
            and contained >= 0
            and excluded >= 0
            and contained + excluded == total
            and integer(row, "event_accounting_pass") == 1
            and all(integer(row, field) == 0 for field in zero_fields)
        )
        qa_pass = qa_pass and row_qa
        deficit_payload = {
            name: optional_finite_float(row, field)
            for name, field in (
                ("mean", "excluded_deficit_mean_kev"),
                ("minimum", "excluded_deficit_min_kev"),
                ("q50", "excluded_deficit_q50_kev"),
                ("q90", "excluded_deficit_q90_kev"),
                ("q99", "excluded_deficit_q99_kev"),
                ("maximum", "excluded_deficit_max_kev"),
            )
        }
        excluded_mean = optional_finite_float(row, "excluded_mean_npe")
        if excluded == 0:
            if any(value is not None for value in deficit_payload.values()) or excluded_mean is not None:
                raise ContractError("empty excluded sample has non-null tail diagnostic")
        elif any(value is None for value in deficit_payload.values()) or excluded_mean is None:
            raise ContractError("nonempty excluded sample lacks tail diagnostic")
        samples[key] = {
            "seed": seed,
            "nominal_energy_mev": nominal,
            "role": role,
            "kinetic_energy_mev": energy,
            "total": total,
            "contained": contained,
            "excluded": excluded,
            "containment_fraction": contained / total,
            "qa_pass": row_qa,
            "excluded_deficit_kev": deficit_payload if excluded else None,
            "contained_mean_npe": finite_float(row, "contained_mean_npe"),
            "excluded_mean_npe": excluded_mean,
        }
    if set(samples) != {
        (seed, nominal, role)
        for seed in (1, 2)
        for nominal in NOMINAL_ENERGIES_MEV
        for role in roles
    }:
        raise ContractError("sample TSV fixed Cartesian product is incomplete")

    nominal = group_metrics(nominal_rows, with_replicate=False)
    expected_nominal = {
        (dataset, energy)
        for dataset in (
            "seed1", "seed2", "pool", "seed1_a011_sensitivity",
            "seed2_a011_sensitivity", "pool_a011_sensitivity",
        )
        for energy in NOMINAL_ENERGIES_MEV
    }
    if set(nominal) != expected_nominal:
        raise ContractError("nominal metric TSV universe differs")
    for (dataset, _), metrics in nominal.items():
        expected_a = SENSITIVITY_A if "a011" in dataset else 0.0
        if metrics["fitted_a"] != expected_a:
            raise ContractError("nominal fitted-a label differs")

    event = group_metrics(event_rows, with_replicate=True)
    event_ids = sorted({int(key[0]) for key in event})
    if not (
        len(event_ids) == event_success
        and all(0 <= replicate < EVENT_BOOTSTRAP_REPLICATES for replicate in event_ids)
    ):
        raise ContractError("event-bootstrap successful replicate IDs differ")
    expected_event = {
        (replicate, dataset, energy)
        for replicate in event_ids
        for dataset in ("seed1", "seed2", "pool")
        for energy in NOMINAL_ENERGIES_MEV
    }
    if set(event) != expected_event:
        raise ContractError("event-bootstrap row IDs/count differ")
    if any(metrics["fitted_a"] != 0.0 for metrics in event.values()):
        raise ContractError("event-only bootstrap must use nominal a=0")

    raw = group_metrics(raw_rows, with_replicate=True)
    expected_raw = {
        (replicate, "pool", energy)
        for replicate in range(RAW_BOOTSTRAP_REPLICATES)
        for energy in NOMINAL_ENERGIES_MEV
    }
    if set(raw) != expected_raw:
        raise ContractError("raw-a bootstrap row IDs/count differ")
    draws = raw_a_draws()
    for replicate, draw in enumerate(draws):
        for energy in NOMINAL_ENERGIES_MEV:
            if raw[(replicate, "pool", energy)]["fitted_a"] != draw:
                raise ContractError("raw-a bootstrap did not preserve exact file order")

    fisher_rows: list[dict[str, Any]] = []
    for order, (nominal_energy, role) in enumerate(
        (energy, role) for energy in NOMINAL_ENERGIES_MEV for role in roles
    ):
        left = samples[(1, nominal_energy, role)]
        right = samples[(2, nominal_energy, role)]
        p_raw = fisher_probability_ordering(
            left["contained"], left["total"], right["contained"], right["total"]
        )
        variance = (
            left["containment_fraction"] * (1.0 - left["containment_fraction"]) / left["total"]
            + right["containment_fraction"] * (1.0 - right["containment_fraction"]) / right["total"]
        )
        difference = right["containment_fraction"] - left["containment_fraction"]
        three_se = 3.0 * math.sqrt(max(0.0, variance))
        fisher_rows.append(
            {
                "order": order,
                "coordinate": f"E{nominal_energy:g}_{role}",
                "energy_mev": nominal_energy,
                "role": role,
                "seed1": {"contained": left["contained"], "total": left["total"]},
                "seed2": {"contained": right["contained"], "total": right["total"]},
                "p_raw": p_raw,
                "fraction_difference_seed2_minus_seed1": difference,
                "unpooled_3se_bound": three_se,
                "unpooled_3se_pass": abs(difference) <= three_se,
            }
        )
    fisher_rows = holm(fisher_rows)
    containment_pass = all(
        not row["holm_reject"] and row["unpooled_3se_pass"]
        for row in fisher_rows
    )

    homogeneity_rows: list[dict[str, Any]] = []
    for energy in NOMINAL_ENERGIES_MEV:
        slope_differences = [
            math.log(event[(replicate, "seed2", energy)]["slope"] /
                     event[(replicate, "seed1", energy)]["slope"])
            for replicate in event_ids
        ]
        curvature_differences = [
            event[(replicate, "seed2", energy)]["curvature"]
            - event[(replicate, "seed1", energy)]["curvature"]
            for replicate in event_ids
        ]
        for statistic, values in (
            ("ln_seed2_over_seed1_slope", slope_differences),
            ("seed2_minus_seed1_signed_curvature", curvature_differences),
        ):
            low = type7(values, BONFERRONI_LOW)
            high = type7(values, BONFERRONI_HIGH)
            homogeneity_rows.append(
                {
                    "energy_mev": energy,
                    "statistic": statistic,
                    "type7_central_bonferroni_interval": [low, high],
                    "contains_zero": low <= 0.0 <= high,
                }
            )
    slope_curvature_pass = all(row["contains_zero"] for row in homogeneity_rows)

    closure_rows: list[dict[str, Any]] = []
    for energy in NOMINAL_ENERGIES_MEV:
        for metric in ("rms", "central68"):
            first = nominal[("seed1", energy)][metric]
            second = nominal[("seed2", energy)][metric]
            first_draws = [
                event[(replicate, "seed1", energy)][metric]
                for replicate in event_ids
            ]
            second_draws = [
                event[(replicate, "seed2", energy)][metric]
                for replicate in event_ids
            ]
            se1 = sample_sd(first_draws)
            se2 = sample_sd(second_draws)
            relative = abs(second - first) / first
            threshold = max(0.01, 2.0 * math.hypot(se1, se2) / first)
            closure_rows.append(
                {
                    "energy_mev": energy,
                    "metric": metric,
                    "seed1_point": first,
                    "seed2_point": second,
                    "seed1_bootstrap_se": se1,
                    "seed2_bootstrap_se": se2,
                    "relative_difference": relative,
                    "threshold": threshold,
                    "pass": relative <= threshold,
                }
            )
    closure_pass = all(row["pass"] for row in closure_rows)

    linearity_rows: list[dict[str, Any]] = []
    for energy in NOMINAL_ENERGIES_MEV:
        point = abs(nominal[("pool", energy)]["curvature"])
        draws_abs = [
            abs(event[(replicate, "pool", energy)]["curvature"])
            for replicate in event_ids
        ]
        upper = type7(draws_abs, POOL_CURVATURE_ABS_QUANTILE)
        linearity_rows.append(
            {
                "energy_mev": energy,
                "abs_signed_curvature_point": point,
                "abs_signed_curvature_event_bootstrap_q9875": upper,
                "maximum": MAX_ABS_CURVATURE,
                "pass": point <= MAX_ABS_CURVATURE and upper <= MAX_ABS_CURVATURE,
            }
        )
    linearity_pass = all(row["pass"] for row in linearity_rows)
    bootstrap_pass = event_success >= EVENT_SUCCESS_MINIMUM and raw_success == 500
    global_pass = bool(
        qa_pass
        and bootstrap_pass
        and containment_pass
        and slope_curvature_pass
        and closure_pass
        and linearity_pass
    )

    def interval(values: Sequence[float], low: float, high: float) -> list[float]:
        return [type7(values, low), type7(values, high)]

    plot_points: list[dict[str, Any]] = []
    for energy in NOMINAL_ENERGIES_MEV:
        point: dict[str, Any] = {"energy_mev": energy}
        for dataset in ("seed1", "seed2", "pool"):
            point[dataset] = {}
            for metric in ("rms", "central68"):
                event_values = [
                    event[(replicate, dataset, energy)][metric]
                    for replicate in event_ids
                ]
                payload: dict[str, Any] = {
                    "point": nominal[(dataset, energy)][metric],
                    "event_bootstrap_68": interval(event_values, Q16, Q84),
                    "event_bootstrap_se": sample_sd(event_values),
                }
                if dataset == "pool":
                    raw_values = [
                        raw[(replicate, "pool", energy)][metric]
                        for replicate in range(RAW_BOOTSTRAP_REPLICATES)
                    ]
                    payload["raw_a_plus_mc_95"] = interval(raw_values, 0.025, 0.975)
                else:
                    payload["raw_a_plus_mc_95"] = payload["event_bootstrap_68"]
                    payload["raw_a_not_propagated_for_individual_seed"] = True
                point[dataset][metric] = payload
        point["a011_sensitivity_nonselected"] = {
            metric: nominal[("pool_a011_sensitivity", energy)][metric]
            for metric in ("rms", "central68")
        }
        plot_points.append(point)

    return {
        "samples": [samples[key] for key in sorted(samples)],
        "nominal": nominal,
        "event": event,
        "raw": raw,
        "event_success": event_success,
        "raw_success": raw_success,
        "quality_gates": {
            "all_24_event_and_pmt_accounting_zero_failures": qa_pass,
            "event_bootstrap_at_least_9990_of_10000": event_success >= 9990,
            "raw_a_plus_mc_exactly_500_of_500": raw_success == 500,
            "containment_fisher_holm_and_unpooled_3se_all12": containment_pass,
            "slope_curvature_bonferroni_family_all8": slope_curvature_pass,
            "rms_central68_resolution_closure_all8": closure_pass,
            "pooled_linearity_point_and_q9875_all4": linearity_pass,
        },
        "containment_homogeneity": fisher_rows,
        "slope_curvature_homogeneity": homogeneity_rows,
        "resolution_closure": closure_rows,
        "pool_linearity": linearity_rows,
        "global_pass": global_pass,
        "plot_points": plot_points,
    }


def compile_cpp(source: Path, binary: Path) -> list[str]:
    if not shutil.which("root-config") or not shutil.which("g++"):
        raise ContractError("root-config/g++ unavailable; source simulation/env.sh")
    cflags = subprocess.check_output(["root-config", "--cflags"], text=True).split()
    libraries = subprocess.check_output(["root-config", "--libs"], text=True).split()
    command = [
        "g++", "-O2", "-Wall", "-Wextra", "-pedantic", *cflags,
        str(source), "-o", str(binary), *libraries,
    ]
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    return command


def validate_preflight(path: Path, expected_sha: str) -> dict[str, Any]:
    if path.resolve() != PREFLIGHT.resolve():
        raise ContractError(f"preflight path must be exact: {PREFLIGHT}")
    if len(expected_sha) != 64 or sha256(path) != expected_sha:
        raise ContractError("preflight SHA mismatch")
    payload = load_json(path)
    if not (
        payload.get("schema_version") == 1
        and payload.get("study") == "conditional_high_energy_center_resolution_preflight"
        and payload.get("status") == "green_frozen_before_production_root"
        and payload.get("root_files_present") is False
        and payload.get("root_file_count") == 0
        and payload.get("analysis_output_absent") is True
        and Path(payload.get("analysis_output", "")).resolve() == OUTPUT_DIR.resolve()
        and payload.get("statistical_contract") == statistical_contract()
        and payload.get("root_counts") == {"seed1": 0, "seed2": 0}
    ):
        raise ContractError("preflight header/statistical contract differs")
    expected_runs = {
        seed: {
            "output_dir": str(RUN_DIRS[seed]),
            "base_seed": BASE_SEEDS[seed],
            "expected_points": 12,
            "events_per_point": EVENTS_PER_POINT,
            "jobs": JOBS_PER_POINT,
            "root_count_at_preflight": 0,
        }
        for seed in ("seed1", "seed2")
    }
    if payload.get("approved_runs") != expected_runs:
        raise ContractError("preflight approved run contract differs")
    for label, source in source_paths().items():
        record = payload.get("source_hashes", {}).get(label, {})
        if not (
            Path(record.get("path", "")).resolve() == source.resolve()
            and record.get("sha256") == sha256(source)
        ):
            raise ContractError(f"preflight source pin differs: {label}")
    if payload.get("design") != path_record(DESIGN):
        raise ContractError("preflight design pin differs")
    driver = load_module(DRIVER, "high_energy_driver_preflight_validation")
    design = load_json(DESIGN)
    dry_payloads: dict[str, dict[str, Any]] = {}
    for seed, dry in DRY_MANIFESTS.items():
        record = payload.get("dry_manifests", {}).get(seed, {})
        if not (
            Path(record.get("path", "")).resolve() == dry.resolve()
            and record.get("sha256") == sha256(dry)
            and record.get("base_seed") == BASE_SEEDS[seed]
            and record.get("rows") == 12
            and record.get("all_status_dry_run") is True
        ):
            raise ContractError(f"preflight dry-manifest pin differs: {seed}")
        dry_payloads[seed] = load_json(dry)
        validate_dry_manifest(seed, dry_payloads[seed], driver, design)
    if payload.get("raw_a") != {**path_record(RAW_A), "count": 500, "ordered": True}:
        raise ContractError("preflight raw-a pin differs")
    if payload.get("diagnostic_477") != path_record(DIAGNOSTIC_477):
        raise ContractError("preflight diagnostic pin differs")
    if sha256(DIAGNOSTIC_477) != DIAGNOSTIC_477_SHA256:
        raise ContractError("preflight diagnostic known SHA differs")
    if payload.get("global_seed_and_output_audit") != audit_global_seed_and_output_contract(dry_payloads):
        raise ContractError("preflight global seed/output audit differs")
    return payload


def verified_specs() -> tuple[Any, dict[str, Any], dict[str, list[dict[str, Any]]]]:
    driver = load_module(DRIVER, "high_energy_driver_runtime")
    design = load_json(DESIGN)
    try:
        driver.verify_design(design, DESIGN)
    except Exception as error:
        raise ContractError(f"final design revalidation failed: {error}") from error
    result: dict[str, list[dict[str, Any]]] = {}
    all_worker_seeds: set[int] = set()
    root_hashes: set[str] = set()
    for seed in ("seed1", "seed2"):
        try:
            specs = driver.verified_complete_specs(design, DESIGN, RUN_DIRS[seed])
        except Exception as error:
            raise ContractError(f"{seed} completed run validation failed: {error}") from error
        if len(specs) != 12:
            raise ContractError(f"{seed} must contain exactly twelve complete points")
        for index, (spec, energy) in enumerate(zip(specs, EXPECTED_ENERGIES_KEV)):
            expected_seed = BASE_SEEDS[seed] + 100_000 * index
            if not (
                spec.get("point_index") == index
                and spec.get("kinetic_energy_kev") == energy
                and spec.get("events") == EVENTS_PER_POINT
                and spec.get("jobs") == JOBS_PER_POINT
                and spec.get("seed") == expected_seed
                and spec.get("seed_last_worker") == expected_seed + 23
                and Path(spec.get("output", "")).resolve()
                == (RUN_DIRS[seed] / spec["point"] / "mono_e.root").resolve()
            ):
                raise ContractError(f"{seed} spec {index} differs")
            worker_seeds = set(range(expected_seed, expected_seed + JOBS_PER_POINT))
            if all_worker_seeds & worker_seeds:
                raise ContractError("worker seed collision between new high-energy runs")
            all_worker_seeds |= worker_seeds
            root_hash = sha256(Path(spec["output"]))
            if root_hash in root_hashes:
                raise ContractError("new ROOT contents are duplicated across points/seeds")
            root_hashes.add(root_hash)
        result[seed] = specs
    if len(all_worker_seeds) != 576 or len(root_hashes) != 24:
        raise ContractError("combined seed/ROOT uniqueness counts differ")
    return driver, design, result


def runtime_snapshot(
    driver: Any, specs_by_seed: dict[str, list[dict[str, Any]]], preflight: Path
) -> dict[str, str]:
    paths: set[Path] = {
        *source_paths().values(),
        FROZEN_BASE_ANALYZER,
        DESIGN,
        PREFLIGHT,
        RAW_A,
        DIAGNOSTIC_477,
        *DRY_MANIFESTS.values(),
    }
    for seed, specs in specs_by_seed.items():
        paths.add(RUN_DIRS[seed] / "run_manifest.json")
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
            paths.update(Path(path).resolve() for path in driver.declared_runtime_inputs(spec, DESIGN))
    if preflight.resolve() not in paths:
        raise ContractError("preflight missing from runtime snapshot")
    for path in paths:
        if not path.is_file():
            raise ContractError(f"runtime input disappeared: {path}")
    return {str(path): sha256(path) for path in sorted(paths)}


def write_specs(path: Path, specs_by_seed: dict[str, list[dict[str, Any]]]) -> None:
    roles = ("low", "center", "high")
    lines = ["# seed\tnominal_kev\trole\tkinetic_kev\troot"]
    for seed_id, seed in enumerate(("seed1", "seed2"), start=1):
        for index, spec in enumerate(specs_by_seed[seed]):
            nominal = NOMINAL_ENERGIES_MEV[index // 3] * 1000.0
            lines.append(
                f"{seed_id}\t{nominal:.17g}\t{roles[index % 3]}\t"
                f"{float(spec['kinetic_energy_kev']):.17g}\t"
                f"{Path(spec['output']).resolve()}"
            )
    write_text(path, "\n".join(lines) + "\n")


def diagnostic_marker() -> dict[str, Any]:
    if sha256(DIAGNOSTIC_477) != DIAGNOSTIC_477_SHA256:
        raise ContractError("frozen 0.477334 diagnostic known hash changed")
    payload = load_json(DIAGNOSTIC_477)
    primary = payload.get("seed1_primary", {})
    rows = primary.get("x_dependent_truth_contained_energy_resolution", [])
    center = next((row for row in rows if float(row.get("x_mm", math.nan)) == 0.0), None)
    if not (
        payload.get("final_quality_gate", {}).get("pass") is False
        and isinstance(center, dict)
    ):
        raise ContractError("frozen 0.477334 diagnostic semantics changed")
    intrinsic = center["intrinsic_integer_pe"]
    event = center["mc_stat_bootstrap_conditional_on_fitted_a"]["intrinsic_integer_pe"]
    raw = center["mc_and_raw_fitted_a_draws_conditional_on_selected_r_eff"]
    mapping = {
        "rms": "sigma_E_over_E_rms_at_477p334kev",
        "central68": "sigma_E_over_E_central68_at_477p334kev",
    }
    result: dict[str, Any] = {}
    for label, key in mapping.items():
        point = float(intrinsic[key])
        event_interval = [float(value) for value in event[key]["central_68_interval"]]
        raw_interval = [float(value) for value in raw[key]["central_95_interval"]]
        if not (
            point >= 0.0
            and len(event_interval) == 2
            and len(raw_interval) == 2
            and event_interval[0] <= event_interval[1]
            and raw_interval[0] <= raw_interval[1]
        ):
            raise ContractError("0.477334 diagnostic metric is invalid")
        result[label] = {
            "point": point,
            "event_bootstrap_68": event_interval,
            "raw_a_plus_mc_95": raw_interval,
        }
    if not (
        result["rms"]["point"] == 0.152788439540504
        and result["central68"]["point"] == 0.148658515106817
    ):
        raise ContractError("frozen 0.477334 open-marker points changed")
    return {
        "energy_mev": 0.477334,
        "dataset": "existing exactcs seed1 x=0 diagnostic",
        "prior_quality_gate_failed": True,
        "excluded_from_new_gates_pooling_guide_and_fit": True,
        "source": path_record(DIAGNOSTIC_477),
        **result,
    }


def metric_rows_to_json(
    nominal: dict[tuple[Any, ...], dict[str, float]], dataset: str
) -> list[dict[str, Any]]:
    return [
        {"energy_mev": energy, **nominal[(dataset, energy)]}
        for energy in NOMINAL_ENERGIES_MEV
    ]


def write_plot_csv(
    path: Path, plot_points: list[dict[str, Any]], diagnostic: dict[str, Any],
    eligible: bool,
) -> None:
    lines = [
        "# experimental_data_used=false",
        "# measured_points=0",
        "# prediction_label=conditional MC prediction, not measured Data",
        "# benchmark=conditional Lscale=2,R_eff=0.56,GM1,x=0,truth-contained abs1keV",
        f"# global_pool_eligible={'true' if eligible else 'false'}",
        "kind,dataset,energy_mev,metric,point,event68_low,event68_high,raw95_low,raw95_high,quoted",
    ]
    for point in plot_points:
        for dataset in ("seed1", "seed2", "pool"):
            for metric in ("rms", "central68"):
                value = point[dataset][metric]
                lines.append(
                    ",".join(
                        (
                            "new", dataset, format(point["energy_mev"], ".17g"), metric,
                            format(value["point"], ".17g"),
                            format(value["event_bootstrap_68"][0], ".17g"),
                            format(value["event_bootstrap_68"][1], ".17g"),
                            format(value["raw_a_plus_mc_95"][0], ".17g"),
                            format(value["raw_a_plus_mc_95"][1], ".17g"),
                            "1" if eligible and dataset == "pool" else "0",
                        )
                    )
                )
    for metric in ("rms", "central68"):
        value = diagnostic[metric]
        lines.append(
            ",".join(
                (
                    "diagnostic", "seed1", "0.477334", metric,
                    format(value["point"], ".17g"),
                    format(value["event_bootstrap_68"][0], ".17g"),
                    format(value["event_bootstrap_68"][1], ".17g"),
                    format(value["raw_a_plus_mc_95"][0], ".17g"),
                    format(value["raw_a_plus_mc_95"][1], ".17g"), "0",
                )
            )
        )
    write_text(path, "\n".join(lines) + "\n")


def command_run(arguments: argparse.Namespace) -> None:
    if OUTPUT_DIR.exists():
        raise ContractError(f"versioned output already exists; never overwrite: {OUTPUT_DIR}")
    preflight_path = arguments.preflight.expanduser().resolve()
    preflight = validate_preflight(preflight_path, arguments.preflight_sha256)
    driver, design, specs_by_seed = verified_specs()
    before = runtime_snapshot(driver, specs_by_seed, preflight_path)
    stage = Path(
        tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.staging.", dir=OUTPUT_DIR.parent)
    )
    try:
        backend_binary = stage / "analyze_high_energy_center_resolution"
        plot_binary = stage / "plot_high_energy_center_resolution"
        backend_source_before = sha256(BACKEND)
        plot_source_before = sha256(PLOTTER)
        backend_compile = compile_cpp(BACKEND, backend_binary)
        plot_compile = compile_cpp(PLOTTER, plot_binary)
        if sha256(BACKEND) != backend_source_before or sha256(PLOTTER) != plot_source_before:
            raise ContractError("source changed during compile")
        backend_first = subprocess.run(
            [str(backend_binary), "--self-test"], check=True, cwd=PROJECT_ROOT,
            text=True, capture_output=True,
        )
        backend_second = subprocess.run(
            [str(backend_binary), "--self-test"], check=True, cwd=PROJECT_ROOT,
            text=True, capture_output=True,
        )
        if (backend_first.stdout, backend_first.stderr) != (backend_second.stdout, backend_second.stderr):
            raise ContractError("fresh-process backend self-test replay differs")
        specs_path = stage / "input_specs.tsv"
        write_specs(specs_path, specs_by_seed)
        backend_command = [
            str(backend_binary),
            "--specs", str(specs_path),
            "--raw-a", str(RAW_A),
            "--sample-out", str(stage / "backend_samples.tsv"),
            "--nominal-out", str(stage / "backend_nominal.tsv"),
            "--event-bootstrap-out", str(stage / "event_bootstrap_10000.tsv"),
            "--raw-a-bootstrap-out", str(stage / "raw_a_bootstrap_500.tsv"),
            "--status-out", str(stage / "backend_status.json"),
        ]
        subprocess.run(backend_command, check=True, cwd=PROJECT_ROOT)
        replay_dir = stage / ".fresh_process_replay"
        replay_dir.mkdir()
        replay_outputs = {
            "backend_samples.tsv": replay_dir / "backend_samples.tsv",
            "backend_nominal.tsv": replay_dir / "backend_nominal.tsv",
            "event_bootstrap_10000.tsv": replay_dir / "event_bootstrap_10000.tsv",
            "raw_a_bootstrap_500.tsv": replay_dir / "raw_a_bootstrap_500.tsv",
            "backend_status.json": replay_dir / "backend_status.json",
        }
        replay_command = [
            str(backend_binary),
            "--specs", str(specs_path),
            "--raw-a", str(RAW_A),
            "--sample-out", str(replay_outputs["backend_samples.tsv"]),
            "--nominal-out", str(replay_outputs["backend_nominal.tsv"]),
            "--event-bootstrap-out", str(replay_outputs["event_bootstrap_10000.tsv"]),
            "--raw-a-bootstrap-out", str(replay_outputs["raw_a_bootstrap_500.tsv"]),
            "--status-out", str(replay_outputs["backend_status.json"]),
        ]
        subprocess.run(replay_command, check=True, cwd=PROJECT_ROOT)
        replay_hashes: dict[str, str] = {}
        for name, replay_path in replay_outputs.items():
            primary_path = stage / name
            if primary_path.read_bytes() != replay_path.read_bytes():
                raise ContractError(f"fresh-process backend replay differs: {name}")
            replay_hashes[name] = sha256(replay_path)
        shutil.rmtree(replay_dir)
        evaluated = evaluate_outputs(stage)
        diagnostic = diagnostic_marker()
        nominal = evaluated.pop("nominal")
        evaluated.pop("event")
        evaluated.pop("raw")
        summary = {
            "schema_version": 1,
            "study": "conditional_high_energy_center_truth_contained_resolution",
            "status": (
                "complete_global_pooling_gates_pass"
                if evaluated["global_pass"]
                else "complete_global_pooling_gates_failed_unquoted_diagnostic_only"
            ),
            "prediction_label": "conditional MC prediction, not measured Data",
            "experimental_data_used": False,
            "measured_points": 0,
            "conditional_benchmark": {
                "gdls_attenuation_scale": 2.0,
                "R_eff": 0.56,
                "pmt_efficiency_corr_id0_id1": EXPECTED_PMT,
                "x_mm": 0.0,
                "selection": "abs(scintEdep-Ekin)<=0.001 MeV",
                "not_finalized_physical_R_or_global_energy_resolution": True,
            },
            "statistical_contract": statistical_contract(),
            "global_pool_eligibility": {
                "pass": evaluated["global_pass"],
                "policy": "all four new energies pool or none",
                "pooled_values_computed_on_failure": "audit-only, unquoted",
            },
            "quality_gates": evaluated["quality_gates"],
            "containment_homogeneity": evaluated["containment_homogeneity"],
            "slope_curvature_homogeneity": evaluated["slope_curvature_homogeneity"],
            "resolution_closure": evaluated["resolution_closure"],
            "pool_linearity": evaluated["pool_linearity"],
            "bootstrap": {
                "event_successful": evaluated["event_success"],
                "event_requested": EVENT_BOOTSTRAP_REPLICATES,
                "event_seed": EVENT_BOOTSTRAP_SEED,
                "raw_a_plus_mc_successful": evaluated["raw_success"],
                "raw_a_plus_mc_requested": RAW_BOOTSTRAP_REPLICATES,
                "raw_a_plus_mc_seed": RAW_BOOTSTRAP_SEED,
                "interval_semantics": "empirical propagation intervals, never calibrated confidence intervals",
                "fresh_process_byte_replay_pass": True,
                "fresh_process_replay_output_sha256": replay_hashes,
            },
            "sample_accounting_and_containment": evaluated["samples"],
            "seed1_nominal_a0": metric_rows_to_json(nominal, "seed1"),
            "seed2_nominal_a0": metric_rows_to_json(nominal, "seed2"),
            "pooled_nominal_a0": {
                "quoted": evaluated["global_pass"],
                "rows": metric_rows_to_json(nominal, "pool"),
            },
            "fixed_a011_sensitivity": {
                "selected": False,
                "quoted": False,
                "purpose": "nonselected fixed-point diagnostic only",
                "seed1": metric_rows_to_json(nominal, "seed1_a011_sensitivity"),
                "seed2": metric_rows_to_json(nominal, "seed2_a011_sensitivity"),
                "pool": metric_rows_to_json(nominal, "pool_a011_sensitivity"),
            },
            "plot_points": evaluated["plot_points"],
            "diagnostic_477334_open_marker": diagnostic,
            "guide": {
                "shown_only_if_global_pool_eligible": True,
                "form": "1/sqrt(E) anchored at pooled 1-MeV point",
                "physical_fit_performed": False,
            },
        }
        summary_path = stage / "HIGH_ENERGY_CENTER_RESOLUTION.json"
        csv_path = stage / "HIGH_ENERGY_CENTER_RESOLUTION.csv"
        png_path = stage / "HIGH_ENERGY_CENTER_RESOLUTION.png"
        pdf_path = stage / "HIGH_ENERGY_CENTER_RESOLUTION.pdf"
        write_json(summary_path, summary)
        write_plot_csv(csv_path, evaluated["plot_points"], diagnostic, evaluated["global_pass"])
        plot_command = [
            str(plot_binary), "--csv", str(csv_path), "--png", str(png_path),
            "--pdf", str(pdf_path),
        ]
        subprocess.run(plot_command, check=True, cwd=PROJECT_ROOT)
        if png_path.stat().st_size < 1000 or pdf_path.stat().st_size < 1000:
            raise ContractError("publication plot output is empty")
        after = runtime_snapshot(driver, specs_by_seed, preflight_path)
        if after != before:
            raise ContractError("source/input/ROOT race detected during analysis")
        provenance = {
            "schema_version": 1,
            "status": "artifact_integrity_pass",
            "physics_quality_status": summary["status"],
            "preflight": {"path": str(preflight_path), "sha256": sha256(preflight_path)},
            "preflight_payload_sha_matches_argument": True,
            "source_hashes": preflight["source_hashes"],
            "compiled": {
                "backend": {"sha256": sha256(backend_binary), "command": backend_compile},
                "plotter": {"sha256": sha256(plot_binary), "command": plot_compile},
            },
            "commands": {
                "backend": backend_command,
                "backend_fresh_process_replay": replay_command,
                "plotter": plot_command,
            },
            "fresh_process_backend_replay": {
                "pass": True,
                "byte_identical_outputs": sorted(replay_hashes),
                "sha256": replay_hashes,
            },
            "input_snapshot_before_and_after_identical": True,
            "input_sha256": before,
            "outputs": {},
        }
        for path in sorted(stage.iterdir()):
            if path.is_file() and path.name != "ANALYSIS_PROVENANCE.json":
                provenance["outputs"][path.name] = {
                    "sha256": sha256(path), "bytes": path.stat().st_size
                }
        write_json(stage / "ANALYSIS_PROVENANCE.json", provenance)
        stage.replace(OUTPUT_DIR)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    print(f"High-energy conditional analysis complete: {OUTPUT_DIR}")
    print(f"Global pool eligibility: {summary['global_pool_eligibility']['pass']}")


def write_synthetic_plot_csv(path: Path, eligible: bool = True) -> None:
    points: list[dict[str, Any]] = []
    for energy in NOMINAL_ENERGIES_MEV:
        row: dict[str, Any] = {"energy_mev": energy}
        for dataset, scale in (("seed1", 1.0), ("seed2", 1.01), ("pool", 1.005)):
            row[dataset] = {}
            for metric, factor in (("rms", 0.10), ("central68", 0.09)):
                point = factor * scale / math.sqrt(energy)
                row[dataset][metric] = {
                    "point": point,
                    "event_bootstrap_68": [0.98 * point, 1.02 * point],
                    "raw_a_plus_mc_95": [0.96 * point, 1.04 * point],
                }
        points.append(row)
    diagnostic = {
        "rms": {"point": 0.15, "event_bootstrap_68": [0.148, 0.152], "raw_a_plus_mc_95": [0.146, 0.154]},
        "central68": {"point": 0.145, "event_bootstrap_68": [0.143, 0.147], "raw_a_plus_mc_95": [0.141, 0.149]},
    }
    write_plot_csv(path, points, diagnostic, eligible)


def write_synthetic_backend_fixture(stage: Path, mode: str = "pass") -> None:
    stage.mkdir(parents=True, exist_ok=True)
    roles = ("low", "center", "high")
    sample_lines = [
        "seed\tnominal_energy_mev\trole\tkinetic_energy_mev\ttotal"
        "\tcontained\texcluded\tcontainment_fraction\tnonfinite_edep"
        "\tnonfinite_mcke\tmcke_mismatch\tnegative_npe\tmalformed_vector"
        "\tsum_mismatch\tunknown_pmt\tdeficit_below_minus1kev"
        "\tevent_accounting_pass\texcluded_deficit_mean_kev"
        "\texcluded_deficit_min_kev\texcluded_deficit_q50_kev"
        "\texcluded_deficit_q90_kev\texcluded_deficit_q99_kev"
        "\texcluded_deficit_max_kev\tcontained_mean_npe\texcluded_mean_npe"
    ]
    for seed in (1, 2):
        for energy in NOMINAL_ENERGIES_MEV:
            for role in roles:
                contained = 19_900
                if mode == "no_excluded":
                    contained = EVENTS_PER_POINT
                if mode == "containment_fail" and seed == 2 and energy == 1.0 and role == "low":
                    contained = 19_500
                excluded = EVENTS_PER_POINT - contained
                negative = 1 if mode == "qa_fail" and seed == 1 and energy == 1.0 and role == "low" else 0
                kinetic = energy * {"low": 0.95, "center": 1.0, "high": 1.05}[role]
                tail = (
                    "null\tnull\tnull\tnull\tnull\tnull"
                    if excluded == 0
                    else "50\t2\t45\t90\t150\t300"
                )
                excluded_mean = "null" if excluded == 0 else f"{160*kinetic:.17g}"
                sample_lines.append(
                    f"{seed}\t{energy:.17g}\t{role}\t{kinetic:.17g}\t20000\t"
                    f"{contained}\t{excluded}\t{contained/20000:.17g}\t0\t0\t0\t"
                    f"{negative}\t0\t0\t0\t0\t1\t{tail}\t"
                    f"{200*kinetic:.17g}\t{excluded_mean}"
                )
    write_text(stage / "backend_samples.tsv", "\n".join(sample_lines) + "\n")

    metric_header = (
        "dataset\tnominal_energy_mev\tfitted_a\tslope_npe_per_mev"
        "\tsigned_curvature_ratio\tsigma_e_over_e_rms"
        "\tsigma_e_over_e_central68"
    )
    nominal_lines = [metric_header]
    for dataset in (
        "seed1", "seed2", "pool", "seed1_a011_sensitivity",
        "seed2_a011_sensitivity", "pool_a011_sensitivity",
    ):
        for energy in NOMINAL_ENERGIES_MEV:
            fitted_a = SENSITIVITY_A if "a011" in dataset else 0.0
            rms = 0.1 / math.sqrt(energy)
            c68 = 0.09 / math.sqrt(energy)
            if mode == "closure_fail" and dataset == "seed2" and energy == 1.0:
                rms *= 1.2
            curvature = 0.1 if mode == "linearity_fail" and dataset == "pool" and energy == 1.0 else 0.0
            nominal_lines.append(
                f"{dataset}\t{energy:.17g}\t{fitted_a:.17g}\t200\t"
                f"{curvature:.17g}\t{rms:.17g}\t{c68:.17g}"
            )
    write_text(stage / "backend_nominal.tsv", "\n".join(nominal_lines) + "\n")

    event_ids = list(range(EVENT_BOOTSTRAP_REPLICATES))
    if mode == "legal_gap":
        event_ids.remove(4321)
    if mode == "event_below_min":
        event_ids = event_ids[:-11]
    event_lines = ["replicate\t" + metric_header]
    for replicate in event_ids:
        for dataset in ("seed1", "seed2", "pool"):
            for energy in NOMINAL_ENERGIES_MEV:
                curvature = 0.0
                if mode == "shape_fail" and dataset == "seed2" and energy == 1.0:
                    curvature = 0.2
                if mode == "linearity_fail" and dataset == "pool" and energy == 1.0:
                    curvature = 0.1
                event_lines.append(
                    f"{replicate}\t{dataset}\t{energy:.17g}\t0\t200\t"
                    f"{curvature:.17g}\t{0.1/math.sqrt(energy):.17g}\t"
                    f"{0.09/math.sqrt(energy):.17g}"
                )
    write_text(stage / "event_bootstrap_10000.tsv", "\n".join(event_lines) + "\n")

    raw_lines = ["replicate\t" + metric_header]
    draws = raw_a_draws()
    for replicate, draw in enumerate(draws):
        written_draw = draw
        if mode == "raw_order_fail" and replicate == 0:
            written_draw = draw + 0.001
        for energy in NOMINAL_ENERGIES_MEV:
            raw_lines.append(
                f"{replicate}\tpool\t{energy:.17g}\t{written_draw:.17g}\t200\t0\t"
                f"{0.1/math.sqrt(energy):.17g}\t{0.09/math.sqrt(energy):.17g}"
            )
    write_text(stage / "raw_a_bootstrap_500.tsv", "\n".join(raw_lines) + "\n")
    write_json(
        stage / "backend_status.json",
        {
            "schema_version": 1,
            "selection": "abs(scintEdep - Ekin/1000) <= 0.001 MeV",
            "population_rms": True,
            "central68_type7_probabilities": [Q16, Q84],
            "event_bootstrap_requested": EVENT_BOOTSTRAP_REPLICATES,
            "event_bootstrap_seed": EVENT_BOOTSTRAP_SEED,
            "event_bootstrap_successful": len(event_ids),
            "raw_a_bootstrap_requested": RAW_BOOTSTRAP_REPLICATES,
            "raw_a_bootstrap_seed": RAW_BOOTSTRAP_SEED,
            "raw_a_bootstrap_successful": RAW_BOOTSTRAP_REPLICATES,
        },
    )


def command_self_test(_: argparse.Namespace) -> None:
    expected = 0.002655027194031943
    first = fisher_probability_ordering(99640, 100000, 99717, 100000)
    swapped = fisher_probability_ordering(99717, 100000, 99640, 100000)
    if abs(first - expected) > 5e-16 or first != swapped:
        raise ContractError(f"Fisher exact/swap self-test failed: {first}, {swapped}")
    if type7([1.0, 2.0, 3.0, 4.0], 0.25) != 1.75:
        raise ContractError("type-7 self-test failed")
    holm_rows = holm(
        [
            {"order": 0, "p_raw": 0.001},
            {"order": 1, "p_raw": 0.02},
            {"order": 2, "p_raw": 0.8},
        ]
    )
    if [row["holm_reject"] for row in holm_rows] != [True, True, False]:
        raise ContractError("Holm step-down self-test failed")
    with tempfile.TemporaryDirectory(prefix="md_high_energy_contract_") as temporary:
        root = Path(temporary)
        backend_binary = root / "backend"
        plot_binary = root / "plotter"
        compile_cpp(BACKEND, backend_binary)
        compile_cpp(PLOTTER, plot_binary)
        first_backend_selftest = subprocess.run(
            [str(backend_binary), "--self-test"], check=True, cwd=PROJECT_ROOT,
            text=True, capture_output=True,
        )
        second_backend_selftest = subprocess.run(
            [str(backend_binary), "--self-test"], check=True, cwd=PROJECT_ROOT,
            text=True, capture_output=True,
        )
        if (first_backend_selftest.stdout, first_backend_selftest.stderr) != (
            second_backend_selftest.stdout, second_backend_selftest.stderr
        ):
            raise ContractError("backend self-test fresh-process replay differs")
        csv_path = root / "synthetic.csv"
        png_path = root / "synthetic.png"
        pdf_path = root / "synthetic.pdf"
        write_synthetic_plot_csv(csv_path, eligible=True)
        subprocess.run(
            [str(plot_binary), "--self-test", str(csv_path), str(png_path), str(pdf_path)],
            check=True, cwd=PROJECT_ROOT,
        )
        if png_path.stat().st_size < 1000 or pdf_path.stat().st_size < 1000:
            raise ContractError("plot self-test outputs are empty")
        bad = root / "bad.csv"
        write_text(bad, csv_path.read_text(encoding="utf-8") + csv_path.read_text(encoding="utf-8").splitlines()[-1] + "\n")
        failed = subprocess.run(
            [str(plot_binary), "--csv", str(bad), "--png", str(root / "bad.png"), "--pdf", str(root / "bad.pdf")],
            cwd=PROJECT_ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if failed.returncode == 0:
            raise ContractError("plot extra-row negative test unexpectedly passed")
        fixture = root / "fixture"
        write_synthetic_backend_fixture(fixture, "pass")
        passing = evaluate_outputs(fixture)
        if passing["global_pass"] is not True:
            raise ContractError("synthetic production-path positive fixture failed")
        for mode, expected_gate in (
            ("qa_fail", "all_24_event_and_pmt_accounting_zero_failures"),
            ("containment_fail", "containment_fisher_holm_and_unpooled_3se_all12"),
            ("shape_fail", "slope_curvature_bonferroni_family_all8"),
            ("closure_fail", "rms_central68_resolution_closure_all8"),
            ("linearity_fail", "pooled_linearity_point_and_q9875_all4"),
        ):
            write_synthetic_backend_fixture(fixture, mode)
            result = evaluate_outputs(fixture)
            if result["global_pass"] is not False or result["quality_gates"][expected_gate] is not False:
                raise ContractError(f"synthetic negative gate failed: {mode}")
        write_synthetic_backend_fixture(fixture, "legal_gap")
        if evaluate_outputs(fixture)["event_success"] != 9999:
            raise ContractError("legal noncontiguous event-replicate IDs were rejected")
        write_synthetic_backend_fixture(fixture, "no_excluded")
        if evaluate_outputs(fixture)["global_pass"] is not True:
            raise ContractError("valid 100%-contained/null-tail fixture was rejected")
        write_synthetic_backend_fixture(fixture, "event_below_min")
        try:
            evaluate_outputs(fixture)
        except ContractError:
            pass
        else:
            raise ContractError("9989/10000 event-bootstrap negative unexpectedly passed")
        write_synthetic_backend_fixture(fixture, "raw_order_fail")
        try:
            evaluate_outputs(fixture)
        except ContractError:
            pass
        else:
            raise ContractError("raw-a order negative test unexpectedly passed")
        write_synthetic_plot_csv(csv_path, eligible=False)
        subprocess.run(
            [str(plot_binary), "--csv", str(csv_path), "--png", str(png_path), "--pdf", str(pdf_path)],
            check=True, cwd=PROJECT_ROOT,
        )
    print("run_high_energy_center_resolution self-test PASS")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    preflight = subparsers.add_parser("preflight")
    preflight.set_defaults(function=command_preflight)
    run = subparsers.add_parser("run")
    run.add_argument("--preflight", type=Path, required=True)
    run.add_argument("--preflight-sha256", required=True)
    run.set_defaults(function=command_run)
    test = subparsers.add_parser("self-test")
    test.set_defaults(function=command_self_test)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        arguments = build_parser().parse_args(argv)
        arguments.function(arguments)
        return 0
    except (ContractError, subprocess.CalledProcessError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
