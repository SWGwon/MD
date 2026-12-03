#!/usr/bin/env python3
"""Calibrate the constrained common-vs-position-specific R_eff delta deviance."""

from __future__ import annotations

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile
from typing import Any


HERE = Path(__file__).resolve().parent
CORE_SOURCE = HERE / "fit_cs137_template.cpp"
SCANNER_SOURCE = HERE / "position_r_test_cs137.cpp"
TOY_SOURCE = HERE / "parametric_position_r_toys.cpp"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def checked_file(path: Path) -> Path:
    result = path.expanduser().resolve()
    if not result.is_file() or result.stat().st_size == 0:
        raise FileNotFoundError(f"missing or empty file: {result}")
    return result


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(checked_file(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def write_json(path: Path, payload: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def compile_toys(binary: Path) -> dict[str, Any]:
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
            "-pthread", *flags, str(TOY_SOURCE), "-o", str(candidate), *libraries,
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


def logsumexp(values: list[float]) -> float:
    maximum = max(values)
    if not math.isfinite(maximum):
        return maximum
    return maximum + math.log(sum(math.exp(value - maximum) for value in values))


def binomial_range_probability(
    trials: int, probability: float, low: int, high: int
) -> float:
    if low > high:
        return 0.0
    if probability <= 0.0:
        return 1.0 if low <= 0 <= high else 0.0
    if probability >= 1.0:
        return 1.0 if low <= trials <= high else 0.0
    log_p = math.log(probability)
    log_q = math.log1p(-probability)
    logs = [
        math.lgamma(trials + 1) - math.lgamma(value + 1) -
        math.lgamma(trials - value + 1) + value * log_p +
        (trials - value) * log_q
        for value in range(low, high + 1)
    ]
    return math.exp(logsumexp(logs))


def clopper_pearson_interval(
    successes: int, trials: int, confidence: float = 0.95
) -> list[float] | None:
    """Two-sided exact binomial interval, solved from exact binomial tails."""
    if trials <= 0 or successes < 0 or successes > trials:
        return None
    alpha_tail = (1.0 - confidence) / 2.0
    if successes == 0:
        lower = 0.0
    else:
        low, high = 0.0, 1.0
        for _ in range(100):
            middle = 0.5 * (low + high)
            tail = binomial_range_probability(
                trials, middle, successes, trials
            )
            if tail < alpha_tail:
                low = middle
            else:
                high = middle
        lower = 0.5 * (low + high)
    if successes == trials:
        upper = 1.0
    else:
        low, high = 0.0, 1.0
        for _ in range(100):
            middle = 0.5 * (low + high)
            cdf = binomial_range_probability(
                trials, middle, 0, successes
            )
            if cdf > alpha_tail:
                low = middle
            else:
                high = middle
        upper = 0.5 * (low + high)
    return [lower, upper]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate the fitted constrained H0 and fully refit H0/H1 for each "
            "deterministic toy; no asymptotic chi-square approximation"
        )
    )
    parser.add_argument("--observed-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--toys", required=True, type=int)
    parser.add_argument("--seed", type=int, default=2026082027)
    parser.add_argument("--jobs", type=int, default=4, help="outer shard processes")
    parser.add_argument("--inner-jobs", type=int, default=4, help="tuple threads per toy")
    return parser.parse_args()


def main() -> int:
    arguments = parse_args()
    if arguments.toys <= 0 or arguments.jobs <= 0 or arguments.inner_jobs <= 0:
        raise ValueError("--toys, --jobs, and --inner-jobs must be positive")
    observed_dir = arguments.observed_dir.expanduser().resolve()
    output = arguments.output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    shards = output / "shards"
    shards.mkdir(parents=True, exist_ok=True)

    observed_path = checked_file(observed_dir / "POSITION_R_TEST.json")
    observed = load_json(observed_path)
    observed_provenance_path = checked_file(observed_dir / "PROVENANCE.json")
    observed_provenance = load_json(observed_provenance_path)
    normalized_grid = checked_file(observed_dir / "normalized_grid.tsv")
    h0 = observed.get("H0")
    h1 = observed.get("H1")
    boundary = observed.get("boundary")
    contract = observed.get("contract")
    validation = observed.get("input_validation", {}).get("production_contract")
    if not all(isinstance(value, dict) for value in (h0, h1, boundary, contract, validation)):
        raise ValueError("observed position-R result lacks required contract fields")
    if boundary.get("toy_calibration_allowed") is not True:
        raise ValueError("observed boundary policy does not allow toy calibration")
    if boundary.get("H0_R_at_grid_boundary") or boundary.get("H1_any_R_at_grid_boundary"):
        raise ValueError("observed R minimum is not interior")
    if boundary.get("H0_artificial_upper_a_boundary") or boundary.get(
        "H1_artificial_upper_a_boundary"
    ):
        raise ValueError("observed a scan hits an artificial upper boundary")
    if validation.get("grid_contract") != "extended8-production":
        raise ValueError("production position-R toys require the extended8 grid contract")
    if int(validation.get("rows", 0)) != 24 or validation.get(
        "global_worker_seeds_unique"
    ) is not True:
        raise ValueError("observed extended8 MC validation is incomplete")
    expected_nodes = [0.56, 0.57, 0.58, 0.59, 0.60, 0.61, 0.62, 0.63]
    if [float(value) for value in observed.get("reflectivity_nodes", [])] != expected_nodes:
        raise ValueError("observed direct-node list is not the frozen extended8 grid")
    h0_r = [float(h0[key]) for key in ("R_m400", "R_0", "R_p400")]
    if h0_r != [h0_r[0]] * 3 or h0_r[0] not in expected_nodes:
        raise ValueError("observed H0 is not an exact diagonal direct-node tuple")
    h1_r = [float(h1[key]) for key in ("R_m400", "R_0", "R_p400")]
    if any(value not in expected_nodes for value in h1_r):
        raise ValueError("observed H1 contains a non-grid R value")
    observed_delta_check = float(h0["D"]) - float(h1["D"])
    if not math.isclose(
        float(observed["delta_D"]), observed_delta_check,
        rel_tol=0.0, abs_tol=1.0e-10,
    ):
        raise ValueError("observed delta_D does not equal D_H0-D_H1")
    if not math.isclose(float(h0["a"]), 0.0, rel_tol=0.0, abs_tol=1.0e-12):
        raise ValueError("this constrained-boundary calibration requires observed H0 a=0")
    if not math.isclose(
        float(contract["background_alpha_scale"]), 0.988,
        rel_tol=0.0, abs_tol=1.0e-15,
    ):
        raise ValueError("position-R production toys require alpha=0.988")

    observed_outputs = observed_provenance.get("outputs")
    if not isinstance(observed_outputs, dict):
        raise ValueError("observed provenance lacks artifact hashes")
    for name, path in {
        "POSITION_R_TEST.json": observed_path,
        "normalized_grid.tsv": normalized_grid,
        "position_r_profile.tsv": checked_file(observed_dir / "position_r_profile.tsv"),
        "position_r_tuple_profile.tsv": checked_file(
            observed_dir / "position_r_tuple_profile.tsv"
        ),
    }.items():
        if observed_outputs.get(name) != sha256(path):
            raise ValueError(f"observed artifact hash changed: {name}")

    current_hashes = {
        "core": sha256(checked_file(CORE_SOURCE)),
        "scanner": sha256(checked_file(SCANNER_SOURCE)),
        "toy_source": sha256(checked_file(TOY_SOURCE)),
        "wrapper": sha256(checked_file(Path(__file__).resolve())),
    }
    observed_code = observed.get("code")
    if not isinstance(observed_code, dict):
        raise ValueError("observed result lacks source hashes")
    expected_core = observed_code.get("core_fitter", {}).get("sha256")
    expected_scanner = observed_code.get("position_r_scanner", {}).get("sha256")
    if expected_core != current_hashes["core"] or expected_scanner != current_hashes["scanner"]:
        raise ValueError("observed scan used different core/scanner sources; rerun it first")

    provenance_data = observed_provenance.get("data")
    if not isinstance(provenance_data, dict):
        raise ValueError("observed provenance lacks data hashes")
    data: dict[str, Path] = {}
    for key in ("minus", "center", "plus", "background"):
        item = provenance_data.get(key)
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise ValueError(f"observed provenance lacks data.{key}")
        path = checked_file(Path(item["path"]))
        if item.get("sha256") != sha256(path):
            raise ValueError(f"observed data hash changed: {path}")
        data[key] = path
    grid_metadata = observed_provenance.get("normalized_grid")
    if not isinstance(grid_metadata, dict) or grid_metadata.get("sha256") != sha256(
        normalized_grid
    ):
        raise ValueError("observed normalized-grid hash changed")

    combined_hash = hashlib.sha256(
        (current_hashes["core"] + current_hashes["scanner"] +
         current_hashes["toy_source"]).encode("ascii")
    ).hexdigest()
    binary = Path(tempfile.gettempdir()) / f"md_position_r_toys_{combined_hash[:16]}"
    build = compile_toys(binary)
    post_compile = {
        "core": sha256(CORE_SOURCE),
        "scanner": sha256(SCANNER_SOURCE),
        "toy_source": sha256(TOY_SOURCE),
    }
    if any(post_compile[key] != current_hashes[key] for key in post_compile):
        raise RuntimeError("source changed during toy compilation; rerun")

    windows = contract["windows_npe"]
    common = [
        str(binary),
        "--grid", str(normalized_grid),
        "--data-minus", str(data["minus"]),
        "--data-center", str(data["center"]),
        "--data-plus", str(data["plus"]),
        "--background", str(data["background"]),
        "--nominal-common-r", repr(float(h0["R_m400"])),
        "--nominal-a", repr(float(h0["a"])),
        "--observed-h0-deviance", repr(float(h0["D"])),
        "--observed-delta", repr(float(observed["delta_D"])),
        "--seed", str(arguments.seed),
        "--inner-jobs", str(arguments.inner_jobs),
        "--npe-per-charge", "0.003047797883",
        "--bin-width", "1",
        "--xmax", "400",
        "--background-alpha-scale", repr(float(contract["background_alpha_scale"])),
        "--window-m400-low", repr(float(windows["m400"][0])),
        "--window-m400-high", repr(float(windows["m400"][1])),
        "--window-center-low", repr(float(windows["0"][0])),
        "--window-center-high", repr(float(windows["0"][1])),
        "--window-p400-low", repr(float(windows["p400"][0])),
        "--window-p400-high", repr(float(windows["p400"][1])),
    ]

    jobs = min(arguments.jobs, arguments.toys)
    counts = [arguments.toys // jobs] * jobs
    for index in range(arguments.toys % jobs):
        counts[index] += 1
    commands: list[list[str]] = []
    start = 0
    state_path = output / "h0_profiled_state.tsv"
    for shard, count in enumerate(counts):
        command = [
            *common,
            "--output-tsv", str(shards / f"toys_{shard:04d}.tsv"),
            "--toy-start", str(start),
            "--toys", str(count),
        ]
        if shard == 0:
            command.extend(["--state-output", str(state_path)])
        commands.append(command)
        start += count

    def run_shard(index: int) -> tuple[int, subprocess.CompletedProcess[str]]:
        completed = subprocess.run(
            commands[index], text=True, capture_output=True, check=False
        )
        (shards / f"toys_{index:04d}.log").write_text(
            completed.stdout + completed.stderr, encoding="utf-8"
        )
        return index, completed

    shard_status: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=jobs) as executor:
        futures = {executor.submit(run_shard, index): index for index in range(jobs)}
        for future in as_completed(futures):
            index, completed = future.result()
            shard_status.append({
                "shard": index,
                "returncode": completed.returncode,
                "stdout": completed.stdout,
                "stderr": completed.stderr,
            })
    shard_status.sort(key=lambda row: int(row["shard"]))
    process_failures = [row for row in shard_status if row["returncode"] != 0]
    if process_failures:
        write_json(output / "SHARD_FAILURES.json", process_failures)
        raise RuntimeError(f"{len(process_failures)} toy shard process(es) failed")

    rows: list[dict[str, str]] = []
    fieldnames: list[str] | None = None
    for shard in range(jobs):
        path = checked_file(shards / f"toys_{shard:04d}.tsv")
        with path.open("r", encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream, delimiter="\t")
            if reader.fieldnames is None:
                raise ValueError(f"missing toy TSV header: {path}")
            if fieldnames is None:
                fieldnames = reader.fieldnames
            elif fieldnames != reader.fieldnames:
                raise ValueError("position-R toy shard schemas differ")
            rows.extend(reader)
    if fieldnames is None or len(rows) != arguments.toys:
        raise ValueError("wrong number of aggregated position-R toys")
    rows.sort(key=lambda row: int(row["toy_index"]))
    if [int(row["toy_index"]) for row in rows] != list(range(arguments.toys)):
        raise ValueError("toy indices are missing or duplicated")
    combined_tsv = output / "parametric_position_r_toys.tsv"
    with combined_tsv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)

    # Replay toy zero in a fresh process. The deterministic seed is indexed by
    # global toy number, so this simultaneously checks shard/job independence.
    replay_path = output / "toy0_replay.tsv"
    replay_command = [
        *common,
        "--output-tsv", str(replay_path),
        "--toy-start", "0",
        "--toys", "1",
    ]
    replay_completed = subprocess.run(
        replay_command, text=True, capture_output=True, check=False
    )
    (output / "toy0_replay.log").write_text(
        replay_completed.stdout + replay_completed.stderr, encoding="utf-8"
    )
    if replay_completed.returncode != 0:
        raise RuntimeError("deterministic toy-zero replay process failed")
    with checked_file(replay_path).open("r", encoding="utf-8", newline="") as stream:
        replay_rows = list(csv.DictReader(stream, delimiter="\t"))
    if len(replay_rows) != 1:
        raise ValueError("toy-zero replay did not produce exactly one row")
    original_zero = {key: value for key, value in rows[0].items() if key != "wall_seconds"}
    replay_zero = {
        key: value for key, value in replay_rows[0].items() if key != "wall_seconds"
    }
    if original_zero != replay_zero:
        raise ValueError("toy-zero replay differs outside wall time")

    valid = [row for row in rows if row["status"] == "ok"]
    failures = [row for row in rows if row["status"] != "ok"]
    for row in valid:
        numeric = {
            key: float(row[key])
            for key in (
                "D_H0", "D_H1", "delta_D", "nested_diagonal_D_match_abs",
                "maximum_scaled_kkt", "maximum_relative_deviance_change",
            )
        }
        if not all(math.isfinite(value) for value in numeric.values()):
            raise ValueError(f"non-finite successful toy row: {row['toy_index']}")
        if numeric["delta_D"] < -1.0e-8 or not math.isclose(
            numeric["delta_D"], numeric["D_H0"] - numeric["D_H1"],
            rel_tol=0.0, abs_tol=1.0e-8,
        ):
            raise ValueError(f"invalid nested delta in toy {row['toy_index']}")
        if numeric["nested_diagonal_D_match_abs"] > 1.0e-8 * max(
            1.0, numeric["D_H0"]
        ):
            raise ValueError(f"diagonal nesting mismatch in toy {row['toy_index']}")
        if numeric["maximum_scaled_kkt"] >= 1.0e-5:
            raise ValueError(f"KKT gate failed in successful toy {row['toy_index']}")
        if numeric["maximum_relative_deviance_change"] >= 2.0e-9:
            raise ValueError(
                f"relative-deviance gate failed in successful toy {row['toy_index']}"
            )
    observed_delta = float(observed["delta_D"])
    exceed = sum(float(row["delta_D"]) >= observed_delta for row in valid)
    valid_only_p = (1 + exceed) / (len(valid) + 1) if valid else None
    r_boundaries = sum(
        int(row["H0_R_boundary"]) or int(row["H1_R_boundary"]) for row in valid
    )
    upper_a_boundaries = sum(
        int(row["H0_a_upper_boundary"]) or int(row["H1_a_upper_boundary"])
        for row in valid
    )
    h0_a0 = sum(int(row["H0_a0_physical"]) for row in valid)
    h1_a0 = sum(int(row["H1_a0_physical"]) for row in valid)
    maximum_nested_match = max(
        (float(row["nested_diagonal_D_match_abs"]) for row in valid), default=None
    )
    if maximum_nested_match is not None and maximum_nested_match > 1.0e-8 * max(
        1.0, max(float(row["D_H0"]) for row in valid)
    ):
        raise ValueError("aggregated toy diagonal nesting mismatch exceeds gate")
    r_boundary_fraction = r_boundaries / len(valid) if valid else None
    maximum_r_boundary_fraction = 0.01
    grid_valid_for_continuous_r = (
        r_boundary_fraction is not None and
        r_boundary_fraction <= maximum_r_boundary_fraction
    )
    method_gate = (
        not failures and upper_a_boundaries == 0 and
        grid_valid_for_continuous_r
    )
    production_gate = arguments.toys >= 1000 and method_gate
    final_p = valid_only_p if production_gate else None
    wall = [float(row["wall_seconds"]) for row in valid]

    h0_diagnostics: dict[str, float] = {}
    with checked_file(state_path).open("r", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            if row["component"].startswith("h0_"):
                h0_diagnostics[row["component"]] = float(row["fitted"])
    required_h0 = {
        "h0_deviance", "h0_profiler_iterations",
        "h0_profiler_max_scaled_kkt", "h0_profiler_relative_deviance_change",
    }
    if set(h0_diagnostics) != required_h0:
        raise ValueError("profiled H0 state lacks convergence diagnostics")

    result = {
        "schema_version": 1,
        "method": "constrained parametric nested-refit calibration of position-R delta deviance",
        "observed": {
            "H0": h0,
            "H1": h1,
            "delta_D": observed_delta,
            "physical_a0_boundary": bool(
                boundary.get("H0_physical_lower_a_boundary") or
                boundary.get("H1_physical_lower_a_boundary")
            ),
        },
        "H0_state_reconstruction": {
            "deviance": h0_diagnostics["h0_deviance"],
            "observed_minus_reconstructed_deviance":
                float(h0["D"]) - h0_diagnostics["h0_deviance"],
            "profiler_iterations": int(h0_diagnostics["h0_profiler_iterations"]),
            "profiler_max_scaled_kkt": h0_diagnostics["h0_profiler_max_scaled_kkt"],
            "profiler_relative_deviance_change":
                h0_diagnostics["h0_profiler_relative_deviance_change"],
        },
        "toy_generation": {
            "selected_H0_node": "m_pn~Pois(fitted lambda_pn)",
            "shared_off": "one off_i~Pois(fitted b_i) draw shared by all positions",
            "on_spectra": "independent on_pi~Pois(fitted t_p K(a=0)lambda_pn + alpha_p b_i)",
            "unused_R_MC_auxiliaries": "independent Pois(observed m_pn) plug-in draws",
            "background_alpha_scale_locked": float(contract["background_alpha_scale"]),
            "deterministic_seed": "splitmix64(base_seed XOR toy_index)",
            "base_seed": arguments.seed,
        },
        "refit": {
            "H0": "minimum of diagonal direct-node tuples",
            "H1": "minimum of all direct-node tuples",
            "same_common_constrained_a_scan": True,
            "physical_a0_allowed": True,
            "observed_R_boundary_allowed": False,
            "toy_R_boundary_fraction_max": 0.01,
            "artificial_a_upper_boundary_allowed": False,
            "asymptotic_chi_square_used": False,
        },
        "requested_toys": arguments.toys,
        "valid_toys": len(valid),
        "failed_toys": len(failures),
        "delta_toys_ge_observed": exceed,
        "p_value_add_one": final_p,
        "p_value_add_one_smoke_or_incomplete_diagnostic": valid_only_p,
        "finite_direct_grid_add_one_p_diagnostic": valid_only_p,
        "p_value_formula": "(1 + count(delta_D_toy >= delta_D_observed)) / (N + 1)",
        "binomial_tail_fraction": exceed / len(valid) if valid else None,
        "binomial_tail_fraction_Clopper_Pearson_exact_95_interval":
            clopper_pearson_interval(exceed, len(valid)),
        "binomial_interval_scope": (
            "Exact Clopper-Pearson interval for the raw binomial exceedance "
            "probability only; "
            "it is not an interval for the add-one estimator"
        ),
        "p_value_valid_only_diagnostic": valid_only_p,
        "minimum_production_toys": 1000,
        "preferred_production_toys": 1000,
        "production_gate_passed": production_gate,
        "p_value_status": "production" if production_gate else "smoke_or_incomplete",
        "R_boundary_toys": r_boundaries,
        "R_boundary_toy_fraction": r_boundary_fraction,
        "maximum_predeclared_R_boundary_toy_fraction":
            maximum_r_boundary_fraction,
        "R_boundary_policy": (
            "observed H0/H1 R must be interior; toy R-boundary fraction <=1% "
            "is tolerated and recorded, otherwise extend the R grid and rerun"
        ),
        "grid_valid_for_continuous_R_inference": grid_valid_for_continuous_r,
        "finite_grid_vs_continuous_R_scope": (
            "The raw refitted finite-node procedure remains empirically defined "
            "when a toy selects an endpoint; the <=1% gate is the separately "
            "predeclared adequacy check for interpreting it as continuous-R inference."
        ),
        "artificial_a_upper_boundary_toys": upper_a_boundaries,
        "H0_physical_a0_toys": h0_a0,
        "H1_physical_a0_toys": h1_a0,
        "maximum_nested_diagonal_D_match_abs": maximum_nested_match,
        "maximum_scaled_kkt": max(
            (float(row["maximum_scaled_kkt"]) for row in valid), default=None
        ),
        "maximum_relative_deviance_change": max(
            (float(row["maximum_relative_deviance_change"]) for row in valid),
            default=None,
        ),
        "wall_seconds_per_valid_toy": {
            "minimum": min(wall) if wall else None,
            "median": statistics.median(wall) if wall else None,
            "maximum": max(wall) if wall else None,
        },
        "failure_records": failures,
        "toy0_replay_verified_except_wall_time": True,
        "caution": (
            "The a=0 physical boundary is calibrated by these constrained toys. "
            "No chi-square p-value is defined; absolute spectrum GOF is separate."
        ),
    }
    result_path = output / "POSITION_R_TOY_RESULT.json"
    write_json(result_path, result)

    provenance = {
        "schema_version": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "observed": {
            "directory": str(observed_dir),
            "result": {"path": str(observed_path), "sha256": sha256(observed_path)},
            "provenance": {
                "path": str(observed_provenance_path),
                "sha256": sha256(observed_provenance_path),
            },
            "normalized_grid": {
                "path": str(normalized_grid), "sha256": sha256(normalized_grid),
            },
        },
        "data": {
            key: {"path": str(path), "sha256": sha256(path)}
            for key, path in data.items()
        },
        "code": {
            "core": {"path": str(CORE_SOURCE), "sha256": current_hashes["core"]},
            "scanner": {
                "path": str(SCANNER_SOURCE), "sha256": current_hashes["scanner"],
            },
            "toy_source": {
                "path": str(TOY_SOURCE), "sha256": current_hashes["toy_source"],
            },
            "wrapper": {
                "path": str(Path(__file__).resolve()),
                "sha256": current_hashes["wrapper"],
            },
        },
        "build": build,
        "outer_jobs": jobs,
        "inner_jobs": arguments.inner_jobs,
        "commands": commands,
        "toy0_replay_command": replay_command,
        "toy0_replay_returncode": replay_completed.returncode,
        "shard_status": shard_status,
        "outputs": {
            "POSITION_R_TOY_RESULT.json": sha256(result_path),
            "parametric_position_r_toys.tsv": sha256(combined_tsv),
            "h0_profiled_state.tsv": sha256(checked_file(state_path)),
            "toy0_replay.tsv": sha256(checked_file(replay_path)),
        },
    }
    write_json(output / "PROVENANCE.json", provenance)
    print(
        f"Position-R toys: valid={len(valid)}/{arguments.toys}, "
        f"delta>=observed={exceed}, p={final_p}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
