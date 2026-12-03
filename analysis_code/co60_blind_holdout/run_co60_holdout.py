#!/usr/bin/env python3
"""Validate, compile, and run one frozen center Co-60 holdout."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SOURCE = HERE / "fit_co60_holdout.cpp"
DEFAULT_DATA = REPO / "data/final_module/optical_gel"
WINDOWS = {
    "primary": (65.0, 150.0),
    "low": (60.0, 145.0),
    "high": (70.0, 155.0),
    "broad": (45.0, 170.0),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run the center Co-60 blind holdout with Cs-derived R_eff/a and g=1 frozen"
        )
    )
    parser.add_argument("--mc-root", required=True, type=Path)
    parser.add_argument("--R-eff", required=True, type=float, dest="r_eff")
    parser.add_argument("--a-extra", required=True, type=float)
    parser.add_argument(
        "--expected-gdls-attenuation-scale",
        required=True,
        type=float,
        help=(
            "multiplicative scale of the complete spectral GdLS absorption-length "
            "curve that the transferred Cs optical point requires"
        ),
    )
    parser.add_argument(
        "--expected-pmt0-efficiency-corr", required=True, type=float
    )
    parser.add_argument(
        "--expected-pmt1-efficiency-corr", required=True, type=float
    )
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA / "Co60_1hr_prod.root")
    parser.add_argument(
        "--background", type=Path, default=DEFAULT_DATA / "background_1hr_prod.root"
    )
    parser.add_argument("--window-preset", choices=tuple(WINDOWS), default="primary")
    parser.add_argument("--fit-low", type=float)
    parser.add_argument("--fit-high", type=float)
    parser.add_argument("--npe-per-charge", type=float, default=0.003047797883)
    parser.add_argument("--bin-width", type=float, default=1.0)
    parser.add_argument("--xmax", type=float, default=300.0)
    parser.add_argument("--background-alpha-scale", type=float, default=1.0)
    parser.add_argument("--bootstrap-replicates", type=int, default=0)
    parser.add_argument("--bootstrap-seed", type=int, default=2026082101)
    parser.add_argument("--gof-toys", type=int, default=0)
    parser.add_argument("--gof-seed", type=int, default=2026082102)
    parser.add_argument("--minimum-mc-events", type=int, default=300_000)
    parser.add_argument(
        "--cs-reference-manifest",
        type=Path,
        help=(
            "final center-Cs node manifest; defaults to Cs137.manifest.json beside Co60.root"
        ),
    )
    parser.add_argument(
        "--allow-unvalidated-mc",
        action="store_true",
        help="development/synthetic use only; skip RAT validation/manifest checks",
    )
    return parser.parse_args()


def checked_file(path: Path) -> Path:
    result = path.expanduser().resolve()
    if not result.is_file() or result.stat().st_size == 0:
        raise FileNotFoundError(f"missing or empty file: {result}")
    return result


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> object:
    return json.loads(checked_file(path).read_text(encoding="utf-8"))


def write_json(path: Path, payload: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def resolve_recorded_path(path: str, relative_to: Path) -> Path:
    recorded = Path(path)
    candidates = [recorded]
    if not recorded.is_absolute():
        candidates.extend((REPO / recorded, relative_to / recorded))
    for candidate in candidates:
        resolved = candidate.expanduser().resolve()
        if resolved.is_file():
            return resolved
    raise FileNotFoundError(f"cannot resolve recorded path: {path}")


def require_number(mapping: dict[str, object], key: str, source: Path) -> float:
    value = mapping.get(key)
    if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"missing/non-finite {key} in {source}")
    return float(value)


def manifest_worker_seeds(
    manifest: dict[str, object], source: Path
) -> set[int]:
    workers = manifest.get("workers")
    if not isinstance(workers, list) or not workers:
        raise ValueError(f"worker records missing: {source}")
    seeds = [row.get("seed") for row in workers if isinstance(row, dict)]
    if (
        len(seeds) != len(workers)
        or not all(isinstance(value, int) for value in seeds)
        or len(set(seeds)) != len(seeds)
    ):
        raise ValueError(f"worker seeds missing or non-unique: {source}")
    return set(seeds)


def parameters_from_manifest(
    manifest: dict[str, object], manifest_path: Path
) -> tuple[Path, dict[str, object]]:
    declared = manifest.get("inputs", {}).get("declared")
    if not isinstance(declared, list):
        raise ValueError(f"declared inputs missing: {manifest_path}")
    parameter_records = [
        row for row in declared
        if isinstance(row, dict) and str(row.get("path", "")).endswith("parameters.json")
    ]
    if len(parameter_records) != 1:
        raise ValueError(f"expected exactly one parameters.json input: {manifest_path}")
    parameter_path = resolve_recorded_path(
        str(parameter_records[0]["path"]), manifest_path.parent
    )
    if parameter_records[0].get("sha256") != sha256(parameter_path):
        raise ValueError(f"parameters hash mismatch: {parameter_path}")
    payload = load_json(parameter_path)
    if not isinstance(payload, dict) or not isinstance(payload.get("parameters"), dict):
        raise ValueError(f"malformed parameters file: {parameter_path}")
    return parameter_path, payload["parameters"]


def ratdb_asset_hashes(manifest: dict[str, object], source: Path) -> dict[str, str]:
    declared = manifest.get("inputs", {}).get("declared")
    if not isinstance(declared, list):
        raise ValueError(f"declared inputs missing: {source}")
    assets: dict[str, str] = {}
    for row in declared:
        if not isinstance(row, dict):
            continue
        path = str(row.get("path", ""))
        digest = row.get("sha256")
        if not path.endswith(".ratdb"):
            continue
        if not isinstance(digest, str):
            raise ValueError(f"RATDB hash missing for {path} in {source}")
        # Generated full-record GdLS overrides live below point-specific design
        # directories. Their role and bytes, not those directory names, define
        # whether independently generated Cs and Co nodes use identical optics.
        if path.endswith("GdLS_RENE_override.ratdb"):
            key = "generated_full_record/GdLS_RENE_override.ratdb"
        else:
            key = path[path.find("simulation/"):] if "simulation/" in path else path
        if key in assets and assets[key] != digest:
            raise ValueError(f"conflicting RATDB hashes for role {key} in {source}")
        assets[key] = digest
    if not assets:
        raise ValueError(f"no RATDB assets declared in {source}")
    return assets


def validate_cs_reference(
    path: Path, co_manifest: dict[str, object], co_parameters: dict[str, object]
) -> dict[str, object]:
    manifest_path = checked_file(path)
    manifest = load_json(manifest_path)
    if not isinstance(manifest, dict):
        raise ValueError(f"malformed Cs reference manifest: {manifest_path}")
    if manifest.get("validation", {}).get("ok") is not True:
        raise ValueError(f"Cs reference has failed embedded validation: {manifest_path}")
    user_macro = manifest.get("inputs", {}).get("user_macro", {}).get("path")
    if not isinstance(user_macro, str) or not user_macro.endswith("Cs137.mac"):
        raise ValueError(f"reference is not a Cs137 macro run: {manifest_path}")
    parameter_path, parameters = parameters_from_manifest(manifest, manifest_path)
    if parameters != co_parameters:
        raise ValueError(
            f"Co parameters differ from final center-Cs reference: {parameter_path}"
        )
    co_ratdb = ratdb_asset_hashes(co_manifest, Path("Co60.manifest.json"))
    cs_ratdb = ratdb_asset_hashes(manifest, manifest_path)
    if co_ratdb != cs_ratdb:
        raise ValueError("Co and final center-Cs RATDB asset hashes differ")
    co_patch = co_manifest.get("inputs", {}).get("compatibility_patch", {}).get("sha256")
    cs_patch = manifest.get("inputs", {}).get("compatibility_patch", {}).get("sha256")
    if not isinstance(co_patch, str) or not isinstance(cs_patch, str) or co_patch != cs_patch:
        raise ValueError("Co and final center-Cs RAT compatibility patch hashes differ")
    co_lock = co_manifest.get("software", {}).get("install_lock")
    cs_lock = manifest.get("software", {}).get("install_lock")
    if not isinstance(co_lock, dict) or not co_lock or co_lock != cs_lock:
        raise ValueError("Co and final center-Cs software install locks differ")
    output_record = manifest.get("assets", {}).get("output", {})
    output_path_text = output_record.get("path")
    if not isinstance(output_path_text, str):
        raise ValueError(f"Cs reference output record missing: {manifest_path}")
    output_path = resolve_recorded_path(output_path_text, manifest_path.parent)
    if output_record.get("sha256") != sha256(output_path):
        raise ValueError(f"Cs reference ROOT hash mismatch: {manifest_path}")
    co_seeds = manifest_worker_seeds(co_manifest, Path("Co60.manifest.json"))
    cs_seeds = manifest_worker_seeds(manifest, manifest_path)
    overlap = sorted(co_seeds & cs_seeds)
    if overlap:
        raise ValueError(
            "Co and center-Cs MC worker seeds overlap: "
            + ", ".join(str(value) for value in overlap[:8])
        )
    return {
        "manifest_path": str(manifest_path),
        "manifest_sha256": sha256(manifest_path),
        "root_path": str(output_path),
        "root_sha256": sha256(output_path),
        "parameters_path": str(parameter_path),
        "ratdb_asset_hashes": cs_ratdb,
        "worker_seed_count": len(cs_seeds),
        "worker_seed_min_max": [min(cs_seeds), max(cs_seeds)],
        "worker_seeds_disjoint_from_co": True,
    }


def validate_mc(
    mc_root: Path,
    expected_r: float,
    expected_attenuation_scale: float,
    expected_pmt0_efficiency_corr: float,
    expected_pmt1_efficiency_corr: float,
    minimum_events: int,
    cs_reference_manifest: Path | None = None,
) -> dict[str, object]:
    validation_path = checked_file(mc_root.with_name("Co60.validation.json"))
    manifest_path = checked_file(mc_root.with_name("Co60.manifest.json"))
    validation = load_json(validation_path)
    manifest = load_json(manifest_path)
    if not isinstance(validation, dict) or validation.get("ok") is not True:
        raise ValueError(f"Co validation failed: {validation_path}")
    if not isinstance(manifest, dict):
        raise ValueError(f"malformed Co manifest: {manifest_path}")

    entries = validation.get("output_entries")
    if not isinstance(entries, int) or entries < minimum_events:
        raise ValueError(
            f"Co MC has {entries!r} entries; at least {minimum_events} are required"
        )
    for field in ("processed_ds_events", "expected_ds_events"):
        if validation.get(field) != entries:
            raise ValueError(f"{field} != output_entries in {validation_path}")
    if manifest.get("validation", {}).get("ok") is not True:
        raise ValueError(f"manifest embeds failed validation: {manifest_path}")
    request = manifest.get("request", {})
    if request.get("events") != entries:
        raise ValueError(f"manifest request events mismatch: {manifest_path}")
    user_macro = manifest.get("inputs", {}).get("user_macro", {}).get("path")
    if not isinstance(user_macro, str) or not user_macro.endswith("Co60.mac"):
        raise ValueError(f"manifest is not a Co60 macro run: {manifest_path}")

    root_hash = sha256(mc_root)
    recorded_hash = manifest.get("assets", {}).get("output", {}).get("sha256")
    if recorded_hash != root_hash:
        raise ValueError(f"manifest ROOT hash mismatch: {manifest_path}")

    workers = manifest.get("workers")
    if not isinstance(workers, list) or not workers:
        raise ValueError(f"worker records missing: {manifest_path}")
    worker_events = [row.get("events") for row in workers if isinstance(row, dict)]
    worker_seeds = [row.get("seed") for row in workers if isinstance(row, dict)]
    if (
        len(worker_events) != len(workers)
        or not all(isinstance(value, int) for value in worker_events)
        or sum(worker_events) != entries
    ):
        raise ValueError(f"worker event sum mismatch: {manifest_path}")
    if (
        len(worker_seeds) != len(workers)
        or not all(isinstance(value, int) for value in worker_seeds)
        or len(set(worker_seeds)) != len(worker_seeds)
    ):
        raise ValueError(f"worker seeds missing or non-unique: {manifest_path}")
    if request.get("jobs_used") != len(workers):
        raise ValueError(f"manifest jobs_used != worker count: {manifest_path}")
    # Keep the validated concrete list for provenance; the reference validator
    # independently enforces Co/Cs seed disjointness.
    manifest_worker_seeds(manifest, manifest_path)

    parameter_path, parameters = parameters_from_manifest(manifest, manifest_path)
    wet = require_number(parameters, "ptfe_wet_flat_reflectivity", parameter_path)
    dry = require_number(parameters, "ptfe_dry_flat_reflectivity", parameter_path)
    source_x = require_number(parameters, "source_x_mm", parameter_path)
    attenuation = require_number(parameters, "gdls_attenuation_scale", parameter_path)
    pmt0 = require_number(parameters, "pmt0_efficiency_corr", parameter_path)
    pmt1 = require_number(parameters, "pmt1_efficiency_corr", parameter_path)
    if abs(wet - dry) > 1e-12 or abs(wet - expected_r) > 5e-7:
        raise ValueError(
            f"Co node R mismatch: wet={wet}, dry={dry}, requested={expected_r}"
        )
    if abs(source_x) > 1e-12:
        raise ValueError(f"Co holdout requires center source_x_mm=0, got {source_x}")
    if attenuation != expected_attenuation_scale:
        raise ValueError(
            "Co node attenuation mismatch: "
            f"got {attenuation}, expected {expected_attenuation_scale}"
        )
    if (
        pmt0 != expected_pmt0_efficiency_corr
        or pmt1 != expected_pmt1_efficiency_corr
    ):
        raise ValueError(
            "Co node PMT correction mismatch: "
            f"got ({pmt0}, {pmt1}), expected "
            f"({expected_pmt0_efficiency_corr}, {expected_pmt1_efficiency_corr})"
        )
    fixed_numeric = {
        "light_yield_ph_per_mev": 8000.0,
        "pmt_pde_scale": 1.0,
        "ptfe_wet_coverage": 1.0,
        "ptfe_dry_coverage": 1.0,
        "ptfe_wet_scale": 1.0,
        "ptfe_dry_scale": 1.0,
    }
    for key, expected in fixed_numeric.items():
        actual = require_number(parameters, key, parameter_path)
        if abs(actual - expected) > 1e-12:
            raise ValueError(f"Co node requires {key}={expected}, got {actual}")
    for key in ("gdls_abs_length_mm", "rtv_abs_length_mm"):
        if parameters.get(key) is not None:
            raise ValueError(f"Co node requires {key}=null, got {parameters.get(key)!r}")
    if parameters.get("gdls_force_full_record_override") is not False:
        raise ValueError("Co node requires gdls_force_full_record_override=false")
    ratdb_roles = ratdb_asset_hashes(manifest, manifest_path)
    if expected_attenuation_scale != 1.0 and (
        "generated_full_record/GdLS_RENE_override.ratdb" not in ratdb_roles
    ):
        raise ValueError(
            "non-unit GdLS attenuation requires a declared complete GdLS_RENE override"
        )

    reference_path = cs_reference_manifest
    if reference_path is None:
        reference_path = mc_root.with_name("Cs137.manifest.json")
    cs_reference = validate_cs_reference(reference_path, manifest, parameters)

    return {
        "validation_path": str(validation_path),
        "validation_sha256": sha256(validation_path),
        "manifest_path": str(manifest_path),
        "manifest_sha256": sha256(manifest_path),
        "parameters_path": str(parameter_path),
        "parameters_sha256": sha256(parameter_path),
        "root_sha256": root_hash,
        "entries": entries,
        "worker_count": len(workers),
        "worker_seed_min_max": [min(worker_seeds), max(worker_seeds)],
        "parameters": parameters,
        "expected_optical_point": {
            "R_eff_flat_wet_dry": expected_r,
            "gdls_attenuation_scale": expected_attenuation_scale,
            "pmt_efficiency_corr_id0_id1": [
                expected_pmt0_efficiency_corr,
                expected_pmt1_efficiency_corr,
            ],
            "pmt_efficiency_corr_geometric_mean": math.sqrt(
                expected_pmt0_efficiency_corr
                * expected_pmt1_efficiency_corr
            ),
            "gdls_force_full_record_override": False,
            "full_record_override_required": expected_attenuation_scale != 1.0,
        },
        "final_center_cs_reference": cs_reference,
    }


def compile_fitter(binary: Path) -> dict[str, object]:
    compiler = shutil.which(os.environ.get("CXX", "g++"))
    root_config = shutil.which("root-config")
    if not compiler or not root_config:
        raise RuntimeError("g++/root-config missing; source simulation/env.sh first")
    cflags = subprocess.check_output([root_config, "--cflags"], text=True).split()
    libs = subprocess.check_output([root_config, "--libs"], text=True).split()
    binary.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=f".{binary.name}.build.", dir=binary.parent
    ) as build_directory:
        candidate = Path(build_directory) / binary.name
        command = [
            compiler, "-std=c++17", "-O2", "-Wall", "-Wextra", "-pedantic",
            *cflags, str(SOURCE), "-o", str(candidate), *libs,
        ]
        subprocess.run(command, check=True)
        os.replace(candidate, binary)

    return {
        "command": command,
        "published_binary": str(binary),
        "published_binary_sha256": sha256(binary),
        "compiler": subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
        "root_version": subprocess.check_output([root_config, "--version"], text=True).strip(),
    }


def main() -> int:
    args = parse_args()
    if not 0.0 <= args.r_eff <= 1.0 or not 0.0 <= args.a_extra <= 3.0:
        raise ValueError("R_eff must be in [0,1] and a_extra in [0,3]")
    if not math.isfinite(args.background_alpha_scale) or args.background_alpha_scale <= 0:
        raise ValueError("background alpha scale must be positive and finite")
    expected_optical_values = (
        args.expected_gdls_attenuation_scale,
        args.expected_pmt0_efficiency_corr,
        args.expected_pmt1_efficiency_corr,
    )
    if any(not math.isfinite(value) or value <= 0.0 for value in expected_optical_values):
        raise ValueError("expected attenuation scale and PMT corrections must be positive")
    expected_pmt_geometric_mean = math.sqrt(
        args.expected_pmt0_efficiency_corr * args.expected_pmt1_efficiency_corr
    )
    if expected_pmt_geometric_mean != 1.0:
        raise ValueError(
            "blind holdout requires the GM-normalized relative-only PMT convention"
        )
    if args.bootstrap_replicates < 0 or args.gof_toys < 0 or args.minimum_mc_events < 1:
        raise ValueError("bootstrap/minimum event counts must be non-negative/positive")
    if (args.fit_low is None) != (args.fit_high is None):
        raise ValueError("--fit-low and --fit-high must be supplied together")
    fit_low, fit_high = WINDOWS[args.window_preset]
    if args.fit_low is not None:
        fit_low, fit_high = args.fit_low, args.fit_high

    inputs = {
        "data": checked_file(args.data),
        "background": checked_file(args.background),
        "mc": checked_file(args.mc_root),
    }
    output = args.output_dir.expanduser().resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(
            f"refusing non-empty holdout output directory (prevents stale/mixed results): {output}"
        )
    output.mkdir(parents=True, exist_ok=True)

    if args.allow_unvalidated_mc:
        mc_validation: dict[str, object] = {
            "status": "BYPASSED_FOR_DEVELOPMENT",
            "root_sha256": sha256(inputs["mc"]),
        }
    else:
        mc_validation = validate_mc(
            inputs["mc"],
            args.r_eff,
            args.expected_gdls_attenuation_scale,
            args.expected_pmt0_efficiency_corr,
            args.expected_pmt1_efficiency_corr,
            args.minimum_mc_events,
            args.cs_reference_manifest,
        )

    source_hash = sha256(checked_file(SOURCE))
    binary = Path(tempfile.gettempdir()) / f"md_co60_holdout_{source_hash[:16]}"
    build = compile_fitter(binary)
    command = [
        str(binary),
        "--data", str(inputs["data"]),
        "--background", str(inputs["background"]),
        "--mc", str(inputs["mc"]),
        "--output", str(output),
        "--R-eff", str(args.r_eff),
        "--a-extra", str(args.a_extra),
        "--fit-low", str(fit_low),
        "--fit-high", str(fit_high),
        "--npe-per-charge", str(args.npe_per_charge),
        "--bin-width", str(args.bin_width),
        "--xmax", str(args.xmax),
        "--background-alpha-scale", str(args.background_alpha_scale),
        "--bootstrap-replicates", str(args.bootstrap_replicates),
        "--bootstrap-seed", str(args.bootstrap_seed),
        "--gof-toys", str(args.gof_toys),
        "--gof-seed", str(args.gof_seed),
    ]
    subprocess.run(command, check=True)

    holdout_result_path = checked_file(output / "holdout_result.json")
    holdout_result = load_json(holdout_result_path)
    if not isinstance(holdout_result, dict):
        raise ValueError(f"malformed fitter output: {holdout_result_path}")
    generated_pair = holdout_result.get("inputs", {}).get("mc_generated_nonzero")
    generated = generated_pair[0] if isinstance(generated_pair, list) and generated_pair else None
    if not args.allow_unvalidated_mc and generated != mc_validation["entries"]:
        raise ValueError(
            f"C++-read ROOT entries ({generated}) disagree with validation "
            f"({mc_validation['entries']})"
        )

    provenance = {
        "schema_version": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "blind_contract": {
            "R_eff_fixed": args.r_eff,
            "a_extra_fixed": args.a_extra,
            "gain_fixed": 1.0,
            "window_preset": args.window_preset,
            "fit_window_npe": [fit_low, fit_high],
            "only_profiled_source_parameter": "normalization",
            "diagnostic_gain_never_applied": True,
            "bootstrap_replicates": args.bootstrap_replicates,
            "parametric_gof_toys": args.gof_toys,
            "background_alpha_scale": args.background_alpha_scale,
            "gdls_attenuation_scale_fixed": args.expected_gdls_attenuation_scale,
            "gdls_attenuation_definition": (
                "multiplicative scale applied to the complete spectral "
                "OPTICS[GdLS_RENE].ABSLENGTH curve"
            ),
            "gdls_force_full_record_override_expected": False,
            "pmt_efficiency_corr_id0_id1_fixed": [
                args.expected_pmt0_efficiency_corr,
                args.expected_pmt1_efficiency_corr,
            ],
            "pmt_efficiency_corr_geometric_mean": expected_pmt_geometric_mean,
            "pmt_efficiency_corr_convention": (
                "relative-only factors normalized to geometric mean one"
            ),
        },
        "inputs": {
            name: {"path": str(path), "sha256": sha256(path)}
            for name, path in inputs.items()
        },
        "mc_validation": mc_validation,
        "software": {
            "source": str(SOURCE),
            "source_sha256": source_hash,
            "wrapper": str(Path(__file__).resolve()),
            "wrapper_sha256": sha256(Path(__file__).resolve()),
            "build": build,
            "command": command,
        },
        "outputs": {
            path.name: {"sha256": sha256(path), "bytes": path.stat().st_size}
            for path in sorted(output.iterdir())
            if path.is_file()
        },
    }
    write_json(output / "PROVENANCE.json", provenance)
    print(f"Wrote frozen Co-60 holdout to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
