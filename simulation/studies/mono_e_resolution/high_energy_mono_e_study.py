#!/usr/bin/env python3
"""Hash-locked, center-only high-energy mono-electron MC production.

This schema-v4 study is deliberately separate from ``mono_e_study.py``.  The
schema-v3 Cs-edge designs are frozen and must remain byte-identical.  This
driver reuses their audited exact-2-L geometry and optical initializer helpers,
but owns a distinct 12-point design and two explicitly approved production
seed/output contracts.

No command runs RAT unless the explicit ``run`` subcommand is used without
``--dry-run``.  Physics analysis is intentionally out of scope here: its
standalone sources and one-time zero-ROOT preflight must be frozen before the
first production invocation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[2]
SIMULATION_DIR = PROJECT_ROOT / "simulation"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from simulation.studies.data_mc_optical_scan import optical_scan as optics  # noqa: E402
from simulation.studies.mono_e_resolution import mono_e_study as mono  # noqa: E402


SCHEMA_VERSION = 4
STUDY = "fixed_center_high_energy_mono_e_resolution"
ENERGIES_KEV = (
    950.0,
    1000.0,
    1050.0,
    1900.0,
    2000.0,
    2100.0,
    3800.0,
    4000.0,
    4200.0,
    7600.0,
    8000.0,
    8400.0,
)
NOMINAL_ENERGIES_MEV = (1.0, 2.0, 4.0, 8.0)
BRACKET_FACTORS = (0.95, 1.0, 1.05)
POSITION_MM = (0.0, 0.0, mono.VERTEX_GLOBAL_Z_MM)
R_EFF = 0.56
GDLS_ATTENUATION_SCALE = 2.0
GDLS_FORCE_FULL_RECORD_OVERRIDE = False
EVENTS_PER_POINT = 20_000
JOBS_PER_POINT = 24
POINT_SEED_SPACING = 100_000
APPROVED_RUNS = {
    1_308_240_001: PROJECT_ROOT
    / "results/simulation/mono_e_resolution/20260824_conditional_l2_r056_gm1_high_energy_center_20000evt_seed1",
    1_508_240_001: PROJECT_ROOT
    / "results/simulation/mono_e_resolution/20260824_conditional_l2_r056_gm1_high_energy_center_20000evt_seed2",
}
FINAL_DESIGN_DIR = (
    PROJECT_ROOT
    / "simulation/studies/mono_e_resolution/generated/conditional_l2_r056_gm1_high_energy_center_schema4_v2"
)
PREFLIGHT_PATH = FINAL_DESIGN_DIR / "HIGH_ENERGY_CENTER_RESOLUTION_PREFLIGHT.json"
PREFLIGHT_STUDY = "conditional_high_energy_center_resolution_preflight"
DRY_SNAPSHOT_PATHS = {
    1_308_240_001: FINAL_DESIGN_DIR / "dry_manifests/seed1_run_manifest.json",
    1_508_240_001: FINAL_DESIGN_DIR / "dry_manifests/seed2_run_manifest.json",
}
ANALYSIS_SOURCE_PATHS = {
    "simulation_driver": Path(__file__).resolve(),
    "analysis_backend": SCRIPT_DIR / "analyze_high_energy_center_resolution.cpp",
    "analysis_wrapper": SCRIPT_DIR / "run_high_energy_center_resolution.py",
    "plotter": SCRIPT_DIR / "plot_high_energy_center_resolution.cpp",
    "frozen_base_analyzer": SCRIPT_DIR / "analyze_mono_e_response.cpp",
}
EXPECTED_ANALYSIS_SOURCE_SHA256 = {
    "analysis_backend": "95b27d698f170ec28dca56aa7216c8f464e6ca0615e186b6d0035dc91f6f0f9d",
    "analysis_wrapper": "95ec4cf4190d08f956351e4aae16c3b2098398deca9da2c2d2a7d0492f3d5097",
    "plotter": "d8607d1a6568bc92ee327193268997b2921f681b0f20ce46985f94d2a00723d9",
    "frozen_base_analyzer": "4574df41a85b4114ccc67fc69a4b4c3fb49a75beafc124c5bf3f8a372f342474",
}
RAW_A_PATH = (
    PROJECT_ROOT
    / "results/data_mc/template_fit/20260820_cs137_l2_pooled200k_common_w0_alpha0988_fixed_r056_bootstrap500_b26/bootstrap_r_extra_fixed_R_eff.txt"
)
RAW_A_SHA256 = "aaee5cd1d04b4420873906c623fbf84c7c0b25ecb1fb7adac55df6a9acac8a57"
DIAGNOSTIC_477_PATH = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/20260820_conditional_l2_r056_gm1_exactcs_truth_contained_abs1kev_energy/CONTAINED_ENERGY_RESOLUTION_SUMMARY.json"
)
DIAGNOSTIC_477_SHA256 = (
    "44ef11a7bc389983681564f0cadec7e301a135319508f03fb2a6faf24b6e5199"
)
ANALYSIS_OUTPUT_DIR = (
    PROJECT_ROOT
    / "results/simulation/mono_e_resolution/20260824_conditional_l2_r056_gm1_high_energy_center_resolution_v1"
)
STATISTICAL_CONTRACT_SHA256 = (
    "b5e5c17eb4db68b87bbdc601678e742f570ad34572c715591beb1662f4e750c3"
)


class StudyError(RuntimeError):
    """Invalid design, run contract, or production provenance."""


def sha256(path: Path) -> str:
    return mono.sha256(path)


def write_json(path: Path, payload: Any) -> None:
    mono.write_json(path, payload)


def write_text(path: Path, payload: str) -> None:
    mono.write_text(path, payload)


def load_json(path: Path) -> Any:
    try:
        return mono.load_json(path)
    except mono.StudyError as error:
        raise StudyError(str(error)) from error


def is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def raw_a_count(path: Path) -> int:
    count = 0
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        token = raw.split("#", 1)[0].strip()
        if not token:
            continue
        try:
            value = float(token)
        except ValueError as error:
            raise StudyError(f"invalid raw-a draw at line {line_number}") from error
        if not math.isfinite(value) or value < 0.0:
            raise StudyError(f"invalid raw-a draw at line {line_number}")
        count += 1
    return count


def verify_frozen_auxiliary_inputs() -> None:
    for role, expected in EXPECTED_ANALYSIS_SOURCE_SHA256.items():
        path = ANALYSIS_SOURCE_PATHS[role].resolve()
        if not path.is_file() or sha256(path) != expected:
            raise StudyError(f"frozen {role} source changed: {path}")
    if not RAW_A_PATH.is_file() or sha256(RAW_A_PATH) != RAW_A_SHA256:
        raise StudyError("frozen raw-a draws changed")
    if raw_a_count(RAW_A_PATH) != 500:
        raise StudyError("frozen raw-a file must contain exactly 500 draws")
    if (
        not DIAGNOSTIC_477_PATH.is_file()
        or sha256(DIAGNOSTIC_477_PATH) != DIAGNOSTIC_477_SHA256
    ):
        raise StudyError("frozen 477.334-keV diagnostic changed")


def design_input_paths() -> list[Path]:
    """Bytes that define the generated geometry, optics, and event source."""
    paths = {
        Path(__file__).resolve(),
        Path(mono.__file__).resolve(),
        Path(optics.__file__).resolve(),
        optics.SURFACES_PATH.resolve(),
        *(path.resolve() for path in optics.MD_DB_DIR.rglob("*") if path.is_file()),
    }
    return sorted(paths)


def point_artifacts(point: dict[str, Any]) -> list[Path]:
    paths = [
        Path(point["initializer"]).resolve(),
        Path(point["parameters_file"]).resolve(),
        Path(point["macro"]).resolve(),
    ]
    if point.get("gdls_override"):
        paths.append(Path(point["gdls_override"]).resolve())
    if len(paths) != len(set(paths)):
        raise StudyError(f"duplicate artifact for point {point.get('id')}")
    return sorted(paths)


def exact_base_parameters() -> dict[str, Any]:
    return mono.base_optical_parameters(
        R_EFF,
        GDLS_ATTENUATION_SCALE,
        GDLS_FORCE_FULL_RECORD_OVERRIDE,
    )


def point_payload(
    *,
    index: int,
    energy_kev: float,
    output_dir: Path,
    curves: dict[str, Any],
    gdls_base_record: str,
) -> dict[str, Any]:
    identifier = mono.point_id(0.0, energy_kev)
    point_dir = output_dir / identifier
    initializer_path = point_dir / "initialize.mac"
    macro_path = point_dir / "mono_e.mac"
    parameters_path = point_dir / "parameters.json"
    gdls_override_path = point_dir / "GdLS_RENE_override.ratdb"
    parameters = exact_base_parameters()
    parameters["source_x_mm"] = 0.0
    optics.validate_parameters(parameters)
    if not mono.needs_gdls_full_record_override(parameters):
        raise StudyError("Lscale=2 must load a complete GdLS optical record")
    write_text(
        gdls_override_path,
        optics.build_gdls_override(gdls_base_record, parameters, curves),
    )
    initializer, diagnostics = optics.build_initializer(
        parameters, curves, gdls_override_path
    )
    required_initializer_lines = (
        "/rat/db/set GEO[target_GdLS] size [500.0,85.0,79.1176470588235]",
        "/rat/db/set GEO[target_GdLS] position [0.0,0.0,-18.8823529411765]",
    )
    if any(line not in initializer for line in required_initializer_lines):
        raise StudyError("initializer lacks the exact-2-L target override")
    if diagnostics.get("gdls_full_record_override_loaded") is not True:
        raise StudyError("complete GdLS override was not loaded")
    write_text(initializer_path, initializer)
    write_text(macro_path, mono.mono_macro(initializer_path, 0.0, energy_kev))
    payload = {
        "schema_version": SCHEMA_VERSION,
        "index": index,
        "id": identifier,
        "particle": mono.PARTICLE,
        "kinetic_energy_kev": energy_kev,
        "vertex_global_mm": list(POSITION_MM),
        "direction": "isotropic_4pi_gun2_zero_momentum_vector",
        "r_eff_flat_wet_dry": R_EFF,
        "gdls_attenuation_scale": GDLS_ATTENUATION_SCALE,
        "gdls_force_full_record_override": GDLS_FORCE_FULL_RECORD_OVERRIDE,
        "gdls_full_record_override_loaded": True,
        "pmt_efficiency_corr_id0_id1": list(mono.PMT_EFFICIENCY_CORR),
        "pmt_efficiency_corr_contract": mono.pmt_efficiency_corr_contract(),
        "optical_parameters": parameters,
        "derived_optics": diagnostics,
        "initializer": str(initializer_path),
        "parameters_file": str(parameters_path),
        "macro": str(macro_path),
        "gdls_override": str(gdls_override_path),
    }
    write_json(parameters_path, payload)
    locked = dict(payload)
    locked["artifact_sha256"] = {
        str(path): sha256(path) for path in point_artifacts(payload)
    }
    return locked


def command_design(arguments: argparse.Namespace) -> None:
    verify_frozen_auxiliary_inputs()
    output_dir = arguments.output_dir.expanduser().resolve()
    if output_dir != FINAL_DESIGN_DIR.resolve():
        raise StudyError(f"final design path is fixed: {FINAL_DESIGN_DIR}")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise StudyError(f"final design directory is not empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    curves = optics.load_base_curves()
    gdls_base_record = optics.find_record(
        optics.OPTICS_PATH.read_text(encoding="utf-8"), "OPTICS", "GdLS_RENE"
    )
    geometry_assertion = mono.assert_global_geometry()
    points = [
        point_payload(
            index=index,
            energy_kev=energy,
            output_dir=output_dir,
            curves=curves,
            gdls_base_record=gdls_base_record,
        )
        for index, energy in enumerate(ENERGIES_KEV)
    ]
    design = {
        "schema_version": SCHEMA_VERSION,
        "study": STUDY,
        "description": (
            "Center-only high-energy isotropic mono-electrons for a conditional "
            "MD energy-resolution curve; no detector data are used."
        ),
        "generated_dir": str(output_dir),
        "production_gate": (
            "standalone analysis sources and zero-ROOT preflight must be frozen "
            "and independently green before either approved RAT run"
        ),
        "r_eff_flat_wet_dry": R_EFF,
        "gdls_attenuation_scale": GDLS_ATTENUATION_SCALE,
        "gdls_attenuation_definition": (
            "multiplicative scale applied to the complete spectral "
            "OPTICS[GdLS_RENE].ABSLENGTH curve"
        ),
        "gdls_force_full_record_override": GDLS_FORCE_FULL_RECORD_OVERRIDE,
        "gdls_full_record_override_loaded": True,
        "pmt_efficiency_corr_id0_id1": list(mono.PMT_EFFICIENCY_CORR),
        "pmt_efficiency_corr_contract": mono.pmt_efficiency_corr_contract(),
        "particle": mono.PARTICLE,
        "kinetic_energies_kev": list(ENERGIES_KEV),
        "nominal_energies_mev": list(NOMINAL_ENERGIES_MEV),
        "bracket_factors": list(BRACKET_FACTORS),
        "vertex_global_mm": list(POSITION_MM),
        "direction": "isotropic_4pi_gun2_zero_momentum_vector",
        "events_per_point_contract": EVENTS_PER_POINT,
        "jobs_per_point_contract": JOBS_PER_POINT,
        "point_seed_spacing": POINT_SEED_SPACING,
        "approved_runs": {
            str(seed): str(path.resolve()) for seed, path in APPROVED_RUNS.items()
        },
        "immutable_dry_manifest_snapshots": {
            str(seed): str(path.resolve())
            for seed, path in DRY_SNAPSHOT_PATHS.items()
        },
        "production_preflight_path": str(PREFLIGHT_PATH.resolve()),
        "analysis_source_contract": {
            role: {
                "path": str(path.resolve()),
                "sha256": (
                    sha256(path)
                    if role == "simulation_driver"
                    else EXPECTED_ANALYSIS_SOURCE_SHA256[role]
                ),
            }
            for role, path in ANALYSIS_SOURCE_PATHS.items()
        },
        "fixed_geometry": {
            "fill": "exact_2L_underfill",
            "headspace_mm": 11.764705882353,
            "shield_global_z_mm": mono.SHIELD_GLOBAL_Z_MM,
            "target_local_z_mm": mono.TARGET_LOCAL_Z_MM,
            "target_half_z_mm": mono.TARGET_HALF_Z_MM,
            "target_global_center_z_mm": mono.VERTEX_GLOBAL_Z_MM,
            "target_global_z_bounds_mm": list(mono.LIQUID_GLOBAL_Z_BOUNDS_MM),
            "placement_assertion": geometry_assertion,
            "optical_coupling": "RTV27905_from_MD_database",
            "pmt_model": "H6527_from_MD_database",
        },
        "input_sha256": {str(path): sha256(path) for path in design_input_paths()},
        "points": points,
    }
    design_path = output_dir / "design.json"
    write_json(design_path, design)
    verify_design(design, design_path)
    print(f"Generated and verified {len(points)} high-energy points: {design_path}")


def verify_design(design: dict[str, Any], design_path: Path) -> None:
    verify_frozen_auxiliary_inputs()
    if design_path.resolve() != (FINAL_DESIGN_DIR / "design.json").resolve():
        raise StudyError(f"final design path is fixed: {FINAL_DESIGN_DIR / 'design.json'}")
    if design.get("schema_version") != SCHEMA_VERSION or design.get("study") != STUDY:
        raise StudyError(f"unsupported high-energy design: {design_path}")
    if not (
        design.get("kinetic_energies_kev") == list(ENERGIES_KEV)
        and design.get("nominal_energies_mev") == list(NOMINAL_ENERGIES_MEV)
        and design.get("bracket_factors") == list(BRACKET_FACTORS)
        and design.get("vertex_global_mm") == list(POSITION_MM)
        and float(design.get("r_eff_flat_wet_dry", math.nan)) == R_EFF
        and float(design.get("gdls_attenuation_scale", math.nan))
        == GDLS_ATTENUATION_SCALE
        and design.get("gdls_force_full_record_override") is False
        and design.get("gdls_full_record_override_loaded") is True
        and design.get("pmt_efficiency_corr_id0_id1")
        == list(mono.PMT_EFFICIENCY_CORR)
        and design.get("pmt_efficiency_corr_contract")
        == mono.pmt_efficiency_corr_contract()
        and design.get("events_per_point_contract") == EVENTS_PER_POINT
        and design.get("jobs_per_point_contract") == JOBS_PER_POINT
        and design.get("point_seed_spacing") == POINT_SEED_SPACING
        and design.get("approved_runs")
        == {str(seed): str(path.resolve()) for seed, path in APPROVED_RUNS.items()}
        and design.get("immutable_dry_manifest_snapshots")
        == {
            str(seed): str(path.resolve())
            for seed, path in DRY_SNAPSHOT_PATHS.items()
        }
        and design.get("production_preflight_path")
        == str(PREFLIGHT_PATH.resolve())
        and design.get("analysis_source_contract")
        == {
            role: {
                "path": str(path.resolve()),
                "sha256": (
                    sha256(path)
                    if role == "simulation_driver"
                    else EXPECTED_ANALYSIS_SOURCE_SHA256[role]
                ),
            }
            for role, path in ANALYSIS_SOURCE_PATHS.items()
        }
    ):
        raise StudyError("design differs from the frozen high-energy contract")
    if design.get("fixed_geometry", {}).get("placement_assertion") != mono.assert_global_geometry():
        raise StudyError("design geometry placement assertion changed")
    recorded_inputs = design.get("input_sha256")
    if not isinstance(recorded_inputs, dict):
        raise StudyError("design has no input hash lock")
    normalized_inputs = {
        Path(path).resolve(): digest for path, digest in recorded_inputs.items()
    }
    expected_inputs = design_input_paths()
    if set(normalized_inputs) != set(expected_inputs):
        raise StudyError("design input lock set differs from current production inputs")
    for path in expected_inputs:
        if not path.is_file() or normalized_inputs[path] != sha256(path):
            raise StudyError(f"design input changed: {path}")

    points = design.get("points")
    if not isinstance(points, list) or len(points) != len(ENERGIES_KEV):
        raise StudyError("design must contain exactly twelve points")
    curves = optics.load_base_curves()
    gdls_base_record = optics.find_record(
        optics.OPTICS_PATH.read_text(encoding="utf-8"), "OPTICS", "GdLS_RENE"
    )
    expected_parameters = exact_base_parameters()
    expected_parameters["source_x_mm"] = 0.0
    identifiers: set[str] = set()
    for index, (point, energy_kev) in enumerate(zip(points, ENERGIES_KEV)):
        identifier = mono.point_id(0.0, energy_kev)
        if not isinstance(point, dict) or point.get("id") != identifier:
            raise StudyError(f"wrong point identifier/order at index {index}")
        if identifier in identifiers:
            raise StudyError(f"duplicate point identifier: {identifier}")
        identifiers.add(identifier)
        if not (
            point.get("schema_version") == SCHEMA_VERSION
            and point.get("index") == index
            and point.get("particle") == mono.PARTICLE
            and float(point.get("kinetic_energy_kev", math.nan)) == energy_kev
            and point.get("vertex_global_mm") == list(POSITION_MM)
            and point.get("direction") == "isotropic_4pi_gun2_zero_momentum_vector"
            and float(point.get("r_eff_flat_wet_dry", math.nan)) == R_EFF
            and float(point.get("gdls_attenuation_scale", math.nan))
            == GDLS_ATTENUATION_SCALE
            and point.get("gdls_force_full_record_override") is False
            and point.get("gdls_full_record_override_loaded") is True
            and point.get("pmt_efficiency_corr_id0_id1")
            == list(mono.PMT_EFFICIENCY_CORR)
            and point.get("pmt_efficiency_corr_contract")
            == mono.pmt_efficiency_corr_contract()
            and point.get("optical_parameters") == expected_parameters
        ):
            raise StudyError(f"point physics differs from contract: {identifier}")
        artifacts = point_artifacts(point)
        locks = point.get("artifact_sha256")
        if not isinstance(locks, dict):
            raise StudyError(f"point lacks artifact hashes: {identifier}")
        normalized_locks = {Path(path).resolve(): digest for path, digest in locks.items()}
        if set(normalized_locks) != set(artifacts):
            raise StudyError(f"artifact lock set mismatch: {identifier}")
        for path in artifacts:
            if not path.is_file() or normalized_locks[path] != sha256(path):
                raise StudyError(f"generated artifact changed: {path}")
        parameters_path = Path(point["parameters_file"]).resolve()
        expected_parameter_record = dict(point)
        expected_parameter_record.pop("artifact_sha256")
        if load_json(parameters_path) != expected_parameter_record:
            raise StudyError(f"parameter record differs from design: {identifier}")
        gdls_override = Path(point["gdls_override"]).resolve()
        if gdls_override.read_text(encoding="utf-8") != optics.build_gdls_override(
            gdls_base_record, expected_parameters, curves
        ):
            raise StudyError(f"GdLS full-record override differs: {identifier}")
        initializer_path = Path(point["initializer"]).resolve()
        expected_initializer, diagnostics = optics.build_initializer(
            expected_parameters, curves, gdls_override
        )
        if (
            initializer_path.read_text(encoding="utf-8") != expected_initializer
            or point.get("derived_optics") != diagnostics
        ):
            raise StudyError(f"initializer semantics differ: {identifier}")
        macro_path = Path(point["macro"]).resolve()
        if macro_path.read_text(encoding="utf-8") != mono.mono_macro(
            initializer_path, 0.0, energy_kev
        ):
            raise StudyError(f"source macro semantics differ: {identifier}")


def resolve_manifest_path(raw: str) -> Path:
    path = Path(raw)
    return path if path.is_absolute() else PROJECT_ROOT / path


def declared_runtime_inputs(spec: dict[str, Any], design_path: Path) -> list[Path]:
    paths = [
        Path(spec["initializer"]).resolve(),
        Path(spec["parameters_file"]).resolve(),
        optics.SURFACES_PATH.resolve(),
        design_path.resolve(),
        PREFLIGHT_PATH.resolve(),
        *design_input_paths(),
    ]
    if spec.get("gdls_override"):
        paths.append(Path(spec["gdls_override"]).resolve())
    return sorted(set(paths))


def validate_run_artifacts(
    spec: dict[str, Any], design_path: Path
) -> tuple[bool, str]:
    output = Path(spec["output"])
    validation_path = output.with_suffix(".validation.json")
    rat_manifest_path = output.with_suffix(".manifest.json")
    for path in (output, validation_path, rat_manifest_path):
        if not path.is_file() or path.stat().st_size <= 0:
            return False, f"missing or empty artifact: {path}"
    try:
        validation = load_json(validation_path)
        manifest = load_json(rat_manifest_path)
    except StudyError as error:
        return False, str(error)
    events = int(spec["events"])
    if not (
        validation.get("ok") is True
        and validation.get("mode") == "outntuple"
        and validation.get("expected_ds_events") == events
        and validation.get("processed_ds_events") == events
        and validation.get("output_entries") == events
        and not validation.get("error")
    ):
        return False, "outntuple validation does not prove the requested event count"
    request = manifest.get("request", {})
    if not (
        request.get("events") == events
        and request.get("base_seed") == int(spec["seed"])
        and request.get("jobs_used") == int(spec["jobs"])
        and request.get("validation_mode") == "outntuple"
    ):
        return False, "RAT request differs from the locked run"
    if manifest.get("assets", {}).get("output", {}).get("sha256") != sha256(output):
        return False, "ROOT SHA differs from the RAT manifest"
    if manifest.get("validation", {}).get("ok") is not True:
        return False, "RAT manifest embeds failed validation"
    if manifest.get("diagnostics", {}).get("fatal_log_patterns"):
        return False, "RAT manifest records fatal worker log patterns"
    workers = manifest.get("workers")
    if not isinstance(workers, list) or len(workers) != JOBS_PER_POINT:
        return False, "RAT manifest worker count differs"
    try:
        observed_seeds = sorted(int(worker["seed"]) for worker in workers)
        observed_indices = sorted(int(worker["index"]) for worker in workers)
        worker_events = sum(int(worker["events"]) for worker in workers)
    except (KeyError, TypeError, ValueError):
        return False, "RAT manifest contains malformed worker records"
    if not (
        observed_seeds == list(range(int(spec["seed"]), int(spec["seed"]) + JOBS_PER_POINT))
        and observed_indices == list(range(JOBS_PER_POINT))
        and worker_events == EVENTS_PER_POINT
    ):
        return False, "worker seeds, indices, or event sum differ"
    macro = Path(spec["macro"]).resolve()
    if manifest.get("inputs", {}).get("user_macro", {}).get("sha256") != sha256(macro):
        return False, "mono-electron macro hash mismatch"
    declared: dict[Path, str] = {}
    for entry in manifest.get("inputs", {}).get("declared", []):
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            declared[resolve_manifest_path(entry["path"]).resolve()] = entry.get("sha256", "")
    for path in declared_runtime_inputs(spec, design_path):
        if declared.get(path) != sha256(path):
            return False, f"declared input missing or changed: {path}"
    return True, "ok"


def build_run_specs(
    design: dict[str, Any], output_dir: Path, base_seed: int
) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for point in design["points"]:
        seed = base_seed + int(point["index"]) * POINT_SEED_SPACING
        if seed + JOBS_PER_POINT - 1 > 2_147_483_646:
            raise StudyError("seed range exceeds RAT's signed 32-bit limit")
        output = output_dir / point["id"] / "mono_e.root"
        specs.append(
            {
                "point": point["id"],
                "point_index": point["index"],
                "kinetic_energy_kev": point["kinetic_energy_kev"],
                "vertex_global_mm": point["vertex_global_mm"],
                "events": EVENTS_PER_POINT,
                "jobs": JOBS_PER_POINT,
                "seed": seed,
                "seed_last_worker": seed + JOBS_PER_POINT - 1,
                "macro": point["macro"],
                "initializer": point["initializer"],
                "parameters_file": point["parameters_file"],
                "gdls_override": point["gdls_override"],
                "gdls_attenuation_scale": point["gdls_attenuation_scale"],
                "gdls_force_full_record_override": point[
                    "gdls_force_full_record_override"
                ],
                "gdls_full_record_override_loaded": point[
                    "gdls_full_record_override_loaded"
                ],
                "output": str(output),
                "status": "pending",
            }
        )
    ranges = sorted((spec["seed"], spec["seed_last_worker"]) for spec in specs)
    if any(left[1] >= right[0] for left, right in zip(ranges, ranges[1:])):
        raise StudyError("worker seed ranges overlap between points")
    return specs


def build_run_manifest(
    design_path: Path,
    design: dict[str, Any],
    output_dir: Path,
    base_seed: int,
    status: str,
) -> dict[str, Any]:
    specs = build_run_specs(design, output_dir, base_seed)
    for spec in specs:
        spec["status"] = status
    return {
        "schema_version": SCHEMA_VERSION,
        "study": STUDY,
        "design": str(design_path.resolve()),
        "design_sha256": sha256(design_path),
        "events_per_point": EVENTS_PER_POINT,
        "jobs_per_run": JOBS_PER_POINT,
        "base_seed": base_seed,
        "point_seed_spacing": POINT_SEED_SPACING,
        "r_eff_flat_wet_dry": R_EFF,
        "gdls_attenuation_scale": GDLS_ATTENUATION_SCALE,
        "gdls_force_full_record_override": False,
        "gdls_full_record_override_loaded": True,
        "pmt_efficiency_corr_id0_id1": list(mono.PMT_EFFICIENCY_CORR),
        "production_preflight_required": True,
        "immutable_dry_snapshot": str(DRY_SNAPSHOT_PATHS[base_seed].resolve()),
        "runs": specs,
    }


def validate_dry_snapshot(
    snapshot_path: Path,
    design: dict[str, Any],
    design_path: Path,
    base_seed: int,
) -> dict[str, Any]:
    if snapshot_path.resolve() != DRY_SNAPSHOT_PATHS[base_seed].resolve():
        raise StudyError("dry snapshot path differs from the frozen contract")
    snapshot = load_json(snapshot_path)
    expected = build_run_manifest(
        design_path, design, APPROVED_RUNS[base_seed].resolve(), base_seed, "dry_run"
    )
    if snapshot != expected:
        raise StudyError(f"immutable dry snapshot differs: {snapshot_path}")
    return snapshot


def verify_path_hash_record(
    record: Any,
    *,
    expected_path: Path,
    expected_sha256: str,
    label: str,
) -> None:
    if not isinstance(record, dict):
        raise StudyError(f"preflight lacks {label} record")
    path = Path(record.get("path", "")).resolve()
    if not (
        path == expected_path.resolve()
        and record.get("sha256") == expected_sha256
        and path.is_file()
        and sha256(path) == expected_sha256
    ):
        raise StudyError(f"preflight {label} path/SHA mismatch")


def validate_production_preflight(
    *,
    preflight_path: Path | None,
    expected_preflight_sha256: str | None,
    design: dict[str, Any],
    design_path: Path,
) -> dict[str, Any]:
    if preflight_path is None or expected_preflight_sha256 is None:
        raise StudyError("non-dry production requires --preflight and --preflight-sha256")
    path = preflight_path.expanduser().resolve()
    if path != PREFLIGHT_PATH.resolve():
        raise StudyError(f"production preflight path is fixed: {PREFLIGHT_PATH}")
    if not is_sha256(expected_preflight_sha256):
        raise StudyError("--preflight-sha256 must be one lowercase SHA-256")
    if not path.is_file() or sha256(path) != expected_preflight_sha256:
        raise StudyError("production preflight SHA mismatch")
    preflight = load_json(path)
    if not (
        preflight.get("schema_version") == 1
        and preflight.get("study") == PREFLIGHT_STUDY
        and preflight.get("status") == "green_frozen_before_production_root"
        and preflight.get("root_files_present") is False
        and preflight.get("root_file_count") == 0
        and preflight.get("analysis_output_absent") is True
        and Path(preflight.get("analysis_output", "")).resolve()
        == ANALYSIS_OUTPUT_DIR.resolve()
        and preflight.get("root_counts") == {"seed1": 0, "seed2": 0}
    ):
        raise StudyError("production preflight is not the frozen ROOT0 green state")

    source_hashes = preflight.get("source_hashes")
    if not isinstance(source_hashes, dict) or set(source_hashes) != set(
        ANALYSIS_SOURCE_PATHS
    ):
        raise StudyError("preflight source hash roles differ")
    for role, source_path in ANALYSIS_SOURCE_PATHS.items():
        expected = (
            sha256(source_path)
            if role == "simulation_driver"
            else EXPECTED_ANALYSIS_SOURCE_SHA256[role]
        )
        verify_path_hash_record(
            source_hashes[role],
            expected_path=source_path,
            expected_sha256=expected,
            label=role,
        )

    verify_path_hash_record(
        preflight.get("design"),
        expected_path=design_path,
        expected_sha256=sha256(design_path),
        label="design",
    )
    dry_records = preflight.get("dry_manifests")
    if not isinstance(dry_records, dict) or set(dry_records) != {"seed1", "seed2"}:
        raise StudyError("preflight dry-manifest roles differ")
    for label, base_seed in (("seed1", 1_308_240_001), ("seed2", 1_508_240_001)):
        snapshot_path = DRY_SNAPSHOT_PATHS[base_seed].resolve()
        snapshot = validate_dry_snapshot(
            snapshot_path, design, design_path, base_seed
        )
        record = dry_records[label]
        verify_path_hash_record(
            record,
            expected_path=snapshot_path,
            expected_sha256=sha256(snapshot_path),
            label=f"dry_manifests.{label}",
        )
        if not (
            record.get("base_seed") == base_seed
            and len(snapshot["runs"]) == len(ENERGIES_KEV)
            and all(run.get("status") == "dry_run" for run in snapshot["runs"])
        ):
            raise StudyError(f"preflight {label} dry-run contract differs")

    verify_path_hash_record(
        preflight.get("raw_a"),
        expected_path=RAW_A_PATH,
        expected_sha256=RAW_A_SHA256,
        label="raw_a",
    )
    if preflight["raw_a"].get("count") != 500 or raw_a_count(RAW_A_PATH) != 500:
        raise StudyError("preflight raw-a count differs")
    verify_path_hash_record(
        preflight.get("diagnostic_477"),
        expected_path=DIAGNOSTIC_477_PATH,
        expected_sha256=DIAGNOSTIC_477_SHA256,
        label="diagnostic_477",
    )

    approved = preflight.get("approved_runs")
    if not isinstance(approved, dict) or set(approved) != {"seed1", "seed2"}:
        raise StudyError("preflight approved-run roles differ")
    for label, base_seed in (("seed1", 1_308_240_001), ("seed2", 1_508_240_001)):
        record = approved[label]
        if not isinstance(record, dict) or not (
            Path(record.get("output_dir", "")).resolve()
            == APPROVED_RUNS[base_seed].resolve()
            and record.get("base_seed") == base_seed
            and record.get("expected_points") == len(ENERGIES_KEV)
            and record.get("events_per_point") == EVENTS_PER_POINT
            and record.get("jobs") == JOBS_PER_POINT
            and record.get("root_count_at_preflight") == 0
        ):
            raise StudyError(f"preflight approved_runs.{label} differs")

    audit = preflight.get("global_seed_and_output_audit")
    if not isinstance(audit, dict) or not (
        audit.get("worker_seeds_unique") == 576
        and audit.get("output_paths_unique") == 24
        and audit.get("global_collisions") == 0
        and isinstance(audit.get("other_nondry_run_manifests_scanned"), int)
        and audit.get("other_nondry_run_manifests_scanned") >= 0
    ):
        raise StudyError("preflight global seed/output audit differs")

    if not isinstance(preflight.get("statistical_contract"), dict):
        raise StudyError("preflight lacks the embedded statistical contract")
    canonical = json.dumps(
        preflight["statistical_contract"],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    if hashlib.sha256(canonical).hexdigest() != STATISTICAL_CONTRACT_SHA256:
        raise StudyError("embedded statistical contract SHA mismatch")
    return preflight


def validate_launch_or_resume_state(
    *,
    design: dict[str, Any],
    design_path: Path,
    output_dir: Path,
    base_seed: int,
    expected_preflight_sha256: str,
) -> str:
    snapshot = validate_dry_snapshot(
        DRY_SNAPSHOT_PATHS[base_seed], design, design_path, base_seed
    )
    manifest_path = output_dir / "run_manifest.json"
    if not manifest_path.is_file():
        raise StudyError("target run_manifest.json must equal its dry snapshot")
    current = load_json(manifest_path)
    expected_outputs = {Path(run["output"]).resolve() for run in snapshot["runs"]}
    observed_roots = {path.resolve() for path in output_dir.rglob("*.root")}
    if not observed_roots.issubset(expected_outputs):
        raise StudyError("target output contains an unexpected ROOT file")
    if current == snapshot:
        if observed_roots:
            raise StudyError("first production launch requires target ROOT0")
        for run in snapshot["runs"]:
            output = Path(run["output"])
            if any(
                path.exists()
                for path in (
                    output,
                    output.with_suffix(".validation.json"),
                    output.with_suffix(".manifest.json"),
                )
            ):
                raise StudyError("first production launch found a final artifact")
        return "first_launch"

    allowed_extra = {"production_preflight_path", "production_preflight_sha256"}
    if set(current) - set(snapshot) != allowed_extra:
        raise StudyError("resume manifest has unexpected header fields")
    for key, value in snapshot.items():
        if key != "runs" and current.get(key) != value:
            raise StudyError(f"resume manifest header changed: {key}")
    if not (
        current.get("production_preflight_path") == str(PREFLIGHT_PATH.resolve())
        and current.get("production_preflight_sha256")
        == expected_preflight_sha256
    ):
        raise StudyError("resume manifest preflight pin changed")
    runs = current.get("runs")
    if not isinstance(runs, list) or len(runs) != len(snapshot["runs"]):
        raise StudyError("resume manifest point count changed")
    for dry, run in zip(snapshot["runs"], runs):
        for key, value in dry.items():
            if key != "status" and run.get(key) != value:
                raise StudyError(f"resume point changed: {dry['point']}:{key}")
        if set(run) - set(dry) not in (set(), {"output_sha256"}):
            raise StudyError(f"resume point has unexpected fields: {dry['point']}")
        if run.get("status") not in {
            "pending",
            "running",
            "complete",
            "skipped_complete",
        }:
            raise StudyError(f"invalid resume status: {dry['point']}")
        valid, reason = validate_run_artifacts(run, design_path)
        output = Path(run["output"])
        artifacts = (
            output,
            output.with_suffix(".validation.json"),
            output.with_suffix(".manifest.json"),
        )
        if valid:
            if run.get("output_sha256", sha256(output)) != sha256(output):
                raise StudyError(f"resume ROOT SHA changed: {dry['point']}")
        elif any(path.exists() for path in artifacts):
            raise StudyError(f"invalid partial final artifact: {dry['point']}: {reason}")
        elif run.get("status") in {"complete", "skipped_complete"}:
            raise StudyError(f"resume complete point lacks valid output: {dry['point']}")
    return "resume"


def command_run(arguments: argparse.Namespace) -> None:
    design_path = arguments.design.expanduser().resolve()
    design = load_json(design_path)
    verify_design(design, design_path)
    if arguments.events != EVENTS_PER_POINT or arguments.jobs != JOBS_PER_POINT:
        raise StudyError(
            f"production contract is exactly {EVENTS_PER_POINT} events and "
            f"{JOBS_PER_POINT} jobs per point"
        )
    base_seed = int(arguments.seed)
    if base_seed not in APPROVED_RUNS:
        raise StudyError(f"unapproved base seed: {base_seed}")
    output_dir = arguments.output_dir.expanduser().resolve()
    if output_dir != APPROVED_RUNS[base_seed].resolve():
        raise StudyError("base seed and approved output directory do not match")
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "run_manifest.json"
    if arguments.dry_run:
        manifest = build_run_manifest(
            design_path, design, output_dir, base_seed, "dry_run"
        )
        if any(output_dir.rglob("*.root")):
            raise StudyError("dry preparation requires target ROOT0")
        for spec in manifest["runs"]:
            output = Path(spec["output"])
            if any(
                path.exists()
                for path in (
                    output,
                    output.with_suffix(".validation.json"),
                    output.with_suffix(".manifest.json"),
                )
            ):
                raise StudyError("dry preparation found a final RAT artifact")
            command = [
                str(SIMULATION_DIR / "run.sh"),
                "--macro",
                spec["macro"],
                "--events",
                str(EVENTS_PER_POINT),
                "--jobs",
                str(JOBS_PER_POINT),
                "--seed",
                str(spec["seed"]),
                "--output",
                spec["output"],
                "--validation",
                "outntuple",
            ]
            for path in declared_runtime_inputs(spec, design_path):
                command.extend(["--input", str(path)])
            print("DRY", spec["point"], "seed", spec["seed"])
            print(" ".join(command))
        write_json(manifest_path, manifest)
        snapshot_path = DRY_SNAPSHOT_PATHS[base_seed]
        if snapshot_path.exists() and load_json(snapshot_path) != manifest:
            raise StudyError(f"refusing to replace a different dry snapshot: {snapshot_path}")
        write_json(snapshot_path, manifest)
        if manifest_path.read_bytes() != snapshot_path.read_bytes():
            raise StudyError("target dry manifest and immutable snapshot differ")
        print(f"Dry run manifest: {manifest_path}")
        print(f"Immutable snapshot: {snapshot_path}")
        return

    if arguments.force:
        raise StudyError("--force is forbidden for approved production")
    validate_production_preflight(
        preflight_path=arguments.preflight,
        expected_preflight_sha256=arguments.preflight_sha256,
        design=design,
        design_path=design_path,
    )
    launch_state = validate_launch_or_resume_state(
        design=design,
        design_path=design_path,
        output_dir=output_dir,
        base_seed=base_seed,
        expected_preflight_sha256=arguments.preflight_sha256,
    )
    manifest = build_run_manifest(
        design_path, design, output_dir, base_seed, "pending"
    )
    manifest["production_preflight_path"] = str(PREFLIGHT_PATH.resolve())
    manifest["production_preflight_sha256"] = arguments.preflight_sha256
    write_json(manifest_path, manifest)
    print(
        "PRODUCTION GATE PASS",
        launch_state,
        "preflight",
        sha256(PREFLIGHT_PATH),
    )
    for spec in manifest["runs"]:
        output = Path(spec["output"])
        existing_valid, reason = validate_run_artifacts(spec, design_path)
        artifacts = [
            output,
            output.with_suffix(".validation.json"),
            output.with_suffix(".manifest.json"),
        ]
        if existing_valid:
            spec["status"] = "skipped_complete"
            spec["output_sha256"] = sha256(output)
            write_json(manifest_path, manifest)
            print(f"SKIP complete: {spec['point']}")
            continue
        if any(path.exists() for path in artifacts):
            raise StudyError(
                f"existing output is not safely reusable ({reason}): {output}"
            )
        command = [
            str(SIMULATION_DIR / "run.sh"),
            "--macro",
            spec["macro"],
            "--events",
            str(EVENTS_PER_POINT),
            "--jobs",
            str(JOBS_PER_POINT),
            "--seed",
            str(spec["seed"]),
            "--output",
            spec["output"],
            "--validation",
            "outntuple",
        ]
        for path in declared_runtime_inputs(spec, design_path):
            command.extend(["--input", str(path)])
        print("RUN", spec["point"], "seed", spec["seed"])
        spec["status"] = "running"
        write_json(manifest_path, manifest)
        subprocess.run(command, cwd=PROJECT_ROOT, check=True)
        valid, reason = validate_run_artifacts(spec, design_path)
        if not valid:
            raise StudyError(f"new run failed provenance validation: {reason}")
        spec["status"] = "complete"
        spec["output_sha256"] = sha256(output)
        write_json(manifest_path, manifest)
    print(f"Run manifest: {manifest_path}")


def verified_complete_specs(
    design: dict[str, Any], design_path: Path, output_dir: Path
) -> list[dict[str, Any]]:
    verify_design(design, design_path)
    manifest = load_json(output_dir / "run_manifest.json")
    if not (
        manifest.get("schema_version") == SCHEMA_VERSION
        and manifest.get("study") == STUDY
        and Path(manifest.get("design", "")).resolve() == design_path.resolve()
        and manifest.get("design_sha256") == sha256(design_path)
        and manifest.get("events_per_point") == EVENTS_PER_POINT
        and manifest.get("jobs_per_run") == JOBS_PER_POINT
        and int(manifest.get("base_seed", -1)) in APPROVED_RUNS
        and manifest.get("point_seed_spacing") == POINT_SEED_SPACING
        and float(manifest.get("r_eff_flat_wet_dry", math.nan)) == R_EFF
        and float(manifest.get("gdls_attenuation_scale", math.nan))
        == GDLS_ATTENUATION_SCALE
        and manifest.get("gdls_force_full_record_override") is False
        and manifest.get("gdls_full_record_override_loaded") is True
        and manifest.get("pmt_efficiency_corr_id0_id1")
        == list(mono.PMT_EFFICIENCY_CORR)
        and manifest.get("immutable_dry_snapshot")
        == str(DRY_SNAPSHOT_PATHS[int(manifest.get("base_seed", -1))].resolve())
        and manifest.get("production_preflight_path")
        == str(PREFLIGHT_PATH.resolve())
        and is_sha256(manifest.get("production_preflight_sha256"))
        and PREFLIGHT_PATH.is_file()
        and sha256(PREFLIGHT_PATH)
        == manifest.get("production_preflight_sha256")
    ):
        raise StudyError("run manifest differs from the locked production contract")
    expected = build_run_specs(
        design, output_dir.resolve(), int(manifest["base_seed"])
    )
    observed = manifest.get("runs")
    if not isinstance(observed, list) or len(observed) != len(expected):
        raise StudyError("run manifest does not contain all twelve points")
    complete: list[dict[str, Any]] = []
    for locked, spec in zip(expected, observed):
        for key, value in locked.items():
            if key != "status" and spec.get(key) != value:
                raise StudyError(f"run specification changed: {locked['point']}:{key}")
        if spec.get("status") not in {"complete", "skipped_complete"}:
            raise StudyError(f"run is incomplete: {locked['point']}")
        valid, reason = validate_run_artifacts(spec, design_path)
        if not valid:
            raise StudyError(f"run provenance failed for {locked['point']}: {reason}")
        complete.append(spec)
    return complete


def command_production_preflight(arguments: argparse.Namespace) -> None:
    design_path = arguments.design.expanduser().resolve()
    design = load_json(design_path)
    verify_design(design, design_path)
    base_seed = int(arguments.seed)
    if base_seed not in APPROVED_RUNS:
        raise StudyError(f"unapproved base seed: {base_seed}")
    output_dir = arguments.output_dir.expanduser().resolve()
    if output_dir != APPROVED_RUNS[base_seed].resolve():
        raise StudyError("base seed and approved output directory do not match")
    validate_production_preflight(
        preflight_path=arguments.preflight,
        expected_preflight_sha256=arguments.preflight_sha256,
        design=design,
        design_path=design_path,
    )
    state = validate_launch_or_resume_state(
        design=design,
        design_path=design_path,
        output_dir=output_dir,
        base_seed=base_seed,
        expected_preflight_sha256=arguments.preflight_sha256,
    )
    print(
        "Production preflight PASS:",
        f"seed={base_seed}",
        f"state={state}",
        f"sha256={arguments.preflight_sha256}",
    )


def command_verify(arguments: argparse.Namespace) -> None:
    design_path = arguments.design.expanduser().resolve()
    verify_design(load_json(design_path), design_path)
    print(f"Design verification PASS: {design_path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Schema-v4 center high-energy mono-electron MC production"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    design = subparsers.add_parser("design", help="generate the locked 12-point design")
    design.add_argument("--output-dir", type=Path, required=True)
    design.set_defaults(function=command_design)
    run = subparsers.add_parser("run", help="dry-run or execute one approved seed grid")
    run.add_argument("--design", type=Path, required=True)
    run.add_argument("--output-dir", type=Path, required=True)
    run.add_argument("--events", type=int, required=True)
    run.add_argument("--jobs", type=int, required=True)
    run.add_argument("--seed", type=int, required=True)
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--force", action="store_true")
    run.add_argument("--preflight", type=Path)
    run.add_argument("--preflight-sha256")
    run.set_defaults(function=command_run)
    preflight = subparsers.add_parser(
        "production-preflight",
        help="verify the frozen gate without starting RAT",
    )
    preflight.add_argument("--design", type=Path, required=True)
    preflight.add_argument("--output-dir", type=Path, required=True)
    preflight.add_argument("--seed", type=int, required=True)
    preflight.add_argument("--preflight", type=Path, required=True)
    preflight.add_argument("--preflight-sha256", required=True)
    preflight.set_defaults(function=command_production_preflight)
    verify = subparsers.add_parser("verify", help="rehash and verify a design")
    verify.add_argument("--design", type=Path, required=True)
    verify.set_defaults(function=command_verify)
    return parser


def main() -> int:
    arguments = build_parser().parse_args()
    try:
        arguments.function(arguments)
    except (StudyError, mono.StudyError, optics.ScanError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
