#!/usr/bin/env python3
"""Two-phase, one-shot Cs-137 +/-20 cm fixed-model spatial validation."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any


HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
WRAPPER = Path(__file__).resolve()
ANALYZER = HERE / "analyze_cs137_spatial_validation.cpp"
PROTOCOL = HERE / "CS137_SPATIAL_VALIDATION_PROTOCOL.md"
SYNTHETIC = HERE / "tests/make_cs137_spatial_validation_synthetic.cpp"
CORE_FITTER = HERE.parent / "data_mc_template_fit/fit_cs137_template.cpp"
CALIBRATION_DIR = (
    REPO / "results/data_mc/template_fit/"
    "20260820_gm1_fine_full_w0_alpha0988_b26_nominal"
)
CALIBRATION_FIT = CALIBRATION_DIR / "fit_result.json"
CALIBRATION_PROVENANCE = CALIBRATION_DIR / "PROVENANCE.json"
DRIVER = REPO / "simulation/studies/data_mc_optical_scan/optical_scan.py"
ENV = REPO / "simulation/env.sh"

NEW_DESIGN = (
    REPO / "simulation/studies/data_mc_optical_scan/generated/"
    "cs137_l1_r057_gm1_xpm200_20260824/design.json"
)
NEW_GRID = (
    REPO / "simulation/studies/data_mc_optical_scan/"
    "grid_cs137_l1_r057_gm1_xpm200.json"
)
NEW_MANIFEST = (
    REPO / "results/simulation/data_mc_optical_scan/"
    "20260824_cs137_l1_r057_gm1_xpm200_300000evt/run_manifest.json"
)
FINE_MANIFEST = (
    REPO / "results/simulation/data_mc_optical_scan/"
    "20260820_cs137_template_r_eff_gm1_fine_300000evt/run_manifest.json"
)
BACKGROUND = REPO / "data/final_module/optical_gel/background_1hr_prod.root"
OUTPUT = REPO / "results/data_mc/systematics/20260824_cs137_l1_r057_gm1_spatial_xpm200_validation_v1"
PREFLIGHT = NEW_DESIGN.parent / "CS137_SPATIAL_VALIDATION_PREFLIGHT_V2.json"
SUPERSEDED_PREFLIGHT = NEW_DESIGN.parent / "CS137_SPATIAL_VALIDATION_PREFLIGHT.json"

EXPECTED_NEW_DESIGN_SHA256 = "f4871100f283eecd64b78495b739eb50db88f1fee51670cf54aff5b0e91f38c0"
EXPECTED_NEW_GRID_SHA256 = "cb488741e9114a42f23c3c58f7a4f8564c822f6519cb033eada6b93b15805bae"
EXPECTED_NEW_MANIFEST_SHA256 = "5dca5f345260bade24e5ead68b0b189d82a58d65a6374420bb9c94ef556d12fb"
EXPECTED_FINE_MANIFEST_SHA256 = "8985c920b5dd6bc9d4302cddac98046864f3b02c65d196c501471bf48f34b468"
EXPECTED_DRIVER_SHA256 = "3fb5be6feca8c582af28d0cac221f7cccdba2d3b9e34e061c8b3df21c5cf7db3"
EXPECTED_CALIBRATION_FIT_SHA256 = "6c4a9ffb4f062ded6d5b4f7560802f656c267676f5fc1186aa209153e4b7d0d3"
EXPECTED_CALIBRATION_PROVENANCE_SHA256 = "35fa7f40bfbef549d0542978eaf9b857c56bd1fd6d1b1e848869d88eb1220a67"
HISTORICAL_DRY_MANIFEST_SHA256 = "07d5b690f6178b68dee89b658b66ea3a0d296afa488c493243a22e0ce53b7775"
EXPECTED_SUPERSEDED_PREFLIGHT_SHA256 = "3e6edc9d5d18d61d9aca98a5c37d4b947d77b34182c7a9e1f95841b9e3ba278c"

EXPECTED_DATA_HASHES = {
    -400: "d1cfdcce95c4e28966c252b15d8ed8250e5bd0426b4787cb8efcca26a76a549b",
    -200: "7b588bb83d96b76903b27e3472038df2e84ad1f8c31455a6c1edd3c3c7521018",
    0: "cb7eab1a6baa2008dbe4b06d51377598180f28a7b047a45dca9ef5c73e0f5fe3",
    200: "911e9fce78e591aad98b6f3ea6158fcae0883203f494ec57f4bea5f7bb71206b",
    400: "dce83d10125a1322e661c10a788103871e0ffeabca5bde95b2383b3d6f9f31af",
}
EXPECTED_BACKGROUND_SHA256 = "c505fde5e1284c24e17472b6577b9068fe64a2b41a5a699aa638e49a16b4205d"
EXPECTED_MC_HASHES = {
    -400: "d4aec3b2c6ea7e05713f2768a113ed33c9f89a2b8d8528e2ff18aea126442044",
    -200: "03351f46017a5537b327126e01473668aa6a5d8849754fca0821f22e6c707aae",
    0: "d111acbcf0a568b650d33d7fd3243c987c7d81a85affdce012721eaa21d719a7",
    200: "a12ac096f41c2221ad3ff7e8b3cdf84dd615eba6a0c734c475057ad9381f10ab",
    400: "439eae0350c2a2832503531e51742a5594e2dacfe86a52a6c79a7fd3801bf85c",
}

EVENTS = 300_000
JOBS_PER_RUN = 24
TOYS = 500
ANALYSIS_JOBS = 8
ALPHA_SCALE = 0.988
FIXED_R = 0.57
FIXED_A = 0.0
FIXED_GAIN = 1.0
PRIMARY_MIN_P = 0.01
PRIMARY_MIN_EXCEED = 5


class ContractError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def sha256(path: Path) -> str:
    require(path.is_file() and path.stat().st_size > 0, f"missing/empty file: {path}")
    return sha256_any(path)


def sha256_any(path: Path) -> str:
    require(path.is_file(), f"missing file: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(payload, dict), f"expected JSON object: {path}")
    return payload


def write_json(path: Path, payload: Any, *, exclusive: bool = False) -> None:
    mode = "x" if exclusive else "w"
    with path.open(mode, encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def verify_sealed_files(output_root: Path, seal_payload: dict[str, Any]) -> None:
    sealed = seal_payload.get("sealed_files")
    require(isinstance(sealed, dict) and sealed, "primary seal has no file inventory")
    for relative, expected in sealed.items():
        require(isinstance(relative, str) and isinstance(expected, str) and
                len(expected) == 64, "malformed primary sealed-file entry")
        path = (output_root / relative).resolve()
        require(path.is_relative_to(output_root.resolve()),
                "primary seal path escapes output directory")
        require(sha256_any(path) == expected, f"sealed primary file changed: {relative}")


def finite(text: str, label: str) -> float:
    try:
        value = float(text)
    except ValueError as error:
        raise ContractError(f"invalid numeric {label}: {text}") from error
    require(math.isfinite(value), f"non-finite {label}")
    return value


def data_path(x_mm: int) -> Path:
    names = {
        -400: "Cs137_-40cm_1hr_prod.root",
        -200: "Cs137_-20cm_1hr_prod.root",
        0: "Cs137_1hr_prod.root",
        200: "Cs137_+20cm_1hr_prod.root",
        400: "Cs137_+40cm_1hr_prod.root",
    }
    return REPO / "data/final_module/optical_gel" / names[x_mm]


POSITION_SPECS = {
    "p200": {
        "x_mm": 200, "role": "primary_new_position_validation",
        "window": [63.0, 105.0], "seed": 2026082411,
        "point": "source_x_p200_primary", "manifest": "new",
    },
    "m400": {
        "x_mm": -400, "role": "existing_calibration_anchor_context_only",
        "window": [71.0, 118.0], "seed": 2026082412,
        "point": "ptfe_common_flat_reflectivity_0p57__source_x_mm_m400",
        "manifest": "fine",
    },
    "center": {
        "x_mm": 0, "role": "existing_calibration_anchor_context_only",
        "window": [35.0, 58.0], "seed": 2026082413,
        "point": "ptfe_common_flat_reflectivity_0p57__source_x_mm_0",
        "manifest": "fine",
    },
    "p400": {
        "x_mm": 400, "role": "existing_calibration_anchor_context_only",
        "window": [91.0, 151.0], "seed": 2026082414,
        "point": "ptfe_common_flat_reflectivity_0p57__source_x_mm_400",
        "manifest": "fine",
    },
    "m200": {
        "x_mm": -200, "role": "lower_trust_diagnostic_only",
        "window": [53.0, 88.0], "seed": 2026082415,
        "point": "source_x_m200_diagnostic", "manifest": "new",
    },
}
PHASE1 = ["p200"]
PHASE2 = ["m400", "center", "p400", "m200"]


def baseline_parameters(x_mm: float) -> dict[str, Any]:
    return {
        "gdls_abs_length_mm": None,
        "gdls_attenuation_scale": 1.0,
        "gdls_force_full_record_override": False,
        "light_yield_ph_per_mev": 8000.0,
        "pmt0_efficiency_corr": 1.1545479515879176,
        "pmt1_efficiency_corr": 0.8661398590025138,
        "pmt_pde_scale": 1.0,
        "ptfe_dry_coverage": 1.0,
        "ptfe_dry_flat_reflectivity": 0.57,
        "ptfe_dry_scale": 1.0,
        "ptfe_wet_coverage": 1.0,
        "ptfe_wet_flat_reflectivity": 0.57,
        "ptfe_wet_scale": 1.0,
        "rtv_abs_length_mm": None,
        "source_x_mm": float(x_mm),
    }


def source_paths() -> list[Path]:
    return [WRAPPER, ANALYZER, PROTOCOL, SYNTHETIC, CORE_FITTER, DRIVER]


def companion_paths(run: dict[str, Any]) -> set[Path]:
    output = Path(run["output"]).resolve()
    paths = {
        output,
        output.with_suffix(".validation.json"),
        output.with_suffix(".manifest.json"),
        Path(run["macro"]).resolve(),
        Path(run["initializer"]).resolve(),
        Path(run["parameters_file"]).resolve(),
    }
    rat_manifest = load_json(output.with_suffix(".manifest.json"))
    for entry in rat_manifest.get("inputs", {}).get("declared", []):
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            raw = Path(entry["path"])
            paths.add((raw if raw.is_absolute() else REPO / raw).resolve())
    return paths


def validate_run(run: dict[str, Any], spec: dict[str, Any]) -> Path:
    x_mm = int(spec["x_mm"])
    require(run.get("source") == "Cs137", "spatial run source must be Cs137")
    require(run.get("status") in {"complete", "skipped_complete"}, "incomplete spatial MC run")
    require(run.get("events") == EVENTS and run.get("jobs") == JOBS_PER_RUN,
            "spatial run event/job mismatch")
    require(run.get("gdls_override") is None, "unexpected GdLS override")
    seed = int(run.get("seed"))
    require(run.get("seed_last_worker") == seed + JOBS_PER_RUN - 1,
            "worker seed range mismatch")
    parameters = load_json(Path(run["parameters_file"]).resolve())
    require(parameters.get("parameters") == baseline_parameters(x_mm),
            f"optical parameter transfer mismatch at x={x_mm}")
    require(parameters.get("gdls_override") is None, "parameters GdLS override mismatch")
    output = Path(run["output"]).resolve()
    require(run.get("output_sha256") == EXPECTED_MC_HASHES[x_mm],
            f"manifest MC hash mismatch at x={x_mm}")
    require(sha256(output) == EXPECTED_MC_HASHES[x_mm],
            f"MC file hash mismatch at x={x_mm}")
    validation = load_json(output.with_suffix(".validation.json"))
    require(validation.get("schema_version") == 2 and validation.get("ok") is True and
            validation.get("output_entries") == EVENTS and
            validation.get("processed_ds_events") == EVENTS and
            validation.get("expected_ds_events") == EVENTS and
            validation.get("meta_entries") == JOBS_PER_RUN and
            validation.get("warnings") == [] and validation.get("error") == "",
            f"MC validation failed at x={x_mm}")
    return output


def validate_inputs() -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    require(sha256(NEW_DESIGN) == EXPECTED_NEW_DESIGN_SHA256, "new design hash changed")
    require(sha256(NEW_GRID) == EXPECTED_NEW_GRID_SHA256, "new grid hash changed")
    require(sha256(NEW_MANIFEST) == EXPECTED_NEW_MANIFEST_SHA256, "new manifest hash changed")
    require(sha256(FINE_MANIFEST) == EXPECTED_FINE_MANIFEST_SHA256, "fine manifest hash changed")
    require(sha256(DRIVER) == EXPECTED_DRIVER_SHA256, "optical driver hash changed")
    require(sha256(CALIBRATION_FIT) == EXPECTED_CALIBRATION_FIT_SHA256,
            "nominal calibration fit hash changed")
    require(sha256(CALIBRATION_PROVENANCE) == EXPECTED_CALIBRATION_PROVENANCE_SHA256,
            "nominal calibration provenance hash changed")
    require(sha256(SUPERSEDED_PREFLIGHT) == EXPECTED_SUPERSEDED_PREFLIGHT_SHA256,
            "superseded preflight record changed")
    calibration = load_json(CALIBRATION_FIT)
    best = calibration.get("best_fit", {})
    contract = calibration.get("fit_contract", {})
    require(best.get("R_eff") == FIXED_R and best.get("r_extra") == FIXED_A and
            best.get("latent_profiler_converged") is True and
            float(best.get("latent_profiler_max_scaled_kkt_score")) < 1e-5 and
            float(best.get("latent_profiler_relative_deviance_change")) < 2e-9,
            "nominal R/a calibration state mismatch")
    require(contract.get("finite_mc_likelihood_enabled") is True and
            contract.get("R_eff_evaluation_mode") == "direct simulated nodes only; no interpolation" and
            contract.get("background_alpha_scale") == ALPHA_SCALE and
            contract.get("npe_per_charge_unit") == 0.003047797883 and
            contract.get("bin_width_nominal_npe") == 1,
            "nominal calibration likelihood contract mismatch")
    require(sha256(BACKGROUND) == EXPECTED_BACKGROUND_SHA256, "background hash changed")
    for x_mm, expected in EXPECTED_DATA_HASHES.items():
        require(sha256(data_path(x_mm)) == expected, f"Data hash changed at x={x_mm}")

    design = load_json(NEW_DESIGN)
    require(design.get("schema_version") == 2, "new design schema mismatch")
    require(design.get("grid_sha256") == EXPECTED_NEW_GRID_SHA256, "design grid hash mismatch")
    require(design.get("input_sha256", {}).get(str(DRIVER)) == EXPECTED_DRIVER_SHA256,
            "design driver hash mismatch")
    design_points = {point["id"]: point for point in design.get("points", [])}
    require(set(design_points) == {"source_x_p200_primary", "source_x_m200_diagnostic"},
            "new design point universe changed")
    for point_id, x_mm in (("source_x_p200_primary", 200),
                           ("source_x_m200_diagnostic", -200)):
        require(design_points[point_id].get("parameters") == baseline_parameters(x_mm),
                f"new design parameters changed: {point_id}")

    manifests = {"new": load_json(NEW_MANIFEST), "fine": load_json(FINE_MANIFEST)}
    require(manifests["new"].get("design_sha256") == EXPECTED_NEW_DESIGN_SHA256,
            "new manifest design hash mismatch")
    for payload in manifests.values():
        require(payload.get("events_per_source_point") == EVENTS and
                payload.get("jobs_per_run") == JOBS_PER_RUN,
                "manifest events/jobs mismatch")
    runs_by_point: dict[str, dict[str, Any]] = {}
    for payload in manifests.values():
        for run in payload.get("runs", []):
            if run.get("source") == "Cs137":
                runs_by_point[run.get("point", "")] = run
    result: dict[str, dict[str, Any]] = {}
    owned_ranges: list[tuple[int, int, str]] = []
    all_assets: set[Path] = {
        NEW_DESIGN.resolve(), NEW_GRID.resolve(), NEW_MANIFEST.resolve(),
        FINE_MANIFEST.resolve(), BACKGROUND.resolve(), CALIBRATION_FIT.resolve(),
        CALIBRATION_PROVENANCE.resolve(), SUPERSEDED_PREFLIGHT.resolve(),
    }
    all_assets.update(path.resolve() for path in source_paths())
    for label, spec in POSITION_SPECS.items():
        run = runs_by_point.get(str(spec["point"]))
        require(isinstance(run, dict), f"missing MC run for {label}")
        root = validate_run(run, spec)
        x_mm = int(spec["x_mm"])
        result[label] = {**spec, "data": data_path(x_mm).resolve(), "mc": root, "run": run}
        owned_ranges.append((int(run["seed"]), int(run["seed_last_worker"]), label))
        all_assets.update(companion_paths(run))
        all_assets.add(data_path(x_mm).resolve())
    require(len({seed for low, high, _ in owned_ranges for seed in range(low, high + 1)})
            == len(owned_ranges) * JOBS_PER_RUN, "owned MC worker seeds overlap")

    owned_outputs = {str(row["mc"]) for row in result.values()}
    manifest_records: list[dict[str, str]] = []
    collisions: list[dict[str, Any]] = []
    external_ranges = 0
    for path in sorted((REPO / "results/simulation").rglob("run_manifest.json")):
        payload = load_json(path)
        runs = payload.get("runs") if isinstance(payload, dict) else None
        if not isinstance(runs, list):
            continue
        manifest_records.append({"path": str(path.resolve()), "sha256": sha256(path)})
        for run in runs:
            if not isinstance(run, dict) or run.get("status") in {"pending", "dry_run"}:
                continue
            if str(Path(run.get("output", "")).resolve()) in owned_outputs:
                continue
            low, high = run.get("seed"), run.get("seed_last_worker")
            if not isinstance(low, int) or not isinstance(high, int) or high < low:
                continue
            external_ranges += 1
            for own_low, own_high, label in owned_ranges:
                if max(low, own_low) <= min(high, own_high):
                    collisions.append({"owned": label, "external_manifest": str(path),
                                       "external_range": [low, high]})
    require(not collisions, f"global worker-seed collision: {collisions[:1]}")
    all_assets.update(Path(row["path"]) for row in manifest_records)
    snapshot = {
        str(path): {"sha256": sha256(path), "size": path.stat().st_size}
        for path in sorted(all_assets)
    }
    audit = {
        "positions": 5,
        "events_per_position": EVENTS,
        "owned_worker_seeds": len(owned_ranges) * JOBS_PER_RUN,
        "global_manifest_count": len(manifest_records),
        "external_ranges_checked": external_ranges,
        "collisions": collisions,
        "global_manifests": manifest_records,
        "snapshot": snapshot,
    }
    return result, audit


def compile_cpp(source: Path, output: Path) -> dict[str, Any]:
    compiler = shutil.which(os.environ.get("CXX", "g++"))
    root_config = shutil.which("root-config")
    require(compiler is not None and root_config is not None,
            "g++/root-config unavailable; source simulation/env.sh")
    cflags = subprocess.check_output([root_config, "--cflags"], text=True).split()
    libs = subprocess.check_output([root_config, "--libs"], text=True).split()
    command = [compiler, "-std=c++17", "-O2", "-Wall", "-Wextra", "-pedantic",
               *cflags, str(source), "-o", str(output), *libs]
    subprocess.run(command, check=True)
    return {"command": command, "binary_sha256": sha256(output),
            "compiler": subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
            "root_version": subprocess.check_output([root_config, "--version"], text=True).strip()}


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
    logs = [math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1) +
            k * math.log(p) + (n - k) * math.log1p(-p)
            for k in range(low, high + 1)]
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


def splitmix64(value: int) -> int:
    mask = (1 << 64) - 1
    value = (value + 0x9E3779B97F4A7C15) & mask
    value = ((value ^ (value >> 30)) * 0xBF58476D1CE4E5B9) & mask
    value = ((value ^ (value >> 27)) * 0x94D049BB133111EB) & mask
    return (value ^ (value >> 31)) & mask


def poisson_deviance(observed: float, expected: float) -> float:
    require(observed >= 0.0 and expected > 0.0 and
            math.isfinite(observed) and math.isfinite(expected),
            "invalid independently reconstructed Poisson term")
    if observed == 0.0:
        return 2.0 * expected
    return 2.0 * (expected - observed + observed * math.log(observed / expected))


def backend_command(binary: Path, spec: dict[str, Any], output: Path,
                    toys: int, jobs: int) -> list[str]:
    return [
        str(binary), "--data", str(spec["data"]), "--background", str(BACKGROUND),
        "--mc", str(spec["mc"]), "--output", str(output),
        "--label", str(spec["label"]), "--role", str(spec["role"]),
        "--x-mm", str(spec["x_mm"]), "--window-low", repr(spec["window"][0]),
        "--window-high", repr(spec["window"][1]), "--alpha-scale", repr(ALPHA_SCALE),
        "--npe-per-charge", "0.003047797883", "--xmax", "400",
        "--expected-events", str(spec["expected_events"]), "--toys", str(toys),
        "--jobs", str(jobs), "--seed", str(spec["seed"]),
    ]


def run_backend(binary: Path, spec: dict[str, Any], output: Path,
                toys: int, jobs: int) -> list[str]:
    require(not output.exists(), f"backend output already exists: {output}")
    command = backend_command(binary, spec, output, toys, jobs)
    completed = subprocess.run(command, text=True, capture_output=True, check=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    (output.parent / f"{output.name}.log").write_text(
        completed.stdout + completed.stderr, encoding="utf-8")
    require(completed.returncode == 0, f"backend failed for {spec['label']}: {completed.stderr}")
    return command


def evaluate_backend(directory: Path, spec: dict[str, Any], toys: int) -> dict[str, Any]:
    status_path = directory / "backend_status.json"
    state_path = directory / "profiled_state.tsv"
    toys_path = directory / "toys.tsv"
    status = load_json(status_path)
    require(status.get("schema_version") == 1 and status.get("status") == "complete",
            "backend status contract mismatch")
    require(status.get("label") == spec["label"] and status.get("role") == spec["role"],
            "backend position identity mismatch")
    require(float(status.get("x_mm")) == float(spec["x_mm"]), "backend x mismatch")
    require(status.get("window_npe_half_open") == spec["window"], "backend window mismatch")
    require(math.isclose(float(status.get("background_alpha_scale")), ALPHA_SCALE,
                         rel_tol=0.0, abs_tol=1e-15), "backend alpha mismatch")
    require(status.get("fixed_a") == FIXED_A and status.get("fixed_gain") == FIXED_GAIN,
            "backend fixed a/g mismatch")
    require(status.get("zero_width_kernel_continuity_verified") is True,
            "backend zero-width kernel continuity gate missing")
    contract = status.get("toy_contract", {})
    require(contract.get("requested") == toys and contract.get("failed") == 0,
            "backend toy count/failure mismatch")
    require(contract.get("tail") == "D_toy >= D_observed", "backend tail mismatch")
    require(contract.get("base_seed") == spec["seed"], "backend toy seed mismatch")
    require(contract.get("generation") ==
            "m~Pois(fitted lambda); one raw off~Pois(fitted b); on~Pois(fitted exposure*lambda+alpha*b)",
            "backend generation contract mismatch")
    require(contract.get("refit") ==
            "same fixed-node a=0,g=1 full latent likelihood with exposure/lambda/off profiled",
            "backend refit contract mismatch")
    nominal_profiler = status.get("nominal_profiler", {})
    require(float(nominal_profiler.get("maximum_scaled_kkt")) < 1e-5 and
            float(nominal_profiler.get("relative_deviance_change")) < 2e-9 and
            int(nominal_profiler.get("iterations")) > 0,
            "nominal profiler gate failed")
    convergence = status.get("convergence", {})
    require(float(convergence.get("maximum_scaled_kkt")) < 1e-5,
            "backend KKT gate failed")
    require(float(convergence.get("maximum_relative_deviance_change")) < 2e-9,
            "backend relative-deviance gate failed")
    observed = float(status.get("observed_deviance"))
    require(math.isfinite(observed) and observed >= 0.0, "invalid observed deviance")
    with state_path.open(encoding="utf-8", newline="") as stream:
        state_rows = list(csv.DictReader(stream, delimiter="\t"))
    require(state_rows and state_rows[0].get("component") == "deviance",
            "profiled state lacks reported deviance")
    reported_state_deviance = finite(state_rows[0]["fitted"], "reported state deviance")
    components = [row for row in state_rows
                  if row.get("component") in {"mc_lambda", "off_mean", "on_mean"}]
    require(components and {row["component"] for row in components} ==
            {"mc_lambda", "off_mean", "on_mean"},
            "profiled state lacks independent deviance components")
    seen_components: set[tuple[str, int]] = set()
    reconstructed = 0.0
    for row in components:
        coordinate = int(row["coordinate"])
        key = (row["component"], coordinate)
        require(key not in seen_components, "duplicate profiled-state deviance component")
        seen_components.add(key)
        reconstructed += poisson_deviance(
            finite(row["observed"], f"{key} observed"),
            finite(row["fitted"], f"{key} fitted"),
        )
    tolerance = max(1e-5, 1e-8 * max(1.0, abs(observed)))
    require(abs(reported_state_deviance - observed) <= tolerance,
            "reported state deviance differs from backend observed deviance")
    require(abs(reconstructed - observed) <= tolerance,
            "independently reconstructed H0 deviance differs from observed deviance")
    accounting = status.get("input_accounting", {})
    require(int(accounting.get("data_entries")) > 0 and
            int(accounting.get("background_entries")) > 0 and
            int(accounting.get("data_tree_cycle")) > 0 and
            int(accounting.get("background_tree_cycle")) > 0 and
            float(accounting.get("data_duration_seconds")) > 0.0 and
            float(accounting.get("background_duration_seconds")) > 0.0 and
            int(accounting.get("mc_generated")) == spec["expected_events"],
            "backend event/tree/live-time accounting failed")
    with toys_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    require(len(rows) == toys, "wrong toy row count")
    require([int(row["toy_index"]) for row in rows] == list(range(toys)),
            "toy IDs missing/duplicated")
    exceed = 0
    maximum_kkt = 0.0
    maximum_relative = 0.0
    for row in rows:
        require(row["status"] == "ok" and row["error"] == "", "failed toy row")
        toy_index = int(row["toy_index"])
        require(int(row["toy_seed"]) == splitmix64(int(spec["seed"]) ^ toy_index),
                "per-toy deterministic seed mismatch")
        deviance = finite(row["deviance"], "toy deviance")
        require(deviance >= 0.0, "negative toy deviance")
        kkt = finite(row["maximum_scaled_kkt"], "toy KKT")
        relative = finite(row["relative_deviance_change"], "toy relD")
        require(kkt < 1e-5 and relative < 2e-9, "per-toy convergence gate failed")
        maximum_kkt = max(maximum_kkt, kkt)
        maximum_relative = max(maximum_relative, relative)
        exceed += int(deviance >= observed)
    p_value = (exceed + 1) / (toys + 1)
    is_primary = spec["label"] == "p200"
    gate_pass = p_value >= PRIMARY_MIN_P if is_primary else None
    if is_primary:
        minimum_exceed = math.ceil(PRIMARY_MIN_P * (toys + 1) - 1.0)
        require(gate_pass == (exceed >= minimum_exceed),
                "primary p/count threshold equivalence failed")
        if toys == TOYS:
            require(minimum_exceed == PRIMARY_MIN_EXCEED,
                    "production primary count threshold changed")
    return {
        "label": spec["label"], "x_mm": spec["x_mm"], "role": spec["role"],
        "window_npe_half_open": spec["window"],
        "observed_deviance": observed, "requested_toys": toys,
        "H0_state_reconstructed_deviance": reconstructed,
        "H0_state_reported_deviance": reported_state_deviance,
        "H0_state_reconstruction_tolerance": tolerance,
        "valid_toys": toys, "failed_toys": 0,
        "toy_deviance_ge_observed": exceed,
        "p_value_add_one": p_value,
        "raw_tail_fraction_clopper_pearson_exact_95": clopper_pearson(exceed, toys),
        "primary_gate_applies": is_primary,
        "primary_gate_pass": gate_pass,
        "maximum_scaled_kkt": max(maximum_kkt, float(convergence["maximum_scaled_kkt"])),
        "maximum_relative_deviance_change": max(
            maximum_relative, float(convergence["maximum_relative_deviance_change"])),
        "mc_response_diagnostic": status["mc_response_diagnostic"],
        "input_accounting": accounting,
        "artifacts": {
            "backend_status.json": sha256(status_path),
            "profiled_state.tsv": sha256(state_path),
            "toys.tsv": sha256(toys_path),
        },
    }


def run_with_replay(binary: Path, spec: dict[str, Any], directory: Path,
                    toys: int, jobs: int) -> tuple[dict[str, Any], list[str], list[str]]:
    main_dir = directory / "fit_and_toys"
    replay_dir = directory / "toy0_fresh_process_replay"
    command = run_backend(binary, spec, main_dir, toys, jobs)
    result = evaluate_backend(main_dir, spec, toys)
    replay_command = run_backend(binary, spec, replay_dir, 1, 1)
    replay_result = evaluate_backend(replay_dir, spec, 1)
    main_lines = (main_dir / "toys.tsv").read_text(encoding="utf-8").splitlines()
    replay_lines = (replay_dir / "toys.tsv").read_text(encoding="utf-8").splitlines()
    require(main_lines[:2] == replay_lines[:2], "toy0 fresh-process row replay mismatch")
    require((main_dir / "profiled_state.tsv").read_bytes() ==
            (replay_dir / "profiled_state.tsv").read_bytes(),
            "nominal profiled-state replay mismatch")
    result["toy0_fresh_process_replay"] = {
        "verified": True,
        "row_sha256": hashlib.sha256((main_lines[0] + "\n" + main_lines[1] + "\n").encode()).hexdigest(),
        "replay_artifacts": replay_result["artifacts"],
    }
    return result, command, replay_command


def create_preflight() -> int:
    require(not PREFLIGHT.exists(), f"preflight already exists: {PREFLIGHT}")
    require(not OUTPUT.exists(), f"production output already exists: {OUTPUT}")
    _, audit = validate_inputs()
    payload = {
        "schema_version": 1,
        "status": "green",
        "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "purpose": "freeze two-phase spatial validation before any new +/-20 cm Data physics branch is opened",
        "superseded_preflight": {
            "path": str(SUPERSEDED_PREFLIGHT),
            "sha256": EXPECTED_SUPERSEDED_PREFLIGHT_SHA256,
            "status": "never_used_for_production; superseded because it lacked a final preflight-self-rehash race gate",
        },
        "source_hashes": {str(path.resolve()): sha256(path) for path in source_paths()},
        "input_snapshot": audit["snapshot"],
        "global_seed_audit": {key: value for key, value in audit.items() if key != "snapshot"},
        "primary_execution_contract": {
            "phase_1_only": "x=+200 mm fixed-node GOF; result and hashes sealed before phase 2",
            "phase_2": ["x=-400 anchor", "x=0 anchor", "x=+400 anchor", "x=-200 lower-trust diagnostic"],
            "toys_per_position": TOYS,
            "tail": "D_toy >= D_observed",
            "p_value": "(k+1)/501",
            "pass": "p>=0.01, exactly equivalent to k>=5",
            "no_rescue_or_retune": True,
        },
        "nominal_calibration_lock": {
            "fit_result": {"path": str(CALIBRATION_FIT),
                           "sha256": EXPECTED_CALIBRATION_FIT_SHA256},
            "provenance": {"path": str(CALIBRATION_PROVENANCE),
                           "sha256": EXPECTED_CALIBRATION_PROVENANCE_SHA256},
            "transferred_fixed_values": {"R_eff": FIXED_R, "r_extra_a": FIXED_A},
        },
        "window_contract": {
            "fixed_half_open_windows": {label: spec["window"] for label, spec in POSITION_SPECS.items()},
            "p200_derivation": "continuous midpoint endpoint interpolation [63,104.5), then outward integer rounding [floor(low),ceil(high)) -> [63,105)",
            "m200": "fixed [53,88)",
            "window_scan_performed": False,
            "template_shape_interpolation_performed": False,
        },
        "historical_dry_manifest_evidence": {
            "sha256": HISTORICAL_DRY_MANIFEST_SHA256,
            "historical_live_path": str(NEW_MANIFEST),
            "immutable_snapshot_preserved": False,
            "caveat": "independently witnessed at dry/ROOT0; live path later mutated to the final manifest, so the dry bytes are not currently resolvable",
        },
        "output_absent": True,
        "new_data_physics_opened_by_preflight": False,
    }
    before = audit["snapshot"]
    PREFLIGHT.parent.mkdir(parents=True, exist_ok=True)
    write_json(PREFLIGHT, payload, exclusive=True)
    _, after_audit = validate_inputs()
    require(before == after_audit["snapshot"], "input/source race while creating preflight")
    require(not OUTPUT.exists(), "output appeared while creating preflight")
    print(f"Created preflight {PREFLIGHT}\nSHA256 {sha256(PREFLIGHT)}")
    return 0


def validate_preflight(expected_sha: str) -> tuple[dict[str, dict[str, Any]], dict[str, Any], dict[str, Any]]:
    require(PREFLIGHT.is_file() and sha256(PREFLIGHT) == expected_sha,
            "preflight path/SHA mismatch")
    preflight = load_json(PREFLIGHT)
    require(preflight.get("schema_version") == 1 and preflight.get("status") == "green",
            "preflight status mismatch")
    require(preflight.get("output_absent") is True and
            preflight.get("new_data_physics_opened_by_preflight") is False,
            "preflight blindness/output contract mismatch")
    specs, audit = validate_inputs()
    require(preflight.get("input_snapshot") == audit["snapshot"], "preflight input snapshot mismatch")
    require(preflight.get("source_hashes") ==
            {str(path.resolve()): sha256(path) for path in source_paths()},
            "preflight source snapshot mismatch")
    require(preflight.get("historical_dry_manifest_evidence", {}).get("sha256") ==
            HISTORICAL_DRY_MANIFEST_SHA256, "dry-history evidence mismatch")
    require(preflight.get("superseded_preflight", {}).get("sha256") ==
            EXPECTED_SUPERSEDED_PREFLIGHT_SHA256 and
            preflight.get("superseded_preflight", {}).get("status") ==
            "never_used_for_production; superseded because it lacked a final preflight-self-rehash race gate",
            "superseded-preflight provenance mismatch")
    return specs, audit, preflight


def make_spec(label: str, row: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": label, "role": row["role"], "x_mm": row["x_mm"],
        "window": row["window"], "seed": row["seed"], "data": row["data"],
        "mc": row["mc"], "expected_events": EVENTS,
    }


def run_production(preflight_sha: str) -> int:
    require(not OUTPUT.exists(), f"one-shot output already exists: {OUTPUT}")
    specs, initial_audit, preflight = validate_preflight(preflight_sha)
    OUTPUT.mkdir(parents=True, exist_ok=False)
    try:
        binary = OUTPUT / "analyze_cs137_spatial_validation"
        build = compile_cpp(ANALYZER, binary)
        source_hashes = {str(path.resolve()): sha256(path) for path in source_paths()}
        require(source_hashes == preflight["source_hashes"], "source changed during build")

        # Phase 1 is intentionally the first and only physics read before the
        # immutable primary decision/seal is written and re-read.
        primary_spec = make_spec("p200", specs["p200"])
        primary, primary_command, primary_replay_command = run_with_replay(
            binary, primary_spec, OUTPUT / "phase1_primary_p200", TOYS, ANALYSIS_JOBS)
        phase2_directories = [OUTPUT / f"phase2_{label}" for label in PHASE2]
        require(not any(path.exists() for path in phase2_directories),
                "phase-2 output appeared before primary sealing")
        primary_result_path = OUTPUT / "PRIMARY_P200_RESULT.json"
        write_json(primary_result_path, primary, exclusive=True)
        primary_seal_payload = {
            "schema_version": 1,
            "status": "sealed_before_phase2",
            "sealed_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "decision": primary["primary_gate_pass"],
            "p_value_add_one": primary["p_value_add_one"],
            "toy_deviance_ge_observed": primary["toy_deviance_ge_observed"],
            "sealed_files": {
                str(path.relative_to(OUTPUT)): sha256_any(path)
                for path in sorted((OUTPUT / "phase1_primary_p200").rglob("*"))
                if path.is_file()
            } | {primary_result_path.name: sha256(primary_result_path)},
            "no_phase2_physics_opened_before_this_seal": True,
            "phase2_output_directories_absent_at_seal": [str(path) for path in phase2_directories],
        }
        seal_path = OUTPUT / "PRIMARY_P200_SEAL.json"
        write_json(seal_path, primary_seal_payload, exclusive=True)
        seal_sha = sha256(seal_path)
        require(load_json(seal_path) == primary_seal_payload, "primary seal reread mismatch")
        verify_sealed_files(OUTPUT, primary_seal_payload)

        # Phase 2 cannot change or replace the already sealed primary decision.
        results = [primary]
        commands: dict[str, Any] = {
            "p200": {"main": primary_command, "replay": primary_replay_command}
        }
        for label in PHASE2:
            result, command, replay = run_with_replay(
                binary, make_spec(label, specs[label]), OUTPUT / f"phase2_{label}",
                TOYS, ANALYSIS_JOBS)
            results.append(result)
            commands[label] = {"main": command, "replay": replay}
        require(sha256(seal_path) == seal_sha and load_json(seal_path) == primary_seal_payload,
                "phase 2 changed sealed primary result")
        verify_sealed_files(OUTPUT, primary_seal_payload)
        require(sha256(PREFLIGHT) == preflight_sha,
                "preflight changed during phase 1/phase 2 execution")

        table_path = OUTPUT / "SPATIAL_GOF.tsv"
        fields = ["label", "x_mm", "role", "window_low", "window_high",
                  "observed_deviance", "k_ge_observed", "toys", "p_value_add_one",
                  "cp95_low", "cp95_high", "primary_gate_applies", "primary_gate_pass",
                  "max_scaled_kkt", "max_relative_deviance_change"]
        with table_path.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t")
            writer.writeheader()
            for row in results:
                writer.writerow({
                    "label": row["label"], "x_mm": row["x_mm"], "role": row["role"],
                    "window_low": row["window_npe_half_open"][0],
                    "window_high": row["window_npe_half_open"][1],
                    "observed_deviance": repr(row["observed_deviance"]),
                    "k_ge_observed": row["toy_deviance_ge_observed"],
                    "toys": row["valid_toys"], "p_value_add_one": repr(row["p_value_add_one"]),
                    "cp95_low": repr(row["raw_tail_fraction_clopper_pearson_exact_95"][0]),
                    "cp95_high": repr(row["raw_tail_fraction_clopper_pearson_exact_95"][1]),
                    "primary_gate_applies": int(row["primary_gate_applies"]),
                    "primary_gate_pass": "" if row["primary_gate_pass"] is None
                                         else int(row["primary_gate_pass"]),
                    "max_scaled_kkt": repr(row["maximum_scaled_kkt"]),
                    "max_relative_deviance_change": repr(row["maximum_relative_deviance_change"]),
                })

        summary = {
            "schema_version": 1,
            "status": "complete",
            "artifact_integrity_pass": True,
            "conditional_spatial_validation_pass": primary["primary_gate_pass"],
            "primary_p200_result_sealed_before_phase2": True,
            "primary_seal": {"path": str(seal_path), "sha256": seal_sha},
            "primary_gate": {
                "position_mm": 200,
                "tail": "D_toy >= D_observed",
                "toys": TOYS,
                "p_value_formula": "(k+1)/501",
                "pass_rule": "p>=0.01, exactly equivalent to k>=5",
                "result": primary,
            },
            "nongating_results": {row["label"]: row for row in results[1:]},
            "roles": {
                "+200_mm": "sole new-position one-shot validation; no retune/rescue",
                "-200_mm": "lower-trust diagnostic only; never selection/pooling/averaging",
                "-400_0_+400_mm": "existing calibration anchors; context only, not holdouts",
            },
            "model": {
                "conditional_fixed": {"gdls_attenuation_scale": 1.0,
                                      "R_eff": FIXED_R, "GM1": True,
                                      "r_extra_a": FIXED_A, "gain": FIXED_GAIN},
                "background_alpha_scale": ALPHA_SCALE,
                "profiled": ["local_source_exposure", "latent_integer_npe_lambda",
                              "raw_off_mean_per_integer_npe_bin"],
                "no_template_shape_interpolation": True,
                "no_R_or_a_refit": True,
                "zero_width_kernel_continuity_verified_in_every_backend_process": True,
                "nominal_calibration_lock": {
                    "fit_result_sha256": EXPECTED_CALIBRATION_FIT_SHA256,
                    "provenance_sha256": EXPECTED_CALIBRATION_PROVENANCE_SHA256,
                },
            },
            "windows": {
                "fixed_half_open": {label: spec["window"] for label, spec in POSITION_SPECS.items()},
                "p200_policy": "continuous midpoint endpoint interpolation [63,104.5), then outward integer rounding [floor(low),ceil(high)) -> [63,105)",
                "window_scan": False,
            },
            "interpretation": (
                "Conditional fixed-L1/R=.57/GM1 spatial template GOF only. It neither "
                "finalizes R nor measures/finalizes detector position or energy resolution."
            ),
            "no_posthoc_rescue_or_retune": True,
            "no_D_over_ndf_or_Wilks_p": True,
        }
        summary_path = OUTPUT / "SPATIAL_VALIDATION_SUMMARY.json"
        write_json(summary_path, summary, exclusive=True)
        report_path = OUTPUT / "SPATIAL_VALIDATION_REPORT.md"
        lines = [
            "# Cs-137 conditional spatial validation",
            "",
            f"Artifact integrity: **PASS**. Sole +200 mm model gate: "
            f"**{'PASS' if primary['primary_gate_pass'] else 'FAIL'}**.",
            "",
            "The +200 mm result was evaluated first and byte/hash sealed before any "
            "-200 mm physics branch was opened. No later diagnostic can change it.",
            "",
            "| x (mm) | role | D observed | k/500 | add-one p | CP95(raw tail) | gate |",
            "|---:|---|---:|---:|---:|---:|---|",
        ]
        for row in results:
            cp = row["raw_tail_fraction_clopper_pearson_exact_95"]
            gate = ("PASS" if row["primary_gate_pass"] else "FAIL") \
                if row["primary_gate_applies"] else "nongating"
            lines.append(
                f"| {row['x_mm']} | {row['role']} | {row['observed_deviance']:.9g} | "
                f"{row['toy_deviance_ge_observed']}/500 | {row['p_value_add_one']:.6g} | "
                f"[{cp[0]:.6g}, {cp[1]:.6g}] | {gate} |"
            )
        lines.extend([
            "", "All fits fix Lscale=1, R_eff=.57, GM1, a=0 and gain=1; only local "
            "exposure, latent MC expectations, and raw-off bin means are profiled.",
            "", "The -200 mm result is lower-trust diagnostic-only. The -400/0/+400 mm "
            "rows are existing calibration-anchor context. No D/ndf, Wilks p-value, "
            "template interpolation, R refit, or post-hoc rescue is used.",
        ])
        report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        _, final_audit = validate_inputs()
        require(sha256(PREFLIGHT) == preflight_sha,
                "preflight changed before final input/source race gate")
        require(final_audit["snapshot"] == initial_audit["snapshot"],
                "input/source/global-manifest race during production")
        require({str(path.resolve()): sha256(path) for path in source_paths()} == source_hashes,
                "source race during production")
        require(sha256(seal_path) == seal_sha, "primary seal changed before provenance")
        verify_sealed_files(OUTPUT, primary_seal_payload)
        require(sha256(PREFLIGHT) == preflight_sha,
                "preflight changed immediately before provenance")
        provenance = {
            "schema_version": 1,
            "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "preflight": {
                "path": str(PREFLIGHT),
                "sha256": preflight_sha,
                "verified_at_start": True,
                "verified_after_all_five_positions": True,
                "verified_before_final_input_race_gate": True,
                "verified_immediately_before_provenance": True,
            },
            "source_hashes": source_hashes,
            "build": build,
            "commands": commands,
            "input_snapshot": final_audit["snapshot"],
            "global_seed_audit": {key: value for key, value in final_audit.items()
                                  if key != "snapshot"},
            "historical_dry_manifest_caveat": preflight["historical_dry_manifest_evidence"],
            "execution_order": ["p200_evaluate", "p200_replay", "p200_seal",
                                "m400", "center", "p400", "m200"],
            "outputs": {
                path.name: sha256(path) for path in
                [primary_result_path, seal_path, table_path, summary_path, report_path]
            },
            "artifact_inventory_before_provenance": {
                str(path.relative_to(OUTPUT)): sha256_any(path)
                for path in sorted(OUTPUT.rglob("*"))
                if path.is_file() and path.name != "PROVENANCE.json"
            },
        }
        write_json(OUTPUT / "PROVENANCE.json", provenance, exclusive=True)
        print(f"Spatial artifact: {OUTPUT}")
        print(f"Primary +200: k={primary['toy_deviance_ge_observed']}/500, "
              f"p={primary['p_value_add_one']}, pass={primary['primary_gate_pass']}")
        return 0
    except Exception:
        # Deliberately preserve the one-shot directory and any primary seal.
        # A failure is an immutable diagnostic artifact, not permission to rerun.
        raise


def run_self_test() -> int:
    require(abs(clopper_pearson(0, 2)[1] - 0.841886116991581) < 2e-12,
            "Clopper-Pearson known-value test failed")
    require((4 + 1) / 501 < PRIMARY_MIN_P and (5 + 1) / 501 >= PRIMARY_MIN_P,
            "primary count threshold regression failed")
    with tempfile.TemporaryDirectory(prefix="spatial_validation_selftest.") as raw:
        root = Path(raw)
        generator = root / "make_synthetic"
        binary = root / "analyze"
        compile_cpp(SYNTHETIC, generator)
        compile_cpp(ANALYZER, binary)
        inputs = root / "inputs"
        subprocess.run([str(generator), str(inputs)], check=True)
        synthetic_positions = {
            "p200": (200, [63.0, 105.0], "primary_new_position_validation", 101),
            "m400": (-400, [71.0, 118.0], "existing_calibration_anchor_context_only", 102),
            "center": (0, [35.0, 58.0], "existing_calibration_anchor_context_only", 103),
            "p400": (400, [91.0, 151.0], "existing_calibration_anchor_context_only", 104),
            "m200": (-200, [53.0, 88.0], "lower_trust_diagnostic_only", 105),
        }
        directory = root / "one_shot"
        directory.mkdir()
        sealed = False
        for index, label in enumerate(PHASE1 + PHASE2):
            if index > 0:
                require(sealed, "phase 2 began before synthetic primary seal")
            x_mm, window, role, seed = synthetic_positions[label]
            spec = {"label": label, "x_mm": x_mm, "window": window, "role": role,
                    "seed": seed, "data": inputs / f"{label}_data.root",
                    "mc": inputs / f"{label}_mc.root", "expected_events": 5000}
            result, _, _ = run_with_replay(binary, spec, directory / label, 20, 4)
            require(result["valid_toys"] == 20 and result["failed_toys"] == 0,
                    "synthetic toy completion failed")
            if label == "p200":
                seal = directory / "PRIMARY_SEAL.json"
                seal_payload = {
                    "result_sha256": hashlib.sha256(
                        json.dumps(result, sort_keys=True).encode()).hexdigest(),
                    "sealed_files": {
                        str(path.relative_to(directory)): sha256_any(path)
                        for path in sorted((directory / "p200").rglob("*"))
                        if path.is_file()
                    },
                }
                write_json(seal, seal_payload, exclusive=True)
                sealed_hash = sha256(seal)
                verify_sealed_files(directory, seal_payload)
                sealed = True
        require(sha256(directory / "PRIMARY_SEAL.json") == sealed_hash,
                "synthetic phase 2 changed primary seal")
        verify_sealed_files(directory, seal_payload)
        # A phase-1 artifact mutation must fail even when the seal JSON is intact.
        phase1_toys = directory / "p200/fit_and_toys/toys.tsv"
        phase1_original = phase1_toys.read_bytes()
        phase1_toys.write_bytes(phase1_original + b"#corruption\n")
        phase1_negative_failed = False
        try:
            verify_sealed_files(directory, seal_payload)
        except ContractError:
            phase1_negative_failed = True
        require(phase1_negative_failed,
                "sealed phase-1 file corruption negative did not fail")
        phase1_toys.write_bytes(phase1_original)
        verify_sealed_files(directory, seal_payload)
        # Exact parser negative: duplicated/missing toy ID must fail.
        toy_path = directory / "m200/fit_and_toys/toys.tsv"
        original = toy_path.read_text(encoding="utf-8")
        lines = original.splitlines()
        toy_path.write_text("\n".join([lines[0], lines[1], *lines[1:-1]]) + "\n",
                            encoding="utf-8")
        negative_failed = False
        spec = {"label": "m200", "x_mm": -200, "window": [53.0, 88.0],
                "role": "lower_trust_diagnostic_only", "seed": 105,
                "data": inputs / "m200_data.root", "mc": inputs / "m200_mc.root",
                "expected_events": 5000}
        try:
            evaluate_backend(directory / "m200/fit_and_toys", spec, 20)
        except ContractError:
            negative_failed = True
        require(negative_failed, "duplicate toy-ID negative regression did not fail")
        toy_path.write_text(original, encoding="utf-8")
        # Every deterministic seed is recomputed, not merely replayed for toy 0.
        rows = original.splitlines()
        fields = rows[2].split("\t")
        fields[1] = str(int(fields[1]) ^ 1)
        toy_path.write_text("\n".join([rows[0], rows[1], "\t".join(fields), *rows[3:]]) + "\n",
                            encoding="utf-8")
        seed_negative_failed = False
        try:
            evaluate_backend(directory / "m200/fit_and_toys", spec, 20)
        except ContractError:
            seed_negative_failed = True
        require(seed_negative_failed, "per-toy seed negative regression did not fail")
        toy_path.write_text(original, encoding="utf-8")
        # The Python gate must sum MC/off/on Poisson terms, not trust the copied D.
        state_path = directory / "m200/fit_and_toys/profiled_state.tsv"
        state_original = state_path.read_text(encoding="utf-8")
        state_lines = state_original.splitlines()
        for line_index, line in enumerate(state_lines):
            fields = line.split("\t")
            if fields[0] == "on_mean":
                fields[3] = repr(float(fields[3]) + 10.0)
                state_lines[line_index] = "\t".join(fields)
                break
        state_path.write_text("\n".join(state_lines) + "\n", encoding="utf-8")
        deviance_negative_failed = False
        try:
            evaluate_backend(directory / "m200/fit_and_toys", spec, 20)
        except ContractError:
            deviance_negative_failed = True
        require(deviance_negative_failed,
                "independent H0-deviance reconstruction negative did not fail")
        state_path.write_text(state_original, encoding="utf-8")
        # No-overwrite is a hard backend contract.
        completed = subprocess.run(backend_command(
            binary, spec, directory / "m200/fit_and_toys", 1, 1),
            text=True, capture_output=True, check=False)
        require(completed.returncode != 0, "backend no-overwrite negative failed")
    print("Spatial validation self-test PASS")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("self-test")
    sub.add_parser("preflight")
    run = sub.add_parser("run")
    run.add_argument("--preflight-sha256", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.command == "self-test":
            return run_self_test()
        if args.command == "preflight":
            return create_preflight()
        if args.command == "run":
            require(len(args.preflight_sha256) == 64 and
                    all(ch in "0123456789abcdef" for ch in args.preflight_sha256),
                    "invalid --preflight-sha256")
            return run_production(args.preflight_sha256)
        raise ContractError("unknown command")
    except (ContractError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
