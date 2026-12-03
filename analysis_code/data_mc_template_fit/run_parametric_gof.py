#!/usr/bin/env python3
"""Run deterministic, parallel parametric GOF toys for a completed latent fit."""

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
GOF_SOURCE = HERE / "parametric_gof_cs137.cpp"
FITTER_SOURCE = HERE / "fit_cs137_template.cpp"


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
    payload = json.loads(checked_file(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def write_json(path: Path, payload: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def command_value(command: list[str], flag: str) -> str:
    try:
        index = command.index(flag)
    except ValueError as error:
        raise ValueError(f"nominal fit command lacks {flag}") from error
    if index + 1 >= len(command):
        raise ValueError(f"nominal fit command has no value after {flag}")
    return command[index + 1]


def compile_gof(binary: Path) -> dict[str, Any]:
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
            *flags, str(GOF_SOURCE), "-o", str(candidate), *libraries,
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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate Poisson H0 toys from a completed full-latent Cs fit, "
            "refit each toy, and calibrate the minimum-deviance GOF"
        )
    )
    parser.add_argument("--fit-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--toys", type=int, required=True)
    parser.add_argument("--seed", type=int, default=2026082026)
    parser.add_argument("--jobs", type=int, default=1)
    return parser.parse_args()


def main() -> int:
    arguments = parse_args()
    if arguments.toys <= 0:
        raise ValueError("--toys must be positive")
    if arguments.jobs <= 0:
        raise ValueError("--jobs must be positive")
    fit_dir = arguments.fit_dir.expanduser().resolve()
    output = arguments.output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    shards = output / "shards"
    shards.mkdir(parents=True, exist_ok=True)

    fit_path = checked_file(fit_dir / "fit_result.json")
    fit = load_json(fit_path)
    provenance_path = checked_file(fit_dir / "PROVENANCE.json")
    nominal_provenance = load_json(provenance_path)
    grid_path = checked_file(fit_dir / "normalized_grid.tsv")
    contract = fit.get("fit_contract")
    best = fit.get("best_fit")
    if not isinstance(contract, dict) or not isinstance(best, dict):
        raise ValueError("nominal fit lacks fit_contract/best_fit")
    if contract.get("finite_mc_likelihood_enabled") is not True:
        raise ValueError("parametric GOF requires the full finite-MC latent fit")
    if contract.get("R_eff_evaluation_mode") != (
        "direct simulated nodes only; no interpolation"
    ):
        raise ValueError("parametric GOF requires direct-node R_eff evaluation")
    if contract.get("position_exponential_tilt_variant_enabled") is not False:
        raise ValueError("parametric GOF is not defined for the tilt diagnostic")
    if best.get("latent_profiler_converged") is not True:
        raise ValueError("nominal latent fit did not pass its convergence gate")

    code = nominal_provenance.get("code")
    command = nominal_provenance.get("fit_command")
    data_metadata = nominal_provenance.get("data")
    if not isinstance(code, dict) or not isinstance(command, list) or not all(
        isinstance(item, str) for item in command
    ) or not isinstance(data_metadata, dict):
        raise ValueError("nominal provenance lacks code/fit_command/data")
    current_fitter_hash = sha256(checked_file(FITTER_SOURCE))
    if code.get("source_sha256") != current_fitter_hash:
        raise ValueError(
            "nominal fit used a different fitter source; rerun the nominal fit "
            "before GOF toys"
        )

    def data_path(key: str) -> Path:
        item = data_metadata.get(key)
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise ValueError(f"nominal provenance lacks data.{key}.path")
        path = checked_file(Path(item["path"]))
        if item.get("sha256") != sha256(path):
            raise ValueError(f"nominal data hash changed: {path}")
        return path

    data = {
        "minus": data_path("minus"),
        "center": data_path("center"),
        "plus": data_path("plus"),
        "background": data_path("background"),
    }
    nominal_r = float(best["R_eff"])
    nominal_a = float(best["r_extra"])
    observed_deviance = float(best["deviance"])
    grid_contract = fit.get("grid")
    if not isinstance(grid_contract, dict) or not isinstance(
        grid_contract.get("R_eff_nodes"), list
    ):
        raise ValueError("nominal fit lacks direct R_eff node metadata")
    r_nodes = [float(value) for value in grid_contract["R_eff_nodes"]]
    r_interval = [float(value) for value in best["R_eff_profile_68_interval_grid"]]
    nominal_r_boundary = (
        math.isclose(nominal_r, min(r_nodes), abs_tol=1e-12)
        or math.isclose(nominal_r, max(r_nodes), abs_tol=1e-12)
    )
    nominal_r_interval_boundary = (
        r_interval[0] <= min(r_nodes) + 1e-12
        or r_interval[1] >= max(r_nodes) - 1e-12
    )
    nominal_alpha_scale = float(command_value(command, "--background-alpha-scale"))
    contract_alpha_scale = float(contract["background_alpha_scale"])
    if not math.isclose(
        nominal_alpha_scale, contract_alpha_scale, rel_tol=0.0, abs_tol=1e-15
    ):
        raise ValueError(
            "nominal fit command and fit contract disagree on background alpha scale"
        )

    combined_hash = hashlib.sha256(
        (current_fitter_hash + sha256(checked_file(GOF_SOURCE))).encode("ascii")
    ).hexdigest()
    binary = Path(tempfile.gettempdir()) / f"md_cs137_parametric_gof_{combined_hash[:16]}"
    build = compile_gof(binary)

    pass_flags = [
        "--npe-per-charge", "--bin-width", "--xmax",
        "--background-alpha-scale", "--rmax", "--coarse-r-step",
        "--coarse-resolution-step", "--fine-r-step", "--fine-resolution-step",
        "--window-m400-low", "--window-m400-high", "--window-center-low",
        "--window-center-high", "--window-p400-low", "--window-p400-high",
    ]
    common = [
        str(binary),
        "--grid", str(grid_path),
        "--data-minus", str(data["minus"]),
        "--data-center", str(data["center"]),
        "--data-plus", str(data["plus"]),
        "--background", str(data["background"]),
        "--nominal-r", repr(nominal_r),
        "--nominal-a", repr(nominal_a),
        "--observed-deviance", repr(observed_deviance),
        "--seed", str(arguments.seed),
    ]
    for flag in pass_flags:
        common.extend([flag, command_value(command, flag)])

    jobs = min(arguments.jobs, arguments.toys)
    counts = [arguments.toys // jobs] * jobs
    for index in range(arguments.toys % jobs):
        counts[index] += 1
    shard_commands: list[list[str]] = []
    start = 0
    state_path = output / "h0_profiled_state.tsv"
    for shard_index, count in enumerate(counts):
        shard_path = shards / f"toys_{shard_index:04d}.tsv"
        shard_command = [
            *common,
            "--output-tsv", str(shard_path),
            "--toy-start", str(start),
            "--toys", str(count),
        ]
        if shard_index == 0:
            shard_command.extend(["--state-output", str(state_path)])
        shard_commands.append(shard_command)
        start += count

    def run_shard(index: int) -> tuple[int, subprocess.CompletedProcess[str]]:
        completed = subprocess.run(
            shard_commands[index], text=True, capture_output=True, check=False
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
    failed_processes = [row for row in shard_status if row["returncode"] != 0]
    if failed_processes:
        write_json(output / "SHARD_FAILURES.json", failed_processes)
        raise RuntimeError(f"{len(failed_processes)} GOF shard process(es) failed")

    rows: list[dict[str, str]] = []
    fieldnames: list[str] | None = None
    for shard_index in range(jobs):
        path = checked_file(shards / f"toys_{shard_index:04d}.tsv")
        with path.open("r", encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream, delimiter="\t")
            if reader.fieldnames is None:
                raise ValueError(f"missing TSV header: {path}")
            if fieldnames is None:
                fieldnames = reader.fieldnames
            elif reader.fieldnames != fieldnames:
                raise ValueError("GOF shard TSV schemas differ")
            rows.extend(reader)
    if fieldnames is None or len(rows) != arguments.toys:
        raise ValueError("wrong total number of GOF toy rows")
    rows.sort(key=lambda row: int(row["toy_index"]))
    if [int(row["toy_index"]) for row in rows] != list(range(arguments.toys)):
        raise ValueError("GOF toy indices are missing or duplicated")

    combined_tsv = output / "parametric_gof_toys.tsv"
    with combined_tsv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)

    h0_diagnostics: dict[str, float] = {}
    with checked_file(state_path).open("r", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            component = row["component"]
            if component.startswith("h0_"):
                h0_diagnostics[component] = float(row["fitted"])
    required_h0 = {
        "h0_deviance", "h0_profiler_iterations",
        "h0_profiler_max_scaled_kkt", "h0_profiler_relative_deviance_change",
    }
    if set(h0_diagnostics) != required_h0:
        raise ValueError("profiled H0 state is missing convergence diagnostics")

    valid = [row for row in rows if row["status"] == "ok"]
    failures = [row for row in rows if row["status"] != "ok"]
    exceed = sum(float(row["deviance_min"]) >= observed_deviance for row in valid)
    valid_only_p = (1 + exceed) / (len(valid) + 1) if valid else None
    final_p = valid_only_p if not failures else None
    wall_times = [float(row["wall_seconds"]) for row in valid]
    r_boundaries = sum(int(row["R_grid_boundary"]) for row in valid)
    a_boundaries = sum(int(row["a_grid_boundary"]) for row in valid)
    production_gate = (
        not failures
        and arguments.toys >= 200
        and not nominal_r_boundary
        and not nominal_r_interval_boundary
        and r_boundaries == 0
        and a_boundaries == 0
    )
    result = {
        "schema_version": 1,
        "method": "parametric plug-in bootstrap of refitted minimum joint-Poisson deviance",
        "observed": {
            "R_eff": nominal_r,
            "r_extra": nominal_a,
            "deviance_min": observed_deviance,
        },
        "H0_state_reconstruction": {
            "reconstructed_deviance": h0_diagnostics["h0_deviance"],
            "nominal_minus_reconstructed_deviance":
                observed_deviance - h0_diagnostics["h0_deviance"],
            "profiler_iterations": int(h0_diagnostics["h0_profiler_iterations"]),
            "profiler_max_scaled_kkt":
                h0_diagnostics["h0_profiler_max_scaled_kkt"],
            "profiler_relative_deviance_change":
                h0_diagnostics["h0_profiler_relative_deviance_change"],
            "verified_by_executable_before_toys": True,
        },
        "toy_generation": {
            "H0_selected_node": (
                "m_pn~Pois(fitted lambda_pn); one shared off_i~Pois(fitted b_i); "
                "on_pi~Pois(fitted t_p sum_n K_in lambda_pn + alpha_p b_i)"
            ),
            "other_R_node_MC_auxiliaries": (
                "independent Poisson draws around each node's observed MC counts, "
                "the plug-in auxiliary MLE used only to reproduce direct-node competition"
            ),
            "shared_off_drawn_once_per_toy": True,
            "deterministic_per_toy_seed": "splitmix64(base_seed XOR toy_index)",
            "base_seed": arguments.seed,
            "background_alpha_scale": nominal_alpha_scale,
            "background_alpha_locked_to_nominal_fit_for_generation_and_refit": True,
        },
        "refit_contract": (
            "same direct R_eff nodes and the nominal fitter's full coarse/fine "
            "r_extra grid; full latent MC/on/off likelihood; no interpolation"
        ),
        "requested_toys": arguments.toys,
        "valid_toys": len(valid),
        "failed_toys": len(failures),
        "deviance_toys_ge_observed": exceed,
        "p_value_add_one": final_p,
        "p_value_formula": "(1 + count(D_toy_min >= D_observed_min)) / (N + 1)",
        "p_value_valid_only_diagnostic_if_failures": valid_only_p,
        "minimum_recommended_production_toys": 200,
        "production_gof_gate_passed": production_gate,
        "production_gof_gate": (
            "failed_toys=0, requested_toys>=200, nominal R/profile interval "
            "interior to the grid, and no R/a scan-boundary toys"
        ),
        "p_value_status": "production" if production_gate else "smoke_or_incomplete",
        "monte_carlo_standard_error_approx": (
            math.sqrt(final_p * (1.0 - final_p) / (arguments.toys + 1))
            if final_p is not None else None
        ),
        "R_grid_boundary_toys": r_boundaries,
        "a_grid_boundary_toys": a_boundaries,
        "nominal_R_eff_at_grid_boundary": nominal_r_boundary,
        "nominal_R_eff_profile_interval_touches_grid_boundary":
            nominal_r_interval_boundary,
        "wall_seconds_per_valid_toy": {
            "minimum": min(wall_times) if wall_times else None,
            "median": statistics.median(wall_times) if wall_times else None,
            "maximum": max(wall_times) if wall_times else None,
        },
        "failure_records": failures,
        "caution": (
            "This p-value calibrates the declared fitted plug-in H0 and refit "
            "procedure. D/ndf by itself is not a calibrated absolute-GOF p-value; "
            "do not quote a smoke_or_incomplete p-value as the detector GOF."
        ),
    }
    result_path = output / "GOF_RESULT.json"
    write_json(result_path, result)

    provenance = {
        "schema_version": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "nominal_fit": {
            "directory": str(fit_dir),
            "fit_result": {"path": str(fit_path), "sha256": sha256(fit_path)},
            "provenance": {
                "path": str(provenance_path), "sha256": sha256(provenance_path)
            },
            "normalized_grid": {"path": str(grid_path), "sha256": sha256(grid_path)},
            "fitter_source_sha256": current_fitter_hash,
        },
        "gof_source": {"path": str(GOF_SOURCE), "sha256": sha256(GOF_SOURCE)},
        "wrapper": {
            "path": str(Path(__file__).resolve()),
            "sha256": sha256(Path(__file__).resolve()),
        },
        "build": build,
        "jobs": jobs,
        "background_alpha_scale_locked": nominal_alpha_scale,
        "shard_commands": shard_commands,
        "shard_status": shard_status,
        "outputs": {
            "GOF_RESULT.json": sha256(result_path),
            "parametric_gof_toys.tsv": sha256(combined_tsv),
            "h0_profiled_state.tsv": sha256(checked_file(state_path)),
        },
    }
    write_json(output / "PROVENANCE.json", provenance)
    print(
        f"GOF toys: valid={len(valid)}/{arguments.toys}, "
        f"Dtoy>=Dobs={exceed}, p={final_p}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
