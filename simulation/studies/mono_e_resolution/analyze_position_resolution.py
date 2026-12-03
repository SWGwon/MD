#!/usr/bin/env python3
"""Provenance-locked three-point conditional MC position-resolution analysis.

Seed 1 fixes a linear x(u) calibration from the three 477.334-keV centroids;
seed 2 is the only sample used for quoted validation metrics.  This command is
deliberately separate from the mono-electron energy-response analysis.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Sequence


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[2]
ANALYZER_PATH = SCRIPT_DIR / "analyze_mono_e_position.cpp"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import mono_e_study as mono  # noqa: E402


SCHEMA_VERSION = 1
CENTER_ENERGY_KEV = 477.334
EXPECTED_POSITIONS_MM = (-400.0, 0.0, 400.0)
EXPECTED_R_EFF = 0.56
EXPECTED_GDLS_ATTENUATION_SCALE = 2.0
EXPECTED_CALIBRATION_BASE_SEED = 46_082_001
EXPECTED_VALIDATION_BASE_SEED = 56_082_001
EXPECTED_EVENTS_PER_POINT = 100_000
EXPECTED_JOBS_PER_POINT = 24
MIN_BOOTSTRAP_REPLICATES = 500
MIN_BOOTSTRAP_SUCCESS_FRACTION = 0.99
SUMMARY_NAME = "position_resolution_summary.json"
MANIFEST_NAME = "position_resolution_analysis_manifest.json"


class PositionStudyError(RuntimeError):
    """Invalid conditional model point, inputs, output, or provenance."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def hash_snapshot(paths: Sequence[Path]) -> dict[Path, str]:
    normalized = sorted({path.resolve() for path in paths})
    for path in normalized:
        if not path.is_file() or path.stat().st_size == 0:
            raise PositionStudyError(f"missing or empty provenance input: {path}")
    return {path: sha256(path) for path in normalized}


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PositionStudyError(f"cannot load JSON {path}: {error}") from error


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def first_line(command: Sequence[str]) -> str:
    result = subprocess.run(
        list(command),
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    combined = (result.stdout + "\n" + result.stderr).strip().splitlines()
    return combined[0] if combined else ""


def compile_analyzer(directory: Path) -> tuple[Path, dict[str, Any]]:
    if not ANALYZER_PATH.is_file() or ANALYZER_PATH.stat().st_size == 0:
        raise PositionStudyError(f"missing analyzer source: {ANALYZER_PATH}")
    root_config = shutil.which("root-config")
    compiler = shutil.which(os.environ.get("CXX", "g++"))
    if not root_config or not compiler:
        raise PositionStudyError("root-config/g++ unavailable; source simulation/env.sh")
    binary = directory / f"md_mono_e_position_{sha256(ANALYZER_PATH)[:16]}"
    cflags = subprocess.check_output([root_config, "--cflags"], text=True).split()
    libraries = subprocess.check_output([root_config, "--libs"], text=True).split()
    command = [
        compiler,
        "-std=c++17",
        "-O2",
        "-Wall",
        "-Wextra",
        "-pedantic",
        *cflags,
        str(ANALYZER_PATH),
        "-o",
        str(binary),
        *libraries,
    ]
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    if not binary.is_file() or binary.stat().st_size == 0:
        raise PositionStudyError("analyzer compilation did not produce a binary")
    normalized_command = ["<compiler>" if token == compiler else token for token in command]
    normalized_command = [
        "<binary>" if token == str(binary) else token for token in normalized_command
    ]
    return binary, {
        "compiler": compiler,
        "compiler_version": first_line([compiler, "--version"]),
        "root_config": root_config,
        "root_version": first_line([root_config, "--version"]),
        "normalized_command": normalized_command,
        "binary_sha256": sha256(binary),
    }


def verify_conditional_design(design: dict[str, Any], design_path: Path) -> None:
    try:
        mono.verify_design(design, design_path)
    except mono.StudyError as error:
        raise PositionStudyError(str(error)) from error
    exact_requirements = (
        float(design.get("r_eff_flat_wet_dry", math.nan)) == EXPECTED_R_EFF
        and float(design.get("gdls_attenuation_scale", math.nan))
        == EXPECTED_GDLS_ATTENUATION_SCALE
        and design.get("pmt_efficiency_corr_id0_id1")
        == list(mono.PMT_EFFICIENCY_CORR)
        and design.get("kinetic_energies_kev") == list(mono.ENERGIES_KEV)
        and design.get("gdls_full_record_override_loaded") is True
    )
    if not exact_requirements:
        raise PositionStudyError(
            "position analysis is locked to exact-Cs Lscale=2, R_eff=0.56, "
            "GM1 PMT corrections, and the 452.334/477.334/502.334-keV design"
        )


def complete_specs(
    design: dict[str, Any], design_path: Path, output_dir: Path
) -> list[dict[str, Any]]:
    try:
        return mono.verified_complete_specs(design, design_path, output_dir)
    except mono.StudyError as error:
        raise PositionStudyError(str(error)) from error


def verify_seed_role(
    *,
    label: str,
    design: dict[str, Any],
    output_dir: Path,
    specs: Sequence[dict[str, Any]],
    expected_base_seed: int,
) -> None:
    manifest = load_json(output_dir / "run_manifest.json")
    if not (
        manifest.get("base_seed") == expected_base_seed
        and manifest.get("events_per_point") == EXPECTED_EVENTS_PER_POINT
        and manifest.get("jobs_per_run") == EXPECTED_JOBS_PER_POINT
    ):
        raise PositionStudyError(f"{label} does not use the frozen exact-Cs run contract")
    point_by_id = {point["id"]: point for point in design["points"]}
    for spec in specs:
        point = point_by_id[spec["point"]]
        expected_seed = expected_base_seed + int(point["index"]) * 100_000
        if not (
            spec.get("point_index") == point["index"]
            and spec.get("events") == EXPECTED_EVENTS_PER_POINT
            and spec.get("jobs") == EXPECTED_JOBS_PER_POINT
            and spec.get("seed") == expected_seed
            and spec.get("seed_last_worker") == expected_seed + EXPECTED_JOBS_PER_POINT - 1
        ):
            raise PositionStudyError(f"{label} seed/event allocation differs at {point['id']}")


def select_center_specs(
    design: dict[str, Any], specs: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    point_by_id = {point["id"]: point for point in design["points"]}
    selected: dict[float, dict[str, Any]] = {}
    for spec in specs:
        point = point_by_id.get(spec.get("point"))
        if point is None:
            raise PositionStudyError("run manifest refers to an unknown design point")
        if float(point["kinetic_energy_kev"]) != CENTER_ENERGY_KEV:
            continue
        vertex = point.get("vertex_global_mm")
        if not isinstance(vertex, list) or len(vertex) != 3:
            raise PositionStudyError("central-energy point has a malformed vertex")
        x_mm = float(vertex[0])
        if x_mm not in EXPECTED_POSITIONS_MM or x_mm in selected:
            raise PositionStudyError("central-energy points are duplicated or out of scope")
        selected[x_mm] = spec
    if set(selected) != set(EXPECTED_POSITIONS_MM):
        raise PositionStudyError("exactly three 477.334-keV positions are required")
    return [selected[x_mm] for x_mm in EXPECTED_POSITIONS_MM]


def write_specs(path: Path, specs: Sequence[dict[str, Any]]) -> None:
    lines = ["# x_mm\troot_path"]
    for x_mm, spec in zip(EXPECTED_POSITIONS_MM, specs, strict=True):
        root = Path(spec["output"]).resolve()
        if "\t" in str(root) or "\n" in str(root):
            raise PositionStudyError("ROOT path cannot be represented in the TSV contract")
        lines.append(f"{x_mm:.0f}\t{root}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def require_finite_numbers(value: Any, label: str = "output") -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise PositionStudyError(f"{label} contains a non-finite number")
        return
    if isinstance(value, list):
        for index, child in enumerate(value):
            require_finite_numbers(child, f"{label}[{index}]")
        return
    if isinstance(value, dict):
        for key, child in value.items():
            require_finite_numbers(child, f"{label}.{key}")
        return
    raise PositionStudyError(f"{label} contains an unsupported JSON value")


def close(left: float, right: float, *, tolerance: float = 1e-9) -> bool:
    return math.isclose(left, right, rel_tol=tolerance, abs_tol=tolerance)


def validate_interval(record: Any, nominal: float, label: str) -> None:
    if not isinstance(record, dict):
        raise PositionStudyError(f"missing interval record: {label}")
    if not close(float(record.get("nominal", math.nan)), nominal):
        raise PositionStudyError(f"bootstrap nominal mismatch: {label}")
    if float(record.get("bootstrap_standard_error", math.nan)) < 0.0:
        raise PositionStudyError(f"negative bootstrap standard error: {label}")
    for name in ("central_68_interval", "central_95_interval"):
        bounds = record.get(name)
        if not (
            isinstance(bounds, list)
            and len(bounds) == 2
            and float(bounds[0]) <= float(bounds[1])
        ):
            raise PositionStudyError(f"malformed {name}: {label}")


def validate_raw_payload(
    payload: dict[str, Any],
    calibration_specs: Sequence[dict[str, Any]],
    validation_specs: Sequence[dict[str, Any]],
    bootstrap_replicates: int,
    bootstrap_seed: int,
) -> None:
    require_finite_numbers(payload)
    contract = payload.get("contract", {})
    if not (
        payload.get("schema_version") == SCHEMA_VERSION
        and payload.get("study") == "conditional_three_point_mc_position_resolution"
        and contract.get("energy_kev") == CENTER_ENERGY_KEV
        and contract.get("positions_mm") == [-400, 0, 400]
        and contract.get("pseudocount_pe_per_pmt") == 0.5
        and contract.get("quoted_sample") == "independent seed2 validation only"
        and "not a global or interpolation-validated" in contract.get("interpretation", "")
    ):
        raise PositionStudyError("analyzer scope/estimator contract differs from the freeze")
    bootstrap = payload.get("bootstrap", {})
    requested = bootstrap.get("requested_replicates")
    successful = bootstrap.get("successful_replicates")
    convergence = float(bootstrap.get("convergence_fraction", math.nan))
    if not (
        requested == bootstrap_replicates
        and bootstrap.get("seed") == bootstrap_seed
        and isinstance(successful, int)
        and successful <= requested
        and successful >= math.ceil(MIN_BOOTSTRAP_SUCCESS_FRACTION * requested)
        and close(convergence, successful / requested, tolerance=1e-12)
    ):
        raise PositionStudyError("position-bootstrap metadata or convergence gate failed")

    expected_by_role = {
        "calibration_seed1": calibration_specs,
        "validation_seed2": validation_specs,
    }
    samples = payload.get("samples", {})
    for role, specs in expected_by_role.items():
        rows = samples.get(role)
        if not isinstance(rows, list) or len(rows) != 3:
            raise PositionStudyError(f"analyzer did not return three {role} samples")
        by_x = {float(row.get("x_mm", math.nan)): row for row in rows}
        if set(by_x) != set(EXPECTED_POSITIONS_MM):
            raise PositionStudyError(f"analyzer returned malformed {role} positions")
        for x_mm, spec in zip(EXPECTED_POSITIONS_MM, specs, strict=True):
            row = by_x[x_mm]
            generated = row.get("generated_entries")
            detected = row.get("detected_entries")
            zero = row.get("zero_total_npe_entries")
            if not (
                row.get("root_path") == str(Path(spec["output"]).resolve())
                and generated == int(spec["events"])
                and isinstance(detected, int)
                and isinstance(zero, int)
                and detected > 0
                and zero >= 0
                and detected + zero == generated
                and close(float(row.get("zero_total_npe_fraction", math.nan)), zero / generated)
                and close(float(row.get("detected_fraction", math.nan)), detected / generated)
                and 0 <= row.get("zero_pmt0_detected_entries", -1) <= detected
                and 0 <= row.get("zero_pmt1_detected_entries", -1) <= detected
            ):
                raise PositionStudyError(f"analyzer event accounting mismatch for {role} x={x_mm}")

    calibration = payload.get("calibration_seed1", {})
    means = calibration.get("mean_u_by_x")
    if not (
        calibration.get("strictly_monotonic") is True
        and isinstance(means, list)
        and len(means) == 3
        and ((means[0] < means[1] < means[2]) or (means[0] > means[1] > means[2]))
        and abs(float(calibration.get("slope_mm_per_u", 0.0))) > 1e-12
    ):
        raise PositionStudyError("seed1 calibration is degenerate or non-monotonic")
    validate_interval(
        calibration.get("bootstrap_intercept_mm"),
        float(calibration.get("intercept_mm", math.nan)),
        "calibration intercept",
    )
    validate_interval(
        calibration.get("bootstrap_slope_mm_per_u"),
        float(calibration.get("slope_mm_per_u", math.nan)),
        "calibration slope",
    )

    metrics = payload.get("validation_seed2_position_metrics")
    if not isinstance(metrics, list) or len(metrics) != 3:
        raise PositionStudyError("analyzer did not return three seed2 metric records")
    by_x = {float(row.get("x_true_mm", math.nan)): row for row in metrics}
    if set(by_x) != set(EXPECTED_POSITIONS_MM):
        raise PositionStudyError("seed2 metric positions are malformed")
    validation_samples_by_x = {
        float(sample["x_mm"]): sample for sample in samples["validation_seed2"]
    }
    for x_mm in EXPECTED_POSITIONS_MM:
        row = by_x[x_mm]
        validation_sample = validation_samples_by_x[x_mm]
        q16 = float(row.get("q16_xhat_mm", math.nan))
        median = float(row.get("median_xhat_mm", math.nan))
        q84 = float(row.get("q84_xhat_mm", math.nan))
        bias = float(row.get("bias_mm", {}).get("nominal", math.nan))
        spread = float(row.get("rms_spread_mm", {}).get("nominal", math.nan))
        rmse = float(row.get("rmse_mm", {}).get("nominal", math.nan))
        central = float(row.get("central68_half_width_mm", {}).get("nominal", math.nan))
        if not (
            row.get("detected_entries") == validation_sample["detected_entries"]
            and q16 <= median <= q84
            and spread >= 0.0
            and rmse >= 0.0
            and central >= 0.0
            and close(central, 0.5 * (q84 - q16))
            and close(rmse * rmse, spread * spread + bias * bias, tolerance=1e-8)
        ):
            raise PositionStudyError(f"inconsistent seed2 position metrics at x={x_mm}")
        validate_interval(row.get("bias_mm"), bias, f"bias x={x_mm}")
        validate_interval(row.get("rms_spread_mm"), spread, f"RMS spread x={x_mm}")
        validate_interval(row.get("rmse_mm"), rmse, f"RMSE x={x_mm}")
        validate_interval(
            row.get("central68_half_width_mm"), central, f"central68 x={x_mm}"
        )
    if payload.get("quoted_validation_summary", {}).get(
        "single_global_resolution_reported"
    ) is not False:
        raise PositionStudyError("analyzer incorrectly labels a global position resolution")


def input_provenance(
    label: str,
    specs: Sequence[dict[str, Any]],
    snapshot: dict[Path, str],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for x_mm, spec in zip(EXPECTED_POSITIONS_MM, specs, strict=True):
        root = Path(spec["output"]).resolve()
        rat_manifest = root.with_suffix(".manifest.json")
        validation = root.with_suffix(".validation.json")
        records.append(
            {
                "role": label,
                "x_mm": x_mm,
                "point": spec["point"],
                "events": spec["events"],
                "worker_seed_first": spec["seed"],
                "worker_seed_last": spec["seed_last_worker"],
                "root_path": str(root),
                "root_sha256": snapshot[root],
                "rat_manifest_path": str(rat_manifest),
                "rat_manifest_sha256": snapshot[rat_manifest],
                "validation_path": str(validation),
                "validation_sha256": snapshot[validation],
            }
        )
    return records


def command_run(arguments: argparse.Namespace) -> None:
    if arguments.bootstrap_replicates < MIN_BOOTSTRAP_REPLICATES:
        raise PositionStudyError(
            f"production requires at least {MIN_BOOTSTRAP_REPLICATES} bootstrap replicates"
        )
    if not 0 <= arguments.bootstrap_seed <= 9_223_372_036_854_775_807:
        raise PositionStudyError("bootstrap seed is outside the supported signed-64-bit range")
    design_path = arguments.design.expanduser().resolve()
    design = load_json(design_path)
    verify_conditional_design(design, design_path)
    calibration_dir = arguments.calibration_output_dir.expanduser().resolve()
    validation_dir = arguments.validation_output_dir.expanduser().resolve()
    output_dir = arguments.output_dir.expanduser().resolve()
    if len({calibration_dir, validation_dir, output_dir}) != 3:
        raise PositionStudyError("calibration, validation, and result directories must differ")
    if output_dir.exists() and (not output_dir.is_dir() or any(output_dir.iterdir())):
        raise PositionStudyError("result directory must be absent or empty")

    calibration_all = complete_specs(design, design_path, calibration_dir)
    validation_all = complete_specs(design, design_path, validation_dir)
    verify_seed_role(
        label="calibration_seed1",
        design=design,
        output_dir=calibration_dir,
        specs=calibration_all,
        expected_base_seed=EXPECTED_CALIBRATION_BASE_SEED,
    )
    verify_seed_role(
        label="validation_seed2",
        design=design,
        output_dir=validation_dir,
        specs=validation_all,
        expected_base_seed=EXPECTED_VALIDATION_BASE_SEED,
    )
    try:
        mono.assert_independent_seed_ranges(
            [("calibration_seed1", calibration_all), ("validation_seed2", validation_all)]
        )
    except mono.StudyError as error:
        raise PositionStudyError(str(error)) from error
    calibration_specs = select_center_specs(design, calibration_all)
    validation_specs = select_center_specs(design, validation_all)
    central_roots = [
        Path(spec["output"]).resolve()
        for spec in [*calibration_specs, *validation_specs]
    ]
    if len(set(central_roots)) != 6:
        raise PositionStudyError("the six central-energy ROOT inputs are not unique")
    run_manifests = [
        calibration_dir / "run_manifest.json",
        validation_dir / "run_manifest.json",
    ]
    wrapper_path = Path(__file__).resolve()
    race_paths = [
        design_path,
        *run_manifests,
        wrapper_path,
        ANALYZER_PATH.resolve(),
        Path(mono.__file__).resolve(),
    ]
    for root in central_roots:
        race_paths.extend(
            [root, root.with_suffix(".manifest.json"), root.with_suffix(".validation.json")]
        )
    pre_analysis_hashes = hash_snapshot(race_paths)

    with tempfile.TemporaryDirectory(prefix="md_mono_e_position_") as temporary_raw:
        temporary = Path(temporary_raw)
        binary, build = compile_analyzer(temporary)
        calibration_tsv = temporary / "calibration_seed1.tsv"
        validation_tsv = temporary / "validation_seed2.tsv"
        raw_output = temporary / "raw_position_resolution.json"
        write_specs(calibration_tsv, calibration_specs)
        write_specs(validation_tsv, validation_specs)
        command = [
            str(binary),
            "--calibration-specs",
            str(calibration_tsv),
            "--validation-specs",
            str(validation_tsv),
            "--output",
            str(raw_output),
            "--bootstrap-replicates",
            str(arguments.bootstrap_replicates),
            "--bootstrap-seed",
            str(arguments.bootstrap_seed),
        ]
        subprocess.run(command, cwd=PROJECT_ROOT, check=True)
        payload = load_json(raw_output)
        validate_raw_payload(
            payload,
            calibration_specs,
            validation_specs,
            arguments.bootstrap_replicates,
            arguments.bootstrap_seed,
        )

    post_analysis_hashes = hash_snapshot(race_paths)
    if post_analysis_hashes != pre_analysis_hashes:
        changed = sorted(
            str(path)
            for path in set(pre_analysis_hashes) | set(post_analysis_hashes)
            if pre_analysis_hashes.get(path) != post_analysis_hashes.get(path)
        )
        raise PositionStudyError(
            "analysis input changed while the analyzer was running: " + ", ".join(changed)
        )
    payload.update(
        {
            "schema_version": SCHEMA_VERSION,
            "conditional_optical_model": {
                "r_eff_flat_wet_dry": EXPECTED_R_EFF,
                "gdls_attenuation_scale": EXPECTED_GDLS_ATTENUATION_SCALE,
                "pmt_efficiency_corr_id0_id1": list(mono.PMT_EFFICIENCY_CORR),
                "fitted_additional_channel_noise_applied": False,
                "scope": (
                    "conditional on the exact-Cs Lscale=2, R_eff=0.56, GM1 optical "
                    "node; this does not resolve the joint spatial optical ridge"
                ),
            },
            "quality_gate": {
                "exact_conditional_design": True,
                "all_nine_points_complete_in_each_seed": True,
                "all_worker_seed_ranges_disjoint": True,
                "six_central_energy_root_inputs_unique": True,
                "analyzer_event_and_pmt_vector_qa": True,
                "bootstrap_success_fraction_at_least_0p99": True,
                "pass": True,
            },
            "required_followup": {
                "fresh_mc_positions_mm": [-200, 200],
                "data_positions_cm_when_available": [-20, 20],
                "purpose": (
                    "validate interpolation, nonlinearity, and Data/MC transfer before "
                    "quoting one global detector position resolution"
                ),
                "current_result_is_global_or_interpolation_resolution": False,
            },
            "provenance": {
                "design_path": str(design_path),
                "design_sha256": pre_analysis_hashes[design_path],
                "calibration_run_manifest_path": str(run_manifests[0]),
                "calibration_run_manifest_sha256": pre_analysis_hashes[
                    run_manifests[0]
                ],
                "validation_run_manifest_path": str(run_manifests[1]),
                "validation_run_manifest_sha256": pre_analysis_hashes[run_manifests[1]],
                "wrapper_path": str(wrapper_path),
                "wrapper_sha256": pre_analysis_hashes[wrapper_path],
                "mono_e_driver_path": str(Path(mono.__file__).resolve()),
                "mono_e_driver_sha256": pre_analysis_hashes[
                    Path(mono.__file__).resolve()
                ],
                "analyzer_path": str(ANALYZER_PATH.resolve()),
                "analyzer_sha256": pre_analysis_hashes[ANALYZER_PATH.resolve()],
                "build": build,
                "central_energy_inputs": [
                    *input_provenance(
                        "calibration_seed1", calibration_specs, pre_analysis_hashes
                    ),
                    *input_provenance(
                        "validation_seed2", validation_specs, pre_analysis_hashes
                    ),
                ],
            },
        }
    )
    if output_dir.exists() and (not output_dir.is_dir() or any(output_dir.iterdir())):
        raise PositionStudyError("result directory became nonempty during analysis")
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = output_dir / SUMMARY_NAME
    write_json(summary_path, payload)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "study": "conditional_three_point_mc_position_resolution_analysis",
        "summary_path": str(summary_path.resolve()),
        "summary_sha256": sha256(summary_path),
        "design_sha256": pre_analysis_hashes[design_path],
        "calibration_run_manifest_sha256": pre_analysis_hashes[run_manifests[0]],
        "validation_run_manifest_sha256": pre_analysis_hashes[run_manifests[1]],
        "wrapper_sha256": pre_analysis_hashes[wrapper_path],
        "analyzer_sha256": pre_analysis_hashes[ANALYZER_PATH.resolve()],
        "bootstrap_replicates": arguments.bootstrap_replicates,
        "bootstrap_seed": arguments.bootstrap_seed,
        "quality_gate_pass": True,
        "global_or_interpolation_resolution": False,
    }
    manifest_path = output_dir / MANIFEST_NAME
    write_json(manifest_path, manifest)
    print(f"Position-resolution summary: {summary_path}")
    print(f"Analysis manifest: {manifest_path}")


def command_self_test() -> None:
    with tempfile.TemporaryDirectory(prefix="md_mono_e_position_selftest_") as raw:
        temporary = Path(raw)
        binary, _ = compile_analyzer(temporary)
        raw_output = temporary / "synthetic_summary.json"
        subprocess.run(
            [str(binary), "--self-test", "--output", str(raw_output)],
            cwd=PROJECT_ROOT,
            check=True,
        )
        payload = load_json(raw_output)

        def fake_specs(role: str) -> list[dict[str, Any]]:
            rows = sorted(payload["samples"][role], key=lambda row: row["x_mm"])
            return [
                {
                    "point": f"synthetic_{role}_{row['x_mm']}",
                    "output": row["root_path"],
                    "events": row["generated_entries"],
                }
                for row in rows
            ]

        validate_raw_payload(
            payload,
            fake_specs("calibration_seed1"),
            fake_specs("validation_seed2"),
            20,
            980007,
        )
    print("analyze_position_resolution wrapper self-test PASS")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--design", type=Path)
    parser.add_argument("--calibration-output-dir", type=Path)
    parser.add_argument("--validation-output-dir", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--bootstrap-replicates", type=int, default=500)
    parser.add_argument("--bootstrap-seed", type=int, default=2026082201)
    arguments = parser.parse_args()
    required = (
        arguments.design,
        arguments.calibration_output_dir,
        arguments.validation_output_dir,
        arguments.output_dir,
    )
    if not arguments.self_test and any(value is None for value in required):
        parser.error(
            "--design, --calibration-output-dir, --validation-output-dir, and "
            "--output-dir are required"
        )
    return arguments


def main() -> int:
    try:
        arguments = parse_arguments()
        if arguments.self_test:
            command_self_test()
        else:
            command_run(arguments)
        return 0
    except (PositionStudyError, mono.StudyError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
