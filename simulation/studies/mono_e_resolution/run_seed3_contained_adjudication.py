#!/usr/bin/env python3
"""Prospective seed3 adjudication of the frozen truth-contained estimand.

This is a separate, versioned contract created after the immutable seed1/seed2
failure and before any seed3 ROOT existed.  It never edits or replaces the
failed all-event or contained artifacts.
"""

from __future__ import annotations

import argparse
import copy
import functools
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
FROZEN_ALL_ANALYZER = STUDY_DIR / "analyze_mono_e_response.cpp"
FROZEN_CONTAINED_ANALYZER = STUDY_DIR / "analyze_truth_contained_energy.cpp"
FROZEN_CONTAINED_WRAPPER = STUDY_DIR / "run_truth_contained_energy_contract.py"
ADJUDICATION_ANALYZER = STUDY_DIR / "adjudicate_truth_contained_seed3.cpp"
SEED12_DESIGN = (
    STUDY_DIR / "generated/conditional_l2_r056_gm1_exactcs_schema3/design.json"
)
SEED3_DESIGN_DIR = (
    STUDY_DIR / "generated/conditional_l2_r056_gm1_exactcs_seed3_schema3"
)
SEED3_DESIGN = SEED3_DESIGN_DIR / "design.json"
SEED3_PREPARATION = SEED3_DESIGN_DIR / "SEED3_PREPARATION.json"
SEED1_RUN = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed1"
)
SEED2_RUN = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed2"
)
SEED3_RUN = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_100000evt_seed3"
)
FAILED_CONTAINED_DIR = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_truth_contained_abs1kev_energy"
)
FAILED_CONTAINED_SUMMARY = (
    FAILED_CONTAINED_DIR / "CONTAINED_ENERGY_RESOLUTION_SUMMARY.json"
)
FAILED_CONTAINED_SENSITIVITY = (
    FAILED_CONTAINED_DIR / "CONTAINED_ENERGY_A011_SENSITIVITY.json"
)
FAILED_CONTAINED_CONTRACT = (
    FAILED_CONTAINED_DIR / "CONTAINED_ENERGY_ANALYSIS_CONTRACT.json"
)
FAILED_ALL_SUMMARY = SEED1_RUN / "mono_e_resolution_summary.json"
FIT_DIR = (
    PROJECT_ROOT
    / "results/data_mc/template_fit/"
    "20260820_cs137_l2_pooled200k_common_w0_alpha0988_fixed_r056_bootstrap500_b26"
)
RAW_A_DRAWS = FIT_DIR / "bootstrap_r_extra_fixed_R_eff.txt"
OUTPUT_DIR = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/"
    "20260820_conditional_l2_r056_gm1_exactcs_seed3_contained_adjudication"
)
SUMMARY_NAME = "SEED3_ADJUDICATION_SUMMARY.json"
RAW_BOOTSTRAP_NAME = "SEED3_ADJUDICATION_BOOTSTRAP_DRAWS.tsv"
RAW_A_NAME = "SEED3_POOLED_RAW_A_DRAWS.tsv"
SENSITIVITY_NAME = "SEED3_POOLED_A011_SENSITIVITY.json"
CONTRACT_NAME = "SEED3_ADJUDICATION_CONTRACT.json"
PREFLIGHT_PATH = SEED3_DESIGN_DIR / "SEED3_ADJUDICATION_PREFLIGHT.json"

EXPECTED_HASHES = {
    "driver": "cda4fcd9ac6bf2385ef4d464c8e59e0c3d2581c3f7ab8dd3c4529c66337fb3b7",
    "frozen_all_analyzer": "4574df41a85b4114ccc67fc69a4b4c3fb49a75beafc124c5bf3f8a372f342474",
    "frozen_contained_analyzer": "3031a3b4088e1907e75bb6737addfb3594e38a8c10fa450af9544afee40e01c8",
    "frozen_contained_wrapper": "105c4523b3089bf4a94f5d96d9943139b6ed9c1ade7d866f5fb65f77b63eddb3",
    "adjudication_analyzer": "d48f1e422b4e2c50ed7ca78b559d051714b3eea7f7e17d66c2aab5675a1d5a42",
    "seed12_design": "fd5444d3415351826d3d5207f4c92d8fa5401757771187c30acd9217287955a4",
    "seed3_design": "4cb2f86d9da326af90649c3f7e2288540b056944910ac47333017d831b17429e",
    "seed3_preparation": "2e5055752dd55f012579c134b8cba872594414f0ef1cc07e59e17b53c9fc1a52",
    "raw_a_draws": "aaee5cd1d04b4420873906c623fbf84c7c0b25ecb1fb7adac55df6a9acac8a57",
    "failed_contained_summary": "44ef11a7bc389983681564f0cadec7e301a135319508f03fb2a6faf24b6e5199",
    "failed_contained_sensitivity": "9b1945a57032b7573966f55cb791c5d0a48f752e0b90ba07a798c55fa4bb578e",
    "failed_contained_contract": "79636bca6bb91241132f3aca5235c2df63d91cf06d9f8630071de257a7f68965",
    "failed_all_summary": "7f9417167f511f1463ee4b0e044113b749e8893c577ffd64d8d17af066091a14",
}
EXPECTED_PMT = [1.1545479515879176, 0.8661398590025138]
EXPECTED_SEED3_DRY_MANIFEST_SHA256 = (
    "d4e9868a3eea087425e57d7d360894e16b5f6b33b91a09b2de5a1115c2ba3297"
)
BOOTSTRAP_REPLICATES = 10000
BOOTSTRAP_SEED = 33082001
RAW_A_SEED = 33082002
CONVERGENCE_MIN = 0.999
BONFERRONI_LOWER = 0.008333333333333333
BONFERRONI_UPPER = 0.9916666666666667
CURVATURE_MAX = 0.05
HOLM_ALPHA = 0.05
POSITIONS = (-400.0, 0.0, 400.0)
ENERGIES = (452.334, 477.334, 502.334)
RESOLUTION_METRICS = ("sigma_E_over_E_rms", "sigma_E_over_E_central68")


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
    spec = importlib.util.spec_from_file_location("seed3_frozen_driver", DRIVER)
    if spec is None or spec.loader is None:
        raise ContractError("cannot load frozen mono-e driver")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def static_paths() -> dict[str, Path]:
    return {
        "driver": DRIVER,
        "frozen_all_analyzer": FROZEN_ALL_ANALYZER,
        "frozen_contained_analyzer": FROZEN_CONTAINED_ANALYZER,
        "frozen_contained_wrapper": FROZEN_CONTAINED_WRAPPER,
        "adjudication_analyzer": ADJUDICATION_ANALYZER,
        "seed12_design": SEED12_DESIGN,
        "seed3_design": SEED3_DESIGN,
        "seed3_preparation": SEED3_PREPARATION,
        "raw_a_draws": RAW_A_DRAWS,
        "failed_contained_summary": FAILED_CONTAINED_SUMMARY,
        "failed_contained_sensitivity": FAILED_CONTAINED_SENSITIVITY,
        "failed_contained_contract": FAILED_CONTAINED_CONTRACT,
        "failed_all_summary": FAILED_ALL_SUMMARY,
    }


def static_hashes() -> dict[str, str]:
    values = {label: sha256(path) for label, path in static_paths().items()}
    for label, expected in EXPECTED_HASHES.items():
        if values[label] != expected:
            raise ContractError(
                f"frozen {label} hash changed: {values[label]} != {expected}"
            )
    return values


def normalize_point_parameters(payload: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(payload)
    for key in ("gdls_override", "initializer", "macro", "parameters_file"):
        result.pop(key, None)
    return result


def normalized_rebased_text(path: Path, design_directory: Path) -> str:
    """Remove only the intentionally fresh design-root prefix from text artifacts."""
    text = path.read_text(encoding="utf-8")
    absolute = str(design_directory.resolve())
    text = text.replace(absolute, "<DESIGN_ROOT>")
    try:
        relative = str(design_directory.resolve().relative_to(PROJECT_ROOT.resolve()))
    except ValueError:
        relative = ""
    if relative:
        text = text.replace(relative, "<DESIGN_ROOT>")
    return text


def require_rebased_artifact_equal(
    old_path: Path,
    old_directory: Path,
    new_path: Path,
    new_directory: Path,
    label: str,
) -> None:
    if normalized_rebased_text(old_path, old_directory) != normalized_rebased_text(
        new_path, new_directory
    ):
        raise ContractError(f"seed3 {label} differs beyond fresh design paths")


def validate_design_transfer(driver: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    old = load_json(SEED12_DESIGN)
    new = load_json(SEED3_DESIGN)
    driver.verify_design(old, SEED12_DESIGN)
    driver.verify_design(new, SEED3_DESIGN)
    top_fields = (
        "schema_version",
        "r_eff_flat_wet_dry",
        "gdls_attenuation_scale",
        "gdls_attenuation_definition",
        "gdls_force_full_record_override",
        "gdls_full_record_override_loaded",
        "pmt_efficiency_corr_id0_id1",
    )
    if any(old.get(key) != new.get(key) for key in top_fields) or not (
        new.get("schema_version") == 3
        and new.get("r_eff_flat_wet_dry") == 0.56
        and new.get("gdls_attenuation_scale") == 2.0
        and new.get("pmt_efficiency_corr_id0_id1") == EXPECTED_PMT
        and len(old.get("points", [])) == len(new.get("points", [])) == 9
    ):
        raise ContractError("fresh seed3 design physics differs from exactcs seed1/2")
    for old_point, new_point in zip(old["points"], new["points"]):
        if old_point["id"] != new_point["id"]:
            raise ContractError("seed3 point order/id differs from seed1/2")
        old_parameters = normalize_point_parameters(
            load_json(Path(old_point["parameters_file"]))
        )
        new_parameters = normalize_point_parameters(
            load_json(Path(new_point["parameters_file"]))
        )
        if old_parameters != new_parameters:
            raise ContractError(f"seed3 physics parameters differ at {old_point['id']}")
        if Path(old_point["gdls_override"]).read_bytes() != Path(
            new_point["gdls_override"]
        ).read_bytes():
            raise ContractError(f"seed3 GdLS full-record bytes differ at {old_point['id']}")
        require_rebased_artifact_equal(
            Path(old_point["macro"]),
            SEED12_DESIGN.parent,
            Path(new_point["macro"]),
            SEED3_DESIGN.parent,
            f"source macro at {old_point['id']}",
        )
        require_rebased_artifact_equal(
            Path(old_point["initializer"]),
            SEED12_DESIGN.parent,
            Path(new_point["initializer"]),
            SEED3_DESIGN.parent,
            f"initializer at {old_point['id']}",
        )
    return old, new


def validate_manifest(
    manifest_path: Path,
    design_path: Path,
    design_sha: str,
    run_dir: Path,
    base_seed: int,
    require_complete: bool,
) -> tuple[dict[str, Any], set[int]]:
    manifest = load_json(manifest_path)
    if not (
        manifest.get("schema_version") == 3
        and Path(manifest.get("design", "")).resolve() == design_path.resolve()
        and manifest.get("design_sha256") == design_sha
        and int(manifest.get("base_seed", -1)) == base_seed
        and int(manifest.get("events_per_point", -1)) == 100000
        and int(manifest.get("jobs_per_run", -1)) == 24
        and len(manifest.get("runs", [])) == 9
    ):
        raise ContractError(f"manifest differs from frozen contract: {manifest_path}")
    design = load_json(design_path)
    point_by_index = {int(point["index"]): point for point in design["points"]}
    seeds: set[int] = set()
    statuses: set[str] = set()
    for row in manifest["runs"]:
        index = int(row.get("point_index", -1))
        if index not in point_by_index:
            raise ContractError("manifest point index mismatch")
        point = point_by_index[index]
        expected_seed = base_seed + index * 100000
        expected_output = (run_dir / point["id"] / "mono_e.root").resolve()
        if not (
            row.get("point") == point["id"]
            and int(row.get("events", -1)) == 100000
            and int(row.get("jobs", -1)) == 24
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
            raise ContractError(f"manifest seed/path/physics mismatch at point {index}")
        statuses.add(str(row.get("status")))
        for seed in range(expected_seed, expected_seed + 24):
            if seed in seeds:
                raise ContractError("duplicate worker seed within manifest")
            seeds.add(seed)
    allowed = {"complete", "skipped_complete"} if require_complete else {
        "dry_run",
        "complete",
        "skipped_complete",
        "pending",
        "running",
    }
    if not statuses <= allowed or (require_complete and not statuses <= {"complete", "skipped_complete"}):
        raise ContractError("manifest completion/status contract failed")
    if len(seeds) != 216:
        raise ContractError("manifest must contain 216 unique worker seeds")
    return manifest, seeds


def global_seed_collisions(seed3_seeds: set[int]) -> list[dict[str, Any]]:
    collisions: list[dict[str, Any]] = []
    own = (SEED3_RUN / "run_manifest.json").resolve()
    for path in (PROJECT_ROOT / "results/simulation").rglob("run_manifest.json"):
        if path.resolve() == own:
            continue
        try:
            payload = load_json(path)
        except (OSError, ValueError):
            continue
        overlap: set[int] = set()
        for row in payload.get("runs", []):
            if not isinstance(row, dict) or not isinstance(row.get("seed"), int):
                continue
            low = int(row["seed"])
            high = int(row.get("seed_last_worker", low))
            overlap.update(seed3_seeds.intersection(range(low, high + 1)))
        if overlap:
            collisions.append(
                {"manifest": str(path.resolve()), "seeds": sorted(overlap)}
            )
    return collisions


def runtime_snapshot(spec_groups: Sequence[Sequence[dict[str, Any]]]) -> dict[str, str]:
    paths: set[Path] = {
        SEED1_RUN / "run_manifest.json",
        SEED2_RUN / "run_manifest.json",
        SEED3_RUN / "run_manifest.json",
    }
    for specs in spec_groups:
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
        str(ADJUDICATION_ANALYZER),
        "-o",
        str(binary),
        *libs,
    ]
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    return command


def write_specs(path: Path, groups: Sequence[Sequence[dict[str, Any]]]) -> None:
    rows: list[str] = []
    for seed_index, specs in enumerate(groups, start=1):
        for spec in specs:
            rows.append(
                f"{seed_index}\t{float(spec['kinetic_energy_kev']):.15g}\t"
                f"{float(spec['vertex_global_mm'][0]):.15g}\t"
                f"{Path(spec['output']).resolve()}"
            )
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def invoke_backend(
    binary: Path,
    specs_path: Path,
    directory: Path,
    label: str,
) -> tuple[dict[str, Any], Path, Path, list[str]]:
    summary = directory / f"{label}.json"
    raw = directory / f"{label}.tsv"
    raw_a = directory / f"{label}_raw_a.tsv"
    command = [
        str(binary),
        "--specs",
        str(specs_path),
        "--output",
        str(summary),
        "--raw-bootstrap",
        str(raw),
        "--raw-a",
        str(raw_a),
        "--a-draws",
        str(RAW_A_DRAWS),
        "--bootstrap-replicates",
        str(BOOTSTRAP_REPLICATES),
        "--bootstrap-seed",
        str(BOOTSTRAP_SEED),
        "--raw-a-seed",
        str(RAW_A_SEED),
    ]
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    payload = load_json(summary)
    validate_backend(payload, raw, raw_a)
    return payload, raw, raw_a, command


def validate_backend(payload: dict[str, Any], raw: Path, raw_a: Path) -> None:
    bootstrap = payload.get("bootstrap", {})
    raw_a_payload = payload.get("raw_a_pooled_validation", {})
    if not (
        payload.get("study")
        == "prospective_seed3_truth_contained_adjudication_backend"
        and payload.get("selection_predicate")
        == "abs(scintEdep - kinetic_energy_kev/1000.0) <= 0.001 MeV"
        and payload.get("quantiles") == "type-7"
        and len(payload.get("sample_counts", [])) == 27
        and bootstrap.get("requested") == BOOTSTRAP_REPLICATES
        and bootstrap.get("seed") == BOOTSTRAP_SEED
        and raw_a_payload.get("requested") == 500
        and raw_a_payload.get("seed") == RAW_A_SEED
        and payload.get("pool_count_contract", {}).get(
            "pooled_histograms_are_exact_binwise_sums"
        )
        is True
    ):
        raise ContractError("adjudication backend output contract mismatch")
    if sum(1 for _ in raw.open(encoding="utf-8")) != BOOTSTRAP_REPLICATES + 1:
        raise ContractError("raw adjudication TSV row count mismatch")
    if sum(1 for _ in raw_a.open(encoding="utf-8")) != 501:
        raise ContractError("raw-a TSV row count mismatch")
    for row in payload["sample_counts"]:
        zero_fields = (
            "nonfinite_scint_edep_entries",
            "nonfinite_mcke_entries",
            "mcke_mismatch_entries",
            "negative_mcpecount_entries",
            "malformed_pmt_vector_entries",
            "pmt_sum_mismatch_entries",
            "unknown_pmt_id_occurrences",
            "excluded_edep_above_ekin_by_more_than_1kev_entries",
        )
        if not (
            int(row["total"]) == 100000
            and int(row["contained"]) + int(row["excluded"]) == 100000
            and int(row["contained_histogram_entries"]) == int(row["contained"])
            and int(row["finite_excluded_deficit_entries"]) == int(row["excluded"])
            and all(int(row[field]) == 0 for field in zero_fields)
            and row["accounting_and_event_integrity_pass"] is True
        ):
            raise ContractError("adjudication event accounting/integrity failed")


@functools.lru_cache(maxsize=None)
def fisher_probability_ordering_two_sided(
    success_a: int, total_a: int, success_b: int, total_b: int
) -> float:
    if not (
        0 <= success_a <= total_a
        and 0 <= success_b <= total_b
        and total_a > 0
        and total_b > 0
    ):
        raise ContractError("invalid Fisher table")
    successes = success_a + success_b
    failures = total_a + total_b - successes
    total = total_a + total_b
    lower = max(0, total_a - failures)
    upper = min(total_a, successes)
    weight = math.comb(successes, lower) * math.comb(failures, total_a - lower)
    weights = [weight]
    for value in range(lower, upper):
        numerator = weight * (successes - value) * (total_a - value)
        denominator = (value + 1) * (failures - total_a + value + 1)
        quotient, remainder = divmod(numerator, denominator)
        if remainder:
            raise ContractError("non-integral exact hypergeometric recurrence")
        weight = quotient
        weights.append(weight)
    observed_weight = weights[success_a - lower]
    tolerance_denominator = 10**12
    selected_weight = sum(
        value
        for value in weights
        if value * tolerance_denominator
        <= observed_weight * (tolerance_denominator + 1)
    )
    probability = selected_weight / math.comb(total, total_a)
    return min(1.0, probability)


def holm_adjust(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(
        enumerate(records), key=lambda item: (float(item[1]["raw_p"]), item[0])
    )
    adjusted = [0.0] * len(records)
    running = 0.0
    for rank, (index, record) in enumerate(ordered, start=1):
        value = min(1.0, (len(records) - rank + 1) * float(record["raw_p"]))
        running = max(running, value)
        adjusted[index] = running
    result = copy.deepcopy(records)
    rank_by_index = {index: rank for rank, (index, _) in enumerate(ordered, start=1)}
    for index, record in enumerate(result):
        record["holm_rank"] = rank_by_index[index]
        record["holm_adjusted_p"] = adjusted[index]
        record["reject_at_fwer_0p05"] = adjusted[index] <= HOLM_ALPHA
    return result


def count_index(payload: dict[str, Any], seed_index: int) -> dict[tuple[float, float], tuple[int, int]]:
    return {
        (float(row["x_mm"]), float(row["kinetic_energy_kev"])): (
            int(row["contained"]),
            int(row["total"]),
        )
        for row in payload["sample_counts"]
        if int(row["seed_index"]) == seed_index
    }


def containment_tests(
    first: dict[tuple[float, float], tuple[int, int]],
    second: dict[tuple[float, float], tuple[int, int]],
    label: str,
) -> dict[str, Any]:
    raw: list[dict[str, Any]] = []
    for key in sorted(first):
        success_a, total_a = first[key]
        success_b, total_b = second[key]
        p_a = success_a / total_a
        p_b = success_b / total_b
        old_se = math.sqrt(
            p_a * (1.0 - p_a) / total_a + p_b * (1.0 - p_b) / total_b
        )
        raw.append(
            {
                "x_mm": key[0],
                "kinetic_energy_kev": key[1],
                "first_contained": success_a,
                "first_total": total_a,
                "second_contained": success_b,
                "second_total": total_b,
                "first_fraction": p_a,
                "second_fraction": p_b,
                "absolute_difference": abs(p_b - p_a),
                "old_three_se_limit": 3.0 * old_se,
                "old_three_se_pass": abs(p_b - p_a) <= 3.0 * old_se,
                "raw_p": fisher_probability_ordering_two_sided(
                    success_a, total_a, success_b, total_b
                ),
            }
        )
    adjusted = holm_adjust(raw)
    return {
        "label": label,
        "fisher_definition": (
            "conditional hypergeometric probability-ordering two-sided; sum tables "
            "with P<=Pobs*(1+1e-12), capped at one"
        ),
        "multiplicity": "Holm step-down FWER 0.05 over nine coordinates",
        "old_three_se_definition": (
            "unpooled plug-in sqrt[pA(1-pA)/NA+pB(1-pB)/NB]"
        ),
        "comparisons": adjusted,
        "fisher_holm_pass": not any(row["reject_at_fwer_0p05"] for row in adjusted),
        "old_three_se_pass": all(row["old_three_se_pass"] for row in adjusted),
        "pass": not any(row["reject_at_fwer_0p05"] for row in adjusted)
        and all(row["old_three_se_pass"] for row in adjusted),
    }


def response_sets(payload: dict[str, Any]) -> dict[str, dict[float, dict[str, Any]]]:
    return {
        label: {float(row["x_mm"]): row for row in value["positions"]}
        for label, value in payload["nominal_response_sets"].items()
    }


def bootstrap_position_index(payload: dict[str, Any]) -> dict[float, dict[str, Any]]:
    return {float(row["x_mm"]): row for row in payload["bootstrap"]["positions"]}


def resolution_closure(payload: dict[str, Any], first_label: str, second_label: str) -> dict[str, Any]:
    sets = response_sets(payload)
    bootstrap = bootstrap_position_index(payload)
    comparisons: list[dict[str, Any]] = []
    for x_mm in POSITIONS:
        for metric in RESOLUTION_METRICS:
            first = float(sets[first_label][x_mm][metric])
            second = float(sets[second_label][x_mm][metric])
            se_key = "rms" if metric.endswith("rms") else "central68"
            first_se = float(
                bootstrap[x_mm]["resolution_bootstrap_standard_errors"][first_label][se_key]
            )
            second_se = float(
                bootstrap[x_mm]["resolution_bootstrap_standard_errors"][second_label][se_key]
            )
            combined = math.hypot(first_se, second_se)
            relative = abs(second - first) / first
            allowed = max(0.01, 2.0 * combined / first)
            comparisons.append(
                {
                    "x_mm": x_mm,
                    "metric": metric,
                    "first": first,
                    "second": second,
                    "first_bootstrap_se": first_se,
                    "second_bootstrap_se": second_se,
                    "combined_bootstrap_se": combined,
                    "absolute_relative_difference": relative,
                    "allowed_relative_difference": allowed,
                    "pass": relative <= allowed,
                }
            )
    return {
        "first": first_label,
        "second": second_label,
        "each_seed_or_pool_uses_its_own_slope": True,
        "criterion": "relative difference <= max(1%,2*combined bootstrap SE/first)",
        "comparisons": comparisons,
        "pass": all(row["pass"] for row in comparisons),
    }


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    bootstrap = payload["bootstrap"]
    positions = bootstrap_position_index(payload)
    sets = response_sets(payload)
    convergence = float(bootstrap["convergence_fraction"])
    homogeneity_rows = []
    pool_rows = []
    for x_mm in POSITIONS:
        interval = positions[x_mm]["seed3_minus_seed2_signed_curvature_interval"]
        homogeneity_rows.append(
            {
                "x_mm": x_mm,
                "central_interval": interval,
                "contains_zero": float(interval[0]) <= 0.0 <= float(interval[1]),
            }
        )
        point = float(sets["seed2_seed3_pool"][x_mm]["absolute_curvature"])
        upper = float(positions[x_mm]["pooled_absolute_curvature_q0p991667"])
        pool_rows.append(
            {
                "x_mm": x_mm,
                "absolute_curvature_point": point,
                "absolute_curvature_q0p991667": upper,
                "point_pass": point <= CURVATURE_MAX,
                "multiplicity_quantile_pass": upper <= CURVATURE_MAX,
                "pass": point <= CURVATURE_MAX and upper <= CURVATURE_MAX,
            }
        )
    seed1_counts = count_index(payload, 1)
    seed2_counts = count_index(payload, 2)
    seed3_counts = count_index(payload, 3)
    pool_counts = {
        key: (
            seed2_counts[key][0] + seed3_counts[key][0],
            seed2_counts[key][1] + seed3_counts[key][1],
        )
        for key in seed2_counts
    }
    containment_23 = containment_tests(seed2_counts, seed3_counts, "seed2_vs_seed3")
    closure_23 = resolution_closure(payload, "seed2", "seed3")
    homogeneity_pass = bool(
        convergence >= CONVERGENCE_MIN
        and int(bootstrap["successful"]) >= 9990
        and all(row["contains_zero"] for row in homogeneity_rows)
        and containment_23["pass"]
        and closure_23["pass"]
    )
    containment_1pool = containment_tests(
        seed1_counts, pool_counts, "seed1_vs_seed2_seed3_pool"
    )
    closure_1pool = resolution_closure(payload, "seed1", "seed2_seed3_pool")
    pool_pass = bool(
        all(row["pass"] for row in pool_rows)
        and containment_1pool["pass"]
        and closure_1pool["pass"]
        and int(payload["raw_a_pooled_validation"]["successful"]) == 500
    )
    return {
        "prospective_contract_frozen_before_seed3_generation": True,
        "bootstrap_convergence": {
            "minimum_fraction": CONVERGENCE_MIN,
            "minimum_successful": 9990,
            "observed_fraction": convergence,
            "observed_successful": int(bootstrap["successful"]),
            "pass": convergence >= CONVERGENCE_MIN
            and int(bootstrap["successful"]) >= 9990,
        },
        "seed2_seed3_signed_curvature_homogeneity": {
            "bootstrap_replicates": BOOTSTRAP_REPLICATES,
            "bonferroni_three_position_type7_interval_probabilities": [
                BONFERRONI_LOWER,
                BONFERRONI_UPPER,
            ],
            "positions": homogeneity_rows,
            "pass": all(row["contains_zero"] for row in homogeneity_rows),
        },
        "seed2_seed3_containment_homogeneity": containment_23,
        "seed2_seed3_resolution_closure": closure_23,
        "pool_eligibility": {
            "all_seed2_seed3_homogeneity_gates_required": True,
            "pass": homogeneity_pass,
        },
        "pooled_curvature_adequacy": {
            "maximum": CURVATURE_MAX,
            "point_and_q0p991667_required": True,
            "positions": pool_rows,
            "pass": all(row["pass"] for row in pool_rows),
        },
        "seed1_vs_pool_containment": containment_1pool,
        "seed1_vs_pool_resolution_closure": closure_1pool,
        "pool_validation": {
            "computed_even_if_homogeneity_fails": True,
            "eligible_as_validation_reference": homogeneity_pass and pool_pass,
            "pooled_resolution_quoted": False,
            "pass": pool_pass,
        },
        "final_quality_gate": {
            "pass": homogeneity_pass and pool_pass,
            "failed_pool_is_unquoted": True,
        },
    }


def require_output_absent(path: Path = OUTPUT_DIR) -> None:
    if path.exists():
        raise ContractError(f"seed3 adjudication output exists; never overwrite: {path}")


def validate_contract(require_complete: bool) -> dict[str, Any]:
    wrapper_sha = sha256(SCRIPT)
    frozen = static_hashes()
    driver = load_driver()
    old_design, new_design = validate_design_transfer(driver)
    manifests = []
    seed_sets = []
    for manifest_path, design_path, design_sha, run_dir, base_seed in (
        (SEED1_RUN / "run_manifest.json", SEED12_DESIGN, EXPECTED_HASHES["seed12_design"], SEED1_RUN, 46082001),
        (SEED2_RUN / "run_manifest.json", SEED12_DESIGN, EXPECTED_HASHES["seed12_design"], SEED2_RUN, 56082001),
        (SEED3_RUN / "run_manifest.json", SEED3_DESIGN, EXPECTED_HASHES["seed3_design"], SEED3_RUN, 66082001),
    ):
        manifest, seeds = validate_manifest(
            manifest_path, design_path, design_sha, run_dir, base_seed, require_complete
        )
        manifests.append(manifest)
        seed_sets.append(seeds)
    if any(seed_sets[left] & seed_sets[right] for left in range(3) for right in range(left + 1, 3)):
        raise ContractError("seed1/2/3 worker seed sets overlap")
    collisions = global_seed_collisions(seed_sets[2])
    if collisions:
        raise ContractError(f"seed3 has global worker seed collisions: {collisions}")
    failed = load_json(FAILED_CONTAINED_SUMMARY)
    preparation = load_json(SEED3_PREPARATION)
    if not (
        failed.get("final_quality_gate", {}).get("pass") is False
        and failed.get("status") == "quality_gate_failed"
        and failed.get("seed1_primary", {}).get("fitted_a") == 0
        and failed.get("seed1_primary", {}).get("bootstrap", {}).get(
            "raw_fitted_a_draw_count"
        )
        == 500
        and failed.get("provenance", {}).get("frozen_input_hashes", {}).get(
            "raw_draws"
        )
        == EXPECTED_HASHES["raw_a_draws"]
        and load_json(FAILED_CONTAINED_CONTRACT).get("status")
        == "production_complete_quality_gate_failed"
    ):
        raise ContractError("immutable failed contained artifact status changed")
    prepared_dry = preparation.get("dry_run_manifest", {})
    if not (
        preparation.get("status")
        == "prospective_seed3_design_frozen_before_any_seed3_physics"
        and prepared_dry.get("sha256") == EXPECTED_SEED3_DRY_MANIFEST_SHA256
        and prepared_dry.get("all_statuses") == "dry_run"
        and prepared_dry.get("root_files_present") is False
    ):
        raise ContractError("hash-locked seed3 preparation does not pin dry manifest")
    if frozen != static_hashes() or wrapper_sha != sha256(SCRIPT):
        raise ContractError("source/input changed during seed3 preflight")
    return {
        "driver": driver,
        "old_design": old_design,
        "new_design": new_design,
        "manifests": manifests,
        "seed_sets": seed_sets,
        "static_hashes": frozen,
        "wrapper_sha256": wrapper_sha,
        "failed_contained_payload": failed,
        "all_complete": all(
            {str(row.get("status")) for row in manifest["runs"]}
            <= {"complete", "skipped_complete"}
            for manifest in manifests
        ),
    }


def preflight_payload(validated: dict[str, Any]) -> dict[str, Any]:
    seed3_manifest = SEED3_RUN / "run_manifest.json"
    return {
        "schema_version": 1,
        "status": "ready" if validated["all_complete"] else "waiting_for_seed3_mc",
        "contract_timing": (
            "created after the immutable seed1/seed2 failure and frozen before any "
            "seed3 ROOT generation or inspection"
        ),
        "selection_predicate_inherited_without_scan": (
            "abs(scintEdep - kinetic_energy_kev/1000.0) <= 0.001 MeV"
        ),
        "seed3": {
            "design": str(SEED3_DESIGN),
            "design_sha256": EXPECTED_HASHES["seed3_design"],
            "run_directory": str(SEED3_RUN),
            "base_seed": 66082001,
            "worker_seed_count": len(validated["seed_sets"][2]),
            "global_seed_collisions": [],
            "root_files_present": any(SEED3_RUN.rglob("*.root")),
            "dry_manifest_sha256": sha256(seed3_manifest),
            "dry_manifest_statuses": sorted(
                {str(row.get("status")) for row in validated["manifests"][2]["runs"]}
            ),
        },
        "adjudication": {
            "bootstrap_replicates": BOOTSTRAP_REPLICATES,
            "convergence_minimum": CONVERGENCE_MIN,
            "signed_curvature_bonferroni_interval": [
                BONFERRONI_LOWER,
                BONFERRONI_UPPER,
            ],
            "fisher_holm_fwer": HOLM_ALPHA,
            "old_three_se_also_required": True,
            "pool_computed_even_if_ineligible_but_never_quoted": True,
        },
        "immutable_failed_artifacts": {
            "all_event_summary": {
                "path": str(FAILED_ALL_SUMMARY),
                "sha256": EXPECTED_HASHES["failed_all_summary"],
            },
            "contained_summary": {
                "path": str(FAILED_CONTAINED_SUMMARY),
                "sha256": EXPECTED_HASHES["failed_contained_summary"],
            },
            "contained_contract": {
                "path": str(FAILED_CONTAINED_CONTRACT),
                "sha256": EXPECTED_HASHES["failed_contained_contract"],
            },
        },
        "frozen_sources": validated["static_hashes"],
        "wrapper_sha256": validated["wrapper_sha256"],
        "output_directory": str(OUTPUT_DIR),
        "output_absent": not OUTPUT_DIR.exists(),
        "ready_for_production": validated["all_complete"] and not OUTPUT_DIR.exists(),
    }


def validate_frozen_preflight(
    validated: dict[str, Any],
    expected_sha256: str,
    preflight_path: Path = PREFLIGHT_PATH,
) -> tuple[dict[str, Any], str]:
    if len(expected_sha256) != 64 or any(
        character not in "0123456789abcdef" for character in expected_sha256
    ):
        raise ContractError("run requires a lowercase 64-hex preflight SHA-256")
    if not preflight_path.is_file():
        raise ContractError("frozen preflight artifact is missing")
    actual_sha256 = sha256(preflight_path)
    if actual_sha256 != expected_sha256:
        raise ContractError(
            f"frozen preflight SHA mismatch: {actual_sha256} != {expected_sha256}"
        )
    payload = load_json(preflight_path)
    seed3 = payload.get("seed3", {})
    adjudication = payload.get("adjudication", {})
    if not (
        payload.get("schema_version") == 1
        and payload.get("status") == "waiting_for_seed3_mc"
        and payload.get("selection_predicate_inherited_without_scan")
        == "abs(scintEdep - kinetic_energy_kev/1000.0) <= 0.001 MeV"
        and payload.get("frozen_sources") == validated["static_hashes"]
        and payload.get("wrapper_sha256") == validated["wrapper_sha256"]
        and seed3.get("design_sha256") == EXPECTED_HASHES["seed3_design"]
        and seed3.get("base_seed") == 66082001
        and seed3.get("worker_seed_count") == 216
        and seed3.get("global_seed_collisions") == []
        and seed3.get("root_files_present") is False
        and seed3.get("dry_manifest_sha256")
        == EXPECTED_SEED3_DRY_MANIFEST_SHA256
        and seed3.get("dry_manifest_statuses") == ["dry_run"]
        and adjudication.get("bootstrap_replicates") == BOOTSTRAP_REPLICATES
        and adjudication.get("convergence_minimum") == CONVERGENCE_MIN
        and adjudication.get("signed_curvature_bonferroni_interval")
        == [BONFERRONI_LOWER, BONFERRONI_UPPER]
        and adjudication.get("fisher_holm_fwer") == HOLM_ALPHA
        and adjudication.get("old_three_se_also_required") is True
        and adjudication.get("pool_computed_even_if_ineligible_but_never_quoted")
        is True
        and payload.get("output_absent") is True
        and payload.get("ready_for_production") is False
    ):
        raise ContractError("frozen preflight content does not match adjudication contract")
    return payload, actual_sha256


def run_production(validated: dict[str, Any], expected_preflight_sha256: str) -> None:
    require_output_absent()
    if not validated["all_complete"]:
        raise ContractError("seed1/2/3 must all be 9/9 complete")
    frozen_preflight, preflight_sha256 = validate_frozen_preflight(
        validated, expected_preflight_sha256
    )
    driver = validated["driver"]
    specs = [
        driver.verified_complete_specs(validated["old_design"], SEED12_DESIGN, SEED1_RUN),
        driver.verified_complete_specs(validated["old_design"], SEED12_DESIGN, SEED2_RUN),
        driver.verified_complete_specs(validated["new_design"], SEED3_DESIGN, SEED3_RUN),
    ]
    driver.assert_independent_seed_ranges(
        [("seed1", specs[0]), ("seed2", specs[1]), ("seed3", specs[2])]
    )
    initial_runtime = runtime_snapshot(specs)
    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".seed3_adj_staging_", dir=OUTPUT_DIR.parent))
    published = False
    final_pass = False
    try:
        with tempfile.TemporaryDirectory(prefix="md_seed3_adjudication_") as raw_dir:
            temporary = Path(raw_dir)
            binary = temporary / "adjudicate_truth_contained_seed3"
            compile_command = compile_analyzer(binary)
            if static_hashes() != validated["static_hashes"] or sha256(SCRIPT) != validated["wrapper_sha256"]:
                raise ContractError("source changed while compiling adjudication backend")
            specs_path = temporary / "specs.tsv"
            write_specs(specs_path, specs)
            first, raw_first, raw_a_first, backend_command = invoke_backend(
                binary, specs_path, temporary, "first"
            )
            replay, raw_replay, raw_a_replay, _ = invoke_backend(
                binary, specs_path, temporary, "replay"
            )
            if not (
                json.dumps(first, sort_keys=True) == json.dumps(replay, sort_keys=True)
                and raw_first.read_bytes() == raw_replay.read_bytes()
                and raw_a_first.read_bytes() == raw_a_replay.read_bytes()
            ):
                raise ContractError("fresh-process adjudication replay mismatch")
            shutil.copyfile(raw_first, staging / RAW_BOOTSTRAP_NAME)
            shutil.copyfile(raw_a_first, staging / RAW_A_NAME)
            binary_sha = sha256(binary)
        final_specs = [
            driver.verified_complete_specs(validated["old_design"], SEED12_DESIGN, SEED1_RUN),
            driver.verified_complete_specs(validated["old_design"], SEED12_DESIGN, SEED2_RUN),
            driver.verified_complete_specs(validated["new_design"], SEED3_DESIGN, SEED3_RUN),
        ]
        final_runtime = runtime_snapshot(final_specs)
        if final_runtime != initial_runtime:
            raise ContractError("manifest/ROOT/RAT/design input changed during adjudication")
        if static_hashes() != validated["static_hashes"] or sha256(SCRIPT) != validated["wrapper_sha256"]:
            raise ContractError("source/input changed during adjudication")
        gates = evaluate(first)
        final_pass = bool(gates["final_quality_gate"]["pass"])
        raw_hash = sha256(staging / RAW_BOOTSTRAP_NAME)
        raw_a_hash = sha256(staging / RAW_A_NAME)
        predecessor = validated["failed_contained_payload"]
        summary = {
            "schema_version": 1,
            "study": "prospective_seed3_truth_contained_adjudication",
            "status": "quality_gate_pass" if final_pass else "quality_gate_failed",
            "contract_timing": (
                "rules frozen after seed1/seed2 failed artifact and before any seed3 "
                "ROOT generation/inspection"
            ),
            "primary_interpretation": (
                "seed1 remains the primary fixed-x truth-contained estimate; seed2+3 "
                "is a validation pool only if every prospective homogeneity gate passes"
            ),
            "immutable_quoted_seed1_primary": {
                "status": (
                    "semantic copy from the hash-locked frozen predecessor; seed3 "
                    "adjudication can validate but never replace this primary"
                ),
                "predecessor_summary_sha256": EXPECTED_HASHES[
                    "failed_contained_summary"
                ],
                "source_raw_a_draws_sha256": EXPECTED_HASHES["raw_a_draws"],
                "quoted_result": predecessor["quoted_result"],
                "uncertainty_scope": predecessor["uncertainty_scope"],
                "seed1_primary": predecessor["seed1_primary"],
            },
            "backend": first,
            "gates": gates,
            "raw_artifacts": {
                "bootstrap": {
                    "path": str(OUTPUT_DIR / RAW_BOOTSTRAP_NAME),
                    "sha256": raw_hash,
                    "rows": BOOTSTRAP_REPLICATES,
                },
                "pooled_raw_a": {
                    "status": "validation_diagnostic_unquoted",
                    "path": str(OUTPUT_DIR / RAW_A_NAME),
                    "sha256": raw_a_hash,
                    "rows": 500,
                    "source_draws_sha256": EXPECTED_HASHES["raw_a_draws"],
                    "cannot_replace_immutable_seed1_primary_envelope": True,
                },
                "fresh_process_replay_byte_identical": True,
            },
            "immutable_predecessors": {
                "all_event_failure": {
                    "path": str(FAILED_ALL_SUMMARY),
                    "sha256": EXPECTED_HASHES["failed_all_summary"],
                    "preserved": True,
                },
                "contained_seed1_seed2_failure": {
                    "path": str(FAILED_CONTAINED_SUMMARY),
                    "sha256": EXPECTED_HASHES["failed_contained_summary"],
                    "preserved": True,
                },
                "contained_a011_sensitivity": {
                    "path": str(FAILED_CONTAINED_SENSITIVITY),
                    "sha256": EXPECTED_HASHES["failed_contained_sensitivity"],
                    "preserved": True,
                },
            },
            "limitations": {
                "truth_selection_available_in_real_data": False,
                "global_or_position_interpolated_resolution": False,
                "absolute_containment_efficiency_threshold_used": False,
            },
            "provenance": {
                "wrapper_sha256": validated["wrapper_sha256"],
                "analyzer_sha256": EXPECTED_HASHES["adjudication_analyzer"],
                "compiled_binary_sha256": binary_sha,
                "compile_command": compile_command,
                "backend_command": backend_command,
                "static_hashes": validated["static_hashes"],
                "runtime_input_hashes": initial_runtime,
                "runtime_input_hashes_before_after_identical": True,
                "frozen_preflight": {
                    "path": str(PREFLIGHT_PATH),
                    "sha256": preflight_sha256,
                    "content": frozen_preflight,
                },
            },
        }
        sensitivity = {
            "schema_version": 1,
            "status": "diagnostic_not_primary",
            "fitted_a": 0.11,
            "pooled_response": first["nominal_response_sets"][
                "pool_fixed_a_0p11_sensitivity"
            ],
            "interpretation": (
                "fixed-a=.11 pooled sensitivity only; immutable primary nominal remains "
                "the predecessor seed1 a=0 result and its predecessor raw-a500 envelope"
            ),
            "predecessor_sensitivity_sha256": EXPECTED_HASHES[
                "failed_contained_sensitivity"
            ],
        }
        write_json(staging / SUMMARY_NAME, summary)
        write_json(staging / SENSITIVITY_NAME, sensitivity)
        contract = {
            "schema_version": 1,
            "status": (
                "production_complete_quality_gate_pass"
                if final_pass
                else "production_complete_quality_gate_failed"
            ),
            "no_overwrite": True,
            "summary": {
                "path": str(OUTPUT_DIR / SUMMARY_NAME),
                "sha256": sha256(staging / SUMMARY_NAME),
                "quality_gate_pass": final_pass,
            },
            "raw_bootstrap_sha256": raw_hash,
            "raw_a_sha256": raw_a_hash,
            "sensitivity_sha256": sha256(staging / SENSITIVITY_NAME),
            "wrapper_sha256": validated["wrapper_sha256"],
            "preflight_sha256": preflight_sha256,
        }
        write_json(staging / CONTRACT_NAME, contract)
        final_final_specs = [
            driver.verified_complete_specs(
                validated["old_design"], SEED12_DESIGN, SEED1_RUN
            ),
            driver.verified_complete_specs(
                validated["old_design"], SEED12_DESIGN, SEED2_RUN
            ),
            driver.verified_complete_specs(
                validated["new_design"], SEED3_DESIGN, SEED3_RUN
            ),
        ]
        if runtime_snapshot(final_final_specs) != initial_runtime:
            raise ContractError("runtime input changed while writing adjudication output")
        if (
            static_hashes() != validated["static_hashes"]
            or sha256(SCRIPT) != validated["wrapper_sha256"]
            or sha256(PREFLIGHT_PATH) != preflight_sha256
        ):
            raise ContractError("source/preflight changed while writing output")
        require_output_absent()
        staging.rename(OUTPUT_DIR)
        published = True
    finally:
        if not published and staging.exists():
            shutil.rmtree(staging)
    if not final_pass:
        raise ContractError("seed3 adjudication quality gate failed; artifact preserved")


def expect_error(callback: Any, phrase: str) -> None:
    try:
        callback()
    except ContractError as error:
        if phrase not in str(error):
            raise AssertionError((phrase, str(error))) from error
    else:
        raise AssertionError(f"expected ContractError containing {phrase!r}")


def run_self_test() -> None:
    validated = validate_contract(require_complete=False)
    driver = validated["driver"]
    validate_design_transfer(driver)
    _, seed3_seeds = validate_manifest(
        SEED3_RUN / "run_manifest.json",
        SEED3_DESIGN,
        EXPECTED_HASHES["seed3_design"],
        SEED3_RUN,
        66082001,
        False,
    )
    if len(seed3_seeds) != 216 or global_seed_collisions(seed3_seeds):
        raise AssertionError("seed3 dry-manifest global seed audit failed")
    with tempfile.TemporaryDirectory(prefix="md_seed3_adj_selftest_") as raw_dir:
        temporary = Path(raw_dir)
        binary = temporary / "backend"
        compile_analyzer(binary)
        first_summary = temporary / "first.json"
        first_raw = temporary / "first.tsv"
        first_raw_a = temporary / "first_raw_a.tsv"
        second_summary = temporary / "second.json"
        second_raw = temporary / "second.tsv"
        second_raw_a = temporary / "second_raw_a.tsv"
        subprocess.run(
            [
                str(binary),
                "--self-test-output",
                str(first_summary),
                str(first_raw),
                str(first_raw_a),
            ],
            check=True,
        )
        subprocess.run(
            [
                str(binary),
                "--self-test-output",
                str(second_summary),
                str(second_raw),
                str(second_raw_a),
            ],
            check=True,
        )
        if not (
            first_summary.read_bytes() == second_summary.read_bytes()
            and first_raw.read_bytes() == second_raw.read_bytes()
            and first_raw_a.read_bytes() == second_raw_a.read_bytes()
        ):
            raise AssertionError("fresh-process synthetic replay mismatch")
        payload = load_json(first_summary)
        validate_backend(payload, first_raw, first_raw_a)
        if evaluate(payload)["final_quality_gate"]["pass"] is not True:
            raise AssertionError("positive synthetic adjudication failed")

        bad_accounting = copy.deepcopy(payload)
        bad_accounting["sample_counts"][0]["mcke_mismatch_entries"] = 1
        expect_error(
            lambda: validate_backend(bad_accounting, first_raw, first_raw_a),
            "accounting/integrity",
        )

        bad_convergence = copy.deepcopy(payload)
        bad_convergence["bootstrap"]["successful"] = 9989
        bad_convergence["bootstrap"]["convergence_fraction"] = 0.9989
        if evaluate(bad_convergence)["pool_eligibility"]["pass"] is not False:
            raise AssertionError("bootstrap-convergence negative did not fail")

        bad_homogeneity = copy.deepcopy(payload)
        bad_homogeneity["bootstrap"]["positions"][0][
            "seed3_minus_seed2_signed_curvature_interval"
        ] = [0.01, 0.02]
        if evaluate(bad_homogeneity)["pool_eligibility"]["pass"] is not False:
            raise AssertionError("curvature homogeneity negative did not fail")
        bad_pool = copy.deepcopy(payload)
        bad_pool["bootstrap"]["positions"][0][
            "pooled_absolute_curvature_q0p991667"
        ] = 0.051
        if evaluate(bad_pool)["pooled_curvature_adequacy"]["pass"] is not False:
            raise AssertionError("pooled multiplicity negative did not fail")
        bad_pool_point = copy.deepcopy(payload)
        bad_pool_point["nominal_response_sets"]["seed2_seed3_pool"]["positions"][0][
            "absolute_curvature"
        ] = 0.051
        if evaluate(bad_pool_point)["pooled_curvature_adequacy"]["pass"] is not False:
            raise AssertionError("pooled point-curvature negative did not fail")
        bad_resolution = copy.deepcopy(payload)
        bad_resolution["nominal_response_sets"]["seed3"]["positions"][0][
            "sigma_E_over_E_rms"
        ] *= 1.2
        if evaluate(bad_resolution)["seed2_seed3_resolution_closure"]["pass"] is not False:
            raise AssertionError("resolution-closure negative did not fail")
        bad_primary_closure = copy.deepcopy(payload)
        bad_primary_closure["nominal_response_sets"]["seed2_seed3_pool"][
            "positions"
        ][0]["sigma_E_over_E_central68"] *= 1.2
        if evaluate(bad_primary_closure)["seed1_vs_pool_resolution_closure"][
            "pass"
        ] is not False:
            raise AssertionError("seed1-vs-pool closure negative did not fail")
        bad_containment = copy.deepcopy(payload)
        for row in bad_containment["sample_counts"]:
            if int(row["seed_index"]) == 3 and float(row["x_mm"]) == -400.0 and float(row["kinetic_energy_kev"]) == 452.334:
                row["contained"] = 98000
                row["excluded"] = 2000
        containment_gate = evaluate(bad_containment)[
            "seed2_seed3_containment_homogeneity"
        ]
        if containment_gate["pass"] is not False:
            raise AssertionError("Fisher-Holm/three-SE negative did not fail")

        fisher_known = fisher_probability_ordering_two_sided(1, 10, 11, 14)
        if abs(fisher_known - 0.0027594561852200836) > 1e-12:
            raise AssertionError(("known Fisher mismatch", fisher_known))
        frozen_fisher = fisher_probability_ordering_two_sided(
            99640, 100000, 99717, 100000
        )
        swapped_fisher = fisher_probability_ordering_two_sided(
            99717, 100000, 99640, 100000
        )
        if not (
            abs(frozen_fisher - 0.002655027194031943) <= 1e-15
            and frozen_fisher == swapped_fisher
        ):
            raise AssertionError(
                ("large-table exact Fisher row-swap mismatch", frozen_fisher, swapped_fisher)
            )
        holm = holm_adjust([{"raw_p": 0.01}, {"raw_p": 0.03}, {"raw_p": 0.04}])
        if [round(row["holm_adjusted_p"], 12) for row in holm] != [0.03, 0.06, 0.06]:
            raise AssertionError("known Holm adjustment mismatch")
        counts = count_index(payload, 2)
        other = count_index(payload, 3)
        if any(counts[key][0] + other[key][0] != 199200 for key in counts):
            raise AssertionError("synthetic exact pool count sum failed")

        old_artifact_dir = temporary / "old_artifact"
        new_artifact_dir = temporary / "new_artifact"
        old_artifact_dir.mkdir()
        new_artifact_dir.mkdir()
        old_artifact = old_artifact_dir / "artifact.mac"
        new_artifact = new_artifact_dir / "artifact.mac"
        old_artifact.write_text(
            f"/control/execute {old_artifact_dir}/same.mac\n", encoding="utf-8"
        )
        new_artifact.write_text(
            f"/control/execute {new_artifact_dir}/same.mac\n", encoding="utf-8"
        )
        require_rebased_artifact_equal(
            old_artifact,
            old_artifact_dir,
            new_artifact,
            new_artifact_dir,
            "synthetic artifact",
        )
        new_artifact.write_text(
            f"/control/execute {new_artifact_dir}/changed.mac\n", encoding="utf-8"
        )
        expect_error(
            lambda: require_rebased_artifact_equal(
                old_artifact,
                old_artifact_dir,
                new_artifact,
                new_artifact_dir,
                "synthetic artifact",
            ),
            "differs beyond fresh design paths",
        )

        seed3_manifest = load_json(SEED3_RUN / "run_manifest.json")
        for label, mutation, phrase in (
            (
                "bad_seed",
                lambda value: value["runs"][0].__setitem__("seed", 66082002),
                "seed/path/physics mismatch",
            ),
            (
                "bad_output",
                lambda value: value["runs"][0].__setitem__(
                    "output", str(temporary / "wrong.root")
                ),
                "seed/path/physics mismatch",
            ),
            (
                "bad_design_hash",
                lambda value: value.__setitem__("design_sha256", "0" * 64),
                "manifest differs",
            ),
        ):
            mutated = copy.deepcopy(seed3_manifest)
            mutation(mutated)
            fixture = temporary / f"{label}.json"
            write_json(fixture, mutated)
            expect_error(
                lambda fixture=fixture: validate_manifest(
                    fixture,
                    SEED3_DESIGN,
                    EXPECTED_HASHES["seed3_design"],
                    SEED3_RUN,
                    66082001,
                    False,
                ),
                phrase,
            )

        preflight_fixture = temporary / "preflight.json"
        write_json(preflight_fixture, preflight_payload(validated))
        validate_frozen_preflight(
            validated, sha256(preflight_fixture), preflight_fixture
        )
        expect_error(
            lambda: validate_frozen_preflight(
                validated, "0" * 64, preflight_fixture
            ),
            "SHA mismatch",
        )
        bad_preflight = load_json(preflight_fixture)
        bad_preflight["wrapper_sha256"] = "0" * 64
        bad_preflight_path = temporary / "bad_preflight.json"
        write_json(bad_preflight_path, bad_preflight)
        expect_error(
            lambda: validate_frozen_preflight(
                validated, sha256(bad_preflight_path), bad_preflight_path
            ),
            "content does not match",
        )
        occupied = temporary / "occupied"
        occupied.mkdir()
        expect_error(lambda: require_output_absent(occupied), "never overwrite")
        race_file = temporary / "race"
        race_file.write_text("before", encoding="utf-8")
        before = sha256(race_file)
        race_file.write_text("after", encoding="utf-8")
        if before == sha256(race_file):
            raise AssertionError("runtime hash race negative failed")
    print(
        "SELF-TEST PASS: deterministic B10000/raw-a replay, signed-curvature and "
        "pooled point/multiplicity gates, exact orientation-invariant Fisher-Holm+3SE, "
        "six-metric closures, exact pool sums, artifact/seed/path/preflight locks, "
        "no-overwrite, and race fail-safes"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("self-test", "preflight", "run"))
    parser.add_argument("--preflight-sha256")
    args = parser.parse_args()
    if args.command == "self-test":
        run_self_test()
        return 0
    validated = validate_contract(require_complete=args.command == "run")
    if args.command == "preflight":
        if any(SEED3_RUN.rglob("*.root")):
            raise ContractError("preflight must be frozen before any seed3 ROOT exists")
        if sha256(SEED3_RUN / "run_manifest.json") != EXPECTED_SEED3_DRY_MANIFEST_SHA256:
            raise ContractError("seed3 dry manifest differs from hash-locked preparation")
        if PREFLIGHT_PATH.exists():
            raise ContractError(f"preflight exists; never overwrite: {PREFLIGHT_PATH}")
        write_json(PREFLIGHT_PATH, preflight_payload(validated))
        print(f"{PREFLIGHT_PATH}\t{sha256(PREFLIGHT_PATH)}")
    else:
        if args.preflight_sha256 is None:
            raise ContractError("run requires --preflight-sha256")
        run_production(validated, args.preflight_sha256)
        print(OUTPUT_DIR / CONTRACT_NAME)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ContractError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
