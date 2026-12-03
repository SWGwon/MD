#!/usr/bin/env python3
"""Hash-locked fixed-position mono-electron response study for the MD detector.

This driver is intentionally separate from ``data_mc_optical_scan``.  It reuses
that study's geometry/optics initializer builder, but owns its design, run,
validation, and analysis manifests.  No command runs RAT unless the explicit
``run`` subcommand is used without ``--dry-run``.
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
from types import SimpleNamespace
from typing import Any, Sequence


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[2]
SIMULATION_DIR = PROJECT_ROOT / "simulation"
ANALYZER_PATH = SCRIPT_DIR / "analyze_mono_e_response.cpp"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from simulation.studies.data_mc_optical_scan import optical_scan as optics  # noqa: E402


SCHEMA_VERSION = 3
ENERGIES_KEV = (452.334, 477.334, 502.334)
POSITIONS_MM = (-400.0, 0.0, 400.0)
PMT_EFFICIENCY_CORR_RAW = (1.261, 0.946)
PMT_EFFICIENCY_CORR_GEOMETRIC_MEAN = math.sqrt(
    PMT_EFFICIENCY_CORR_RAW[0] * PMT_EFFICIENCY_CORR_RAW[1]
)
# Exact frozen values carried by the selected Cs-137 Lscale=2 MC grid.  Do not
# recompute these from the rounded raw pair: doing so shifts PMT0 by 3e-16 and
# breaks exact cross-study parameter/provenance equality.
PMT_EFFICIENCY_CORR = (1.1545479515879176, 0.8661398590025138)
PARTICLE = "e-"
MIN_PRODUCTION_EVENTS_PER_POINT = 100_000

# MD.geo places lead_shield at global z=+13 mm.  The exact-2-L initializer
# places target_GdLS at local z=-18.8823529411765 mm with half-height
# 79.1176470588235 mm.  Generator point coordinates are global, not local.
SHIELD_GLOBAL_Z_MM = 13.0
TARGET_LOCAL_Z_MM = -18.8823529411765
TARGET_HALF_Z_MM = 79.1176470588235
VERTEX_GLOBAL_Z_MM = SHIELD_GLOBAL_Z_MM + TARGET_LOCAL_Z_MM
LIQUID_GLOBAL_Z_BOUNDS_MM = (
    VERTEX_GLOBAL_Z_MM - TARGET_HALF_Z_MM,
    VERTEX_GLOBAL_Z_MM + TARGET_HALF_Z_MM,
)


class StudyError(RuntimeError):
    """Invalid design, incomplete run, or failed provenance validation."""


def pmt_efficiency_corr_contract() -> dict[str, Any]:
    """Return the immutable relative-only PMT correction convention."""
    return {
        "convention": "frozen_exact_cs_grid_pair_geometric_mean_one",
        "raw_id0_id1": list(PMT_EFFICIENCY_CORR_RAW),
        "raw_geometric_mean": PMT_EFFICIENCY_CORR_GEOMETRIC_MEAN,
        "relative_ratio_id0_over_id1": (
            PMT_EFFICIENCY_CORR_RAW[0] / PMT_EFFICIENCY_CORR_RAW[1]
        ),
        "normalized_id0_id1": list(PMT_EFFICIENCY_CORR),
        "normalized_geometric_mean": math.sqrt(
            PMT_EFFICIENCY_CORR[0] * PMT_EFFICIENCY_CORR[1]
        ),
        "normalization_target_geometric_mean": 1.0,
        "normalization_constraint": "corr_id0 * corr_id1 = 1",
        "exact_transfer_note": (
            "normalized pair copied byte-for-number from the selected Cs-137 "
            "Lscale=2 grid; never recomputed from the rounded raw pair"
        ),
    }


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def write_text(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(path)


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise StudyError(f"missing file: {path}") from error
    except json.JSONDecodeError as error:
        raise StudyError(f"invalid JSON in {path}: {error}") from error


def compact_number(value: float) -> str:
    return format(float(value), ".12g")


def point_id(x_mm: float, energy_kev: float) -> str:
    x_label = "0" if x_mm == 0.0 else ("m" if x_mm < 0.0 else "p") + str(int(abs(x_mm)))
    energy_label = compact_number(energy_kev).replace(".", "p")
    return f"electron_x_{x_label}_e_{energy_label}kev"


def design_input_paths() -> list[Path]:
    """Files whose bytes define generated artifacts or reported quantities."""
    paths = {
        Path(__file__).resolve(),
        ANALYZER_PATH.resolve(),
        Path(optics.__file__).resolve(),
        optics.SURFACES_PATH.resolve(),
        *(path.resolve() for path in optics.MD_DB_DIR.rglob("*") if path.is_file()),
    }
    return sorted(paths)


def artifact_paths(point: dict[str, Any]) -> list[Path]:
    try:
        paths = [
            Path(point["initializer"]).resolve(),
            Path(point["parameters_file"]).resolve(),
            Path(point["macro"]).resolve(),
        ]
        if point.get("gdls_override"):
            paths.append(Path(point["gdls_override"]).resolve())
    except (KeyError, TypeError) as error:
        raise StudyError(f"malformed artifacts for point {point.get('id')}") from error
    if len(paths) != len(set(paths)):
        raise StudyError(f"duplicate artifact for point {point.get('id')}")
    return sorted(paths)


def validate_r_eff(value: float) -> float:
    result = float(value)
    if not math.isfinite(result) or not 0.0 <= result <= 1.0:
        raise StudyError("R_eff must be finite and within [0, 1]")
    return result


def validate_gdls_attenuation_scale(value: float) -> float:
    result = float(value)
    if not math.isfinite(result) or result <= 0.0:
        raise StudyError("GdLS attenuation scale must be positive and finite")
    return result


def needs_gdls_full_record_override(parameters: dict[str, Any]) -> bool:
    return bool(
        parameters["gdls_abs_length_mm"] is not None
        or float(parameters["gdls_attenuation_scale"]) != 1.0
        or float(parameters["light_yield_ph_per_mev"]) != optics.base_gdls_light_yield()
        or parameters["gdls_force_full_record_override"]
    )


def assert_global_geometry() -> dict[str, Any]:
    """Prove the local-to-global target placement used by point generators."""
    geometry_text = (optics.MD_DB_DIR / "MD.geo").read_text(encoding="utf-8")
    positions: dict[str, list[float]] = {}
    for volume in ("lead_shield", "hdpe_shield", "shield_cavity"):
        record = optics.find_record(geometry_text, "GEO", volume)
        position = optics.parse_numeric_array(record, "position")
        if len(position) != 3:
            raise StudyError(f"GEO[{volume}] position is not a three-vector")
        positions[volume] = position
    inherited_global_z = sum(positions[name][2] for name in positions)
    center = inherited_global_z + TARGET_LOCAL_Z_MM
    bounds = (center - TARGET_HALF_Z_MM, center + TARGET_HALF_Z_MM)
    if not (
        abs(inherited_global_z - SHIELD_GLOBAL_Z_MM) < 1e-10
        and abs(center - (-5.8823529411765)) < 1e-10
        and abs(bounds[0] - (-85.0)) < 1e-10
        and abs(bounds[1] - 73.235294117647) < 1e-10
        and bounds[0] < VERTEX_GLOBAL_Z_MM < bounds[1]
    ):
        raise StudyError(
            "placed MD.geo hierarchy no longer gives the asserted global liquid bounds"
        )
    return {
        "placed_volume_positions_mm": positions,
        "inherited_global_z_mm": inherited_global_z,
        "target_override_local_z_mm": TARGET_LOCAL_Z_MM,
        "target_override_half_z_mm": TARGET_HALF_Z_MM,
        "target_global_center_z_mm": center,
        "target_global_z_bounds_mm": list(bounds),
    }


def mono_macro(initializer: Path, x_mm: float, energy_kev: float) -> str:
    energy_mev = energy_kev / 1000.0
    return (
        "# Generated fixed-position mono-electron macro; do not edit.\n"
        "# Zero momentum components select an isotropic direction over 4 pi.\n"
        "# simulation/run.sh appends the worker /run/beamOn command.\n\n"
        "/control/getEnv MD_RATPAC_PROJECT_ROOT\n"
        f"/control/execute {optics.macro_path(initializer)}\n\n"
        "/rat/proc splitevdaq\n"
        "/rat/proc count\n"
        "/rat/procset update 100\n"
        "/rat/proclast outntuple\n\n"
        "/generator/clear\n"
        "/generator/add combo gun2:point:poisson\n"
        f"/generator/pos/set {compact_number(x_mm)} 0.0 "
        f"{compact_number(VERTEX_GLOBAL_Z_MM)}\n"
        f"/generator/vtx/set {PARTICLE} 0.0 0.0 0.0 0.0 "
        f"{compact_number(energy_mev)} {compact_number(energy_mev)} "
        "0.0 0.0 0.0 1\n"
    )


def base_optical_parameters(
    r_eff: float,
    gdls_attenuation_scale: float,
    gdls_force_full_record_override: bool,
) -> dict[str, Any]:
    parameters = dict(optics.PARAMETER_DEFAULTS)
    parameters.update(
        {
            "ptfe_wet_flat_reflectivity": r_eff,
            "ptfe_dry_flat_reflectivity": r_eff,
            "pmt0_efficiency_corr": PMT_EFFICIENCY_CORR[0],
            "pmt1_efficiency_corr": PMT_EFFICIENCY_CORR[1],
            "gdls_attenuation_scale": gdls_attenuation_scale,
            "gdls_force_full_record_override": gdls_force_full_record_override,
            "source_x_mm": 0.0,
        }
    )
    optics.validate_parameters(parameters)
    return parameters


def command_design(arguments: argparse.Namespace) -> None:
    r_eff = validate_r_eff(arguments.r_eff)
    gdls_attenuation_scale = validate_gdls_attenuation_scale(
        arguments.gdls_attenuation_scale
    )
    gdls_force_full_record_override = bool(arguments.gdls_force_full_record_override)
    output_dir = arguments.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    curves = optics.load_base_curves()
    gdls_base_record = optics.find_record(
        optics.OPTICS_PATH.read_text(encoding="utf-8"), "OPTICS", "GdLS_RENE"
    )
    base_parameters = base_optical_parameters(
        r_eff,
        gdls_attenuation_scale,
        gdls_force_full_record_override,
    )
    geometry_assertion = assert_global_geometry()
    points: list[dict[str, Any]] = []

    pairs = [(x, energy) for x in POSITIONS_MM for energy in ENERGIES_KEV]
    for index, (x_mm, energy_kev) in enumerate(pairs):
        identifier = point_id(x_mm, energy_kev)
        point_dir = output_dir / identifier
        initializer_path = point_dir / "initialize.mac"
        macro_path = point_dir / "mono_e.mac"
        parameters_path = point_dir / "parameters.json"
        gdls_override_path: Path | None = None
        parameters = dict(base_parameters)
        parameters["source_x_mm"] = x_mm
        optics.validate_parameters(parameters)
        if needs_gdls_full_record_override(parameters):
            gdls_override_path = point_dir / "GdLS_RENE_override.ratdb"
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
            raise StudyError("reused initializer no longer contains the exact-2-L target override")
        write_text(initializer_path, initializer)
        write_text(macro_path, mono_macro(initializer_path, x_mm, energy_kev))
        payload = {
            "schema_version": SCHEMA_VERSION,
            "index": index,
            "id": identifier,
            "particle": PARTICLE,
            "kinetic_energy_kev": energy_kev,
            "vertex_global_mm": [x_mm, 0.0, VERTEX_GLOBAL_Z_MM],
            "direction": "isotropic_4pi_gun2_zero_momentum_vector",
            "r_eff_flat_wet_dry": r_eff,
            "gdls_attenuation_scale": gdls_attenuation_scale,
            "gdls_force_full_record_override": gdls_force_full_record_override,
            "gdls_full_record_override_loaded": bool(
                diagnostics["gdls_full_record_override_loaded"]
            ),
            "pmt_efficiency_corr_id0_id1": list(PMT_EFFICIENCY_CORR),
            "pmt_efficiency_corr_contract": pmt_efficiency_corr_contract(),
            "optical_parameters": parameters,
            "derived_optics": diagnostics,
            "initializer": str(initializer_path),
            "parameters_file": str(parameters_path),
            "macro": str(macro_path),
            "gdls_override": (
                str(gdls_override_path) if gdls_override_path is not None else None
            ),
        }
        write_json(parameters_path, payload)
        design_point = dict(payload)
        design_point["artifact_sha256"] = {
            str(path): sha256(path) for path in artifact_paths(payload)
        }
        points.append(design_point)

    design = {
        "schema_version": SCHEMA_VERSION,
        "study": "fixed_position_mono_e_energy_resolution",
        "description": (
            "Fixed-position isotropic mono-electrons for conditional MD energy-response "
            "validation; no detector data are used."
        ),
        "generated_dir": str(output_dir),
        "r_eff_flat_wet_dry": r_eff,
        "gdls_attenuation_scale": gdls_attenuation_scale,
        "gdls_attenuation_definition": (
            "multiplicative scale applied to the complete spectral "
            "OPTICS[GdLS_RENE].ABSLENGTH curve"
        ),
        "gdls_force_full_record_override": gdls_force_full_record_override,
        "gdls_full_record_override_loaded": needs_gdls_full_record_override(
            base_parameters
        ),
        "pmt_efficiency_corr_id0_id1": list(PMT_EFFICIENCY_CORR),
        "pmt_efficiency_corr_contract": pmt_efficiency_corr_contract(),
        "particle": PARTICLE,
        "kinetic_energies_kev": list(ENERGIES_KEV),
        "vertices_global_mm": [[x, 0.0, VERTEX_GLOBAL_Z_MM] for x in POSITIONS_MM],
        "direction": "isotropic_4pi_gun2_zero_momentum_vector",
        "fixed_geometry": {
            "fill": "exact_2L_underfill",
            "headspace_mm": 11.764705882353,
            "shield_global_z_mm": SHIELD_GLOBAL_Z_MM,
            "target_local_z_mm": TARGET_LOCAL_Z_MM,
            "target_half_z_mm": TARGET_HALF_Z_MM,
            "target_global_center_z_mm": VERTEX_GLOBAL_Z_MM,
            "target_global_z_bounds_mm": list(LIQUID_GLOBAL_Z_BOUNDS_MM),
            "placement_assertion": geometry_assertion,
            "optical_coupling": "RTV27905_from_MD_database",
            "pmt_model": "H6527_from_MD_database",
        },
        "input_sha256": {str(path): sha256(path) for path in design_input_paths()},
        "points": points,
    }
    design_path = output_dir / "design.json"
    write_json(design_path, design)
    print(f"Generated {len(points)} mono-electron points: {design_path}")


def verify_design(design: dict[str, Any], design_path: Path) -> None:
    if design.get("schema_version") != SCHEMA_VERSION:
        raise StudyError(f"unsupported design schema in {design_path}")
    geometry_assertion = assert_global_geometry()
    if design.get("fixed_geometry", {}).get("placement_assertion") != geometry_assertion:
        raise StudyError("design global-placement assertion differs from placed geometry")
    r_eff = validate_r_eff(float(design.get("r_eff_flat_wet_dry", math.nan)))
    gdls_attenuation_scale = validate_gdls_attenuation_scale(
        float(design.get("gdls_attenuation_scale", math.nan))
    )
    gdls_force_full_record_override = design.get(
        "gdls_force_full_record_override"
    )
    if not isinstance(gdls_force_full_record_override, bool):
        raise StudyError("design GdLS full-record force flag is not boolean")
    expected_base_parameters = base_optical_parameters(
        r_eff,
        gdls_attenuation_scale,
        gdls_force_full_record_override,
    )
    expected_gdls_override_loaded = needs_gdls_full_record_override(
        expected_base_parameters
    )
    if not (
        design.get("gdls_attenuation_definition")
        == "multiplicative scale applied to the complete spectral "
        "OPTICS[GdLS_RENE].ABSLENGTH curve"
        and design.get("gdls_full_record_override_loaded")
        is expected_gdls_override_loaded
    ):
        raise StudyError("design GdLS attenuation/override contract differs")
    if design.get("pmt_efficiency_corr_id0_id1") != list(PMT_EFFICIENCY_CORR):
        raise StudyError("design PMT efficiency corrections differ from the fixed values")
    if design.get("pmt_efficiency_corr_contract") != pmt_efficiency_corr_contract():
        raise StudyError("design PMT correction convention differs from GM-normalized values")
    recorded_inputs = design.get("input_sha256")
    if not isinstance(recorded_inputs, dict):
        raise StudyError("design has no input_sha256 object")
    expected_inputs = design_input_paths()
    normalized = {Path(path).resolve(): value for path, value in recorded_inputs.items()}
    if set(normalized) != set(expected_inputs):
        raise StudyError("design input lock set differs from current study inputs")
    for path in expected_inputs:
        if not path.is_file() or normalized[path] != sha256(path):
            raise StudyError(f"design input changed: {path}")

    points = design.get("points")
    if not isinstance(points, list) or len(points) != 9:
        raise StudyError("design must contain exactly nine points")
    expected_pairs = {(x, energy) for x in POSITIONS_MM for energy in ENERGIES_KEV}
    curves = optics.load_base_curves()
    gdls_base_record = optics.find_record(
        optics.OPTICS_PATH.read_text(encoding="utf-8"), "OPTICS", "GdLS_RENE"
    )
    observed_pairs: set[tuple[float, float]] = set()
    identifiers: set[str] = set()
    for point in points:
        if not isinstance(point, dict) or not isinstance(point.get("id"), str):
            raise StudyError("design contains a malformed point")
        if point["id"] in identifiers:
            raise StudyError(f"duplicate point id: {point['id']}")
        identifiers.add(point["id"])
        vertex = point.get("vertex_global_mm")
        if not isinstance(vertex, list) or len(vertex) != 3:
            raise StudyError(f"malformed vertex for {point['id']}")
        if not (
            float(vertex[1]) == 0.0
            and abs(float(vertex[2]) - VERTEX_GLOBAL_Z_MM) < 1e-10
            and -500.0 < float(vertex[0]) < 500.0
            and LIQUID_GLOBAL_Z_BOUNDS_MM[0] < float(vertex[2])
            < LIQUID_GLOBAL_Z_BOUNDS_MM[1]
        ):
            raise StudyError(f"vertex is not at the asserted global liquid center: {point['id']}")
        x_mm = float(vertex[0])
        energy_kev = float(point["kinetic_energy_kev"])
        observed_pairs.add((x_mm, energy_kev))
        parameters = point.get("optical_parameters", {})
        gdls_override_raw = point.get("gdls_override")
        gdls_override_path = (
            Path(gdls_override_raw).resolve()
            if isinstance(gdls_override_raw, str)
            else None
        )
        if not (
            point.get("particle") == PARTICLE
            and point.get("direction") == "isotropic_4pi_gun2_zero_momentum_vector"
            and float(point.get("r_eff_flat_wet_dry", math.nan)) == r_eff
            and float(point.get("gdls_attenuation_scale", math.nan))
            == gdls_attenuation_scale
            and point.get("gdls_force_full_record_override")
            is gdls_force_full_record_override
            and point.get("gdls_full_record_override_loaded")
            is expected_gdls_override_loaded
            and point.get("pmt_efficiency_corr_id0_id1") == list(PMT_EFFICIENCY_CORR)
            and point.get("pmt_efficiency_corr_contract")
            == pmt_efficiency_corr_contract()
            and float(parameters.get("ptfe_wet_flat_reflectivity", math.nan)) == r_eff
            and float(parameters.get("ptfe_dry_flat_reflectivity", math.nan)) == r_eff
            and float(parameters.get("pmt0_efficiency_corr", math.nan))
            == PMT_EFFICIENCY_CORR[0]
            and float(parameters.get("pmt1_efficiency_corr", math.nan))
            == PMT_EFFICIENCY_CORR[1]
            and float(parameters.get("gdls_attenuation_scale", math.nan))
            == gdls_attenuation_scale
            and parameters.get("gdls_force_full_record_override")
            is gdls_force_full_record_override
            and float(parameters.get("source_x_mm", math.nan)) == x_mm
        ):
            raise StudyError(f"point physics parameters differ from the fixed contract: {point['id']}")
        if expected_gdls_override_loaded != (gdls_override_path is not None):
            raise StudyError(f"point GdLS override presence differs: {point['id']}")
        if gdls_override_path is not None:
            expected_override = optics.build_gdls_override(
                gdls_base_record, parameters, curves
            )
            if gdls_override_path.read_text(encoding="utf-8") != expected_override:
                raise StudyError(
                    f"point GdLS full-record override semantics differ: {point['id']}"
                )
        locks = point.get("artifact_sha256")
        if not isinstance(locks, dict):
            raise StudyError(f"point lacks artifact hashes: {point['id']}")
        normalized_locks = {Path(path).resolve(): value for path, value in locks.items()}
        expected_artifacts = artifact_paths(point)
        if set(normalized_locks) != set(expected_artifacts):
            raise StudyError(f"artifact lock set mismatch: {point['id']}")
        for path in expected_artifacts:
            if not path.is_file() or normalized_locks[path] != sha256(path):
                raise StudyError(f"generated artifact changed: {path}")
        macro_path = Path(point["macro"]).resolve()
        expected_macro = mono_macro(Path(point["initializer"]), x_mm, energy_kev)
        if macro_path.read_text(encoding="utf-8") != expected_macro:
            raise StudyError(f"generator macro semantics differ from the fixed contract: {point['id']}")
    if observed_pairs != expected_pairs:
        raise StudyError("design energy/position Cartesian product is incomplete")


def select_points(design: dict[str, Any], identifiers: list[str] | None) -> list[dict[str, Any]]:
    points = design["points"]
    if not identifiers:
        return points
    requested = set(identifiers)
    selected = [point for point in points if point["id"] in requested]
    missing = requested - {point["id"] for point in selected}
    if missing:
        raise StudyError(f"unknown point(s): {', '.join(sorted(missing))}")
    return selected


def resolve_manifest_path(raw: str) -> Path:
    path = Path(raw)
    return path if path.is_absolute() else PROJECT_ROOT / path


def declared_runtime_inputs(spec: dict[str, Any], design_path: Path) -> list[Path]:
    paths = [
        Path(spec["initializer"]).resolve(),
        Path(spec["parameters_file"]).resolve(),
        optics.SURFACES_PATH.resolve(),
        design_path.resolve(),
        Path(__file__).resolve(),
        ANALYZER_PATH.resolve(),
        Path(optics.__file__).resolve(),
        *(path.resolve() for path in optics.MD_DB_DIR.rglob("*") if path.is_file()),
    ]
    if spec.get("gdls_override"):
        paths.append(Path(spec["gdls_override"]).resolve())
    return sorted(set(paths))


def validate_run_artifacts(spec: dict[str, Any], design_path: Path) -> tuple[bool, str]:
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
        return False, "RAT request differs from the run specification"
    root_hash = sha256(output)
    if manifest.get("assets", {}).get("output", {}).get("sha256") != root_hash:
        return False, "ROOT SHA differs from the RAT manifest"
    if manifest.get("validation", {}).get("ok") is not True:
        return False, "RAT manifest embeds failed validation"
    if manifest.get("diagnostics", {}).get("fatal_log_patterns"):
        return False, "RAT manifest records fatal worker log patterns"
    workers = manifest.get("workers")
    if not isinstance(workers, list) or len(workers) != int(spec["jobs"]):
        return False, "RAT manifest worker count differs from the run specification"
    expected_worker_seeds = list(
        range(int(spec["seed"]), int(spec["seed"]) + int(spec["jobs"]))
    )
    try:
        observed_worker_seeds = sorted(int(worker["seed"]) for worker in workers)
        observed_worker_indices = sorted(int(worker["index"]) for worker in workers)
        worker_event_sum = sum(int(worker["events"]) for worker in workers)
    except (KeyError, TypeError, ValueError):
        return False, "RAT manifest contains malformed worker records"
    if not (
        observed_worker_seeds == expected_worker_seeds
        and observed_worker_indices == list(range(int(spec["jobs"])))
        and worker_event_sum == events
    ):
        return False, "RAT worker seeds, indices, or event sum differ from the request"
    macro_record = manifest.get("inputs", {}).get("user_macro", {})
    macro = Path(spec["macro"]).resolve()
    if macro_record.get("sha256") != sha256(macro):
        return False, "mono-electron macro hash mismatch"
    declared: dict[Path, str] = {}
    for entry in manifest.get("inputs", {}).get("declared", []):
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            declared[resolve_manifest_path(entry["path"]).resolve()] = entry.get("sha256", "")
    for path in declared_runtime_inputs(spec, design_path):
        if declared.get(path) != sha256(path):
            return False, f"declared runtime input missing or changed: {path}"
    return True, "ok"


def command_run(arguments: argparse.Namespace) -> None:
    design_path = arguments.design.expanduser().resolve()
    design = load_json(design_path)
    verify_design(design, design_path)
    if arguments.events <= 0 or arguments.jobs <= 0 or arguments.seed <= 0:
        raise StudyError("events, jobs, and seed must be positive")
    if not arguments.dry_run and arguments.events < MIN_PRODUCTION_EVENTS_PER_POINT:
        raise StudyError(
            "production mono-e runs require at least "
            f"{MIN_PRODUCTION_EVENTS_PER_POINT} events per point; smaller counts are "
            "allowed only with --dry-run"
        )
    jobs = min(arguments.jobs, arguments.events)
    if jobs > 100_000:
        raise StudyError("jobs cannot exceed the 100000-seed spacing between points")
    output_dir = arguments.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    specs: list[dict[str, Any]] = []
    for point in select_points(design, arguments.point):
        seed = arguments.seed + int(point["index"]) * 100_000
        if seed + jobs - 1 > 2_147_483_646:
            raise StudyError("seed range exceeds RAT's supported 32-bit range")
        output = output_dir / point["id"] / "mono_e.root"
        specs.append(
            {
                "point": point["id"],
                "point_index": point["index"],
                "kinetic_energy_kev": point["kinetic_energy_kev"],
                "vertex_global_mm": point["vertex_global_mm"],
                "events": arguments.events,
                "jobs": jobs,
                "seed": seed,
                "seed_last_worker": seed + jobs - 1,
                "macro": point["macro"],
                "initializer": point["initializer"],
                "parameters_file": point["parameters_file"],
                "gdls_override": point.get("gdls_override"),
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
    if len({spec["seed"] for spec in specs}) != len(specs):
        raise StudyError("run seed allocation is not unique")
    ordered_ranges = sorted((spec["seed"], spec["seed_last_worker"]) for spec in specs)
    if any(left[1] >= right[0] for left, right in zip(ordered_ranges, ordered_ranges[1:])):
        raise StudyError("worker seed ranges overlap between mono-electron points")
    manifest_path = output_dir / "run_manifest.json"
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "study": "fixed_position_mono_e_energy_resolution",
        "design": str(design_path),
        "design_sha256": sha256(design_path),
        "events_per_point": arguments.events,
        "jobs_per_run": jobs,
        "base_seed": arguments.seed,
        "r_eff_flat_wet_dry": design["r_eff_flat_wet_dry"],
        "gdls_attenuation_scale": design["gdls_attenuation_scale"],
        "gdls_force_full_record_override": design[
            "gdls_force_full_record_override"
        ],
        "gdls_full_record_override_loaded": design[
            "gdls_full_record_override_loaded"
        ],
        "runs": specs,
    }
    write_json(manifest_path, manifest)

    for spec in specs:
        output = Path(spec["output"])
        existing_valid, reason = validate_run_artifacts(spec, design_path)
        artifacts = [
            output,
            output.with_suffix(".validation.json"),
            output.with_suffix(".manifest.json"),
        ]
        if existing_valid and not arguments.force:
            spec["status"] = "skipped_complete"
            write_json(manifest_path, manifest)
            print(f"SKIP complete: {spec['point']}")
            continue
        if any(path.exists() for path in artifacts) and not arguments.force:
            raise StudyError(
                f"existing output is not safely reusable ({reason}); use --force: {output}"
            )
        command = [
            str(SIMULATION_DIR / "run.sh"),
            "--macro",
            spec["macro"],
            "--events",
            str(spec["events"]),
            "--jobs",
            str(spec["jobs"]),
            "--seed",
            str(spec["seed"]),
            "--output",
            spec["output"],
            "--validation",
            "outntuple",
        ]
        for path in declared_runtime_inputs(spec, design_path):
            command.extend(["--input", str(path)])
        if arguments.force:
            command.append("--force")
        print("RUN", spec["point"], "seed", spec["seed"])
        if arguments.dry_run:
            print(" ".join(command))
            spec["status"] = "dry_run"
        else:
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


def compile_analyzer() -> Path:
    if not ANALYZER_PATH.is_file():
        raise StudyError(f"missing analyzer source: {ANALYZER_PATH}")
    root_config = shutil.which("root-config")
    compiler = shutil.which(os.environ.get("CXX", "g++"))
    if not root_config or not compiler:
        raise StudyError("root-config/g++ unavailable; source simulation/env.sh")
    tag = sha256(ANALYZER_PATH)[:16]
    binary = Path(tempfile.gettempdir()) / f"md_mono_e_response_{tag}"
    if binary.is_file():
        return binary
    cflags = subprocess.check_output([root_config, "--cflags"], text=True).split()
    libs = subprocess.check_output([root_config, "--libs"], text=True).split()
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
        *libs,
    ]
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    return binary


def verified_complete_specs(
    design: dict[str, Any], design_path: Path, output_dir: Path
) -> list[dict[str, Any]]:
    run_manifest_path = output_dir / "run_manifest.json"
    run_manifest = load_json(run_manifest_path)
    if run_manifest.get("schema_version") != SCHEMA_VERSION:
        raise StudyError("unsupported run manifest schema")
    if Path(run_manifest.get("design", "")).resolve() != design_path:
        raise StudyError("run manifest points to a different design")
    if run_manifest.get("design_sha256") != sha256(design_path):
        raise StudyError("run manifest design SHA mismatch")
    if not (
        float(run_manifest.get("r_eff_flat_wet_dry", math.nan))
        == float(design["r_eff_flat_wet_dry"])
        and float(run_manifest.get("gdls_attenuation_scale", math.nan))
        == float(design["gdls_attenuation_scale"])
        and run_manifest.get("gdls_force_full_record_override")
        is design["gdls_force_full_record_override"]
        and run_manifest.get("gdls_full_record_override_loaded")
        is design["gdls_full_record_override_loaded"]
    ):
        raise StudyError("run manifest optical point differs from locked design")
    indexed = {spec.get("point"): spec for spec in run_manifest.get("runs", [])}
    expected_ids = {point["id"] for point in design["points"]}
    if set(indexed) != expected_ids:
        raise StudyError("analysis requires all nine design points in the run manifest")
    seed_ranges = sorted(
        (int(spec.get("seed", -1)), int(spec.get("seed_last_worker", -1)))
        for spec in indexed.values()
    )
    if any(
        low <= 0 or high < low for low, high in seed_ranges
    ) or any(left[1] >= right[0] for left, right in zip(seed_ranges, seed_ranges[1:])):
        raise StudyError("run manifest contains invalid or overlapping worker seed ranges")
    specs: list[dict[str, Any]] = []
    for point in design["points"]:
        spec = indexed[point["id"]]
        if spec.get("status") not in {"complete", "skipped_complete"}:
            raise StudyError(f"run is incomplete: {point['id']}")
        events = spec.get("events")
        if not isinstance(events, int) or events < MIN_PRODUCTION_EVENTS_PER_POINT:
            raise StudyError(
                f"analysis requires at least {MIN_PRODUCTION_EVENTS_PER_POINT} events "
                f"for every point: {point['id']}"
            )
        expected_output = output_dir / point["id"] / "mono_e.root"
        if not (
            Path(spec.get("macro", "")).resolve() == Path(point["macro"]).resolve()
            and Path(spec.get("initializer", "")).resolve()
            == Path(point["initializer"]).resolve()
            and Path(spec.get("parameters_file", "")).resolve()
            == Path(point["parameters_file"]).resolve()
            and (
                Path(spec["gdls_override"]).resolve()
                if spec.get("gdls_override")
                else None
            )
            == (
                Path(point["gdls_override"]).resolve()
                if point.get("gdls_override")
                else None
            )
            and float(spec.get("gdls_attenuation_scale", math.nan))
            == float(point["gdls_attenuation_scale"])
            and spec.get("gdls_force_full_record_override")
            is point["gdls_force_full_record_override"]
            and spec.get("gdls_full_record_override_loaded")
            is point["gdls_full_record_override_loaded"]
            and Path(spec.get("output", "")).resolve() == expected_output.resolve()
            and float(spec.get("kinetic_energy_kev", math.nan))
            == float(point["kinetic_energy_kev"])
            and spec.get("vertex_global_mm") == point["vertex_global_mm"]
        ):
            raise StudyError(f"run specification differs from locked point: {point['id']}")
        valid, reason = validate_run_artifacts(spec, design_path)
        if not valid:
            raise StudyError(f"run provenance failed for {point['id']}: {reason}")
        specs.append(spec)
    return specs


def read_fitted_a_draws(path: Path | None) -> list[float]:
    if path is None:
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise StudyError(f"cannot read fitted-a draws file {path}: {error}") from error
    draws: list[float] = []
    for line_number, raw in enumerate(lines, start=1):
        token = raw.split("#", 1)[0].strip()
        if not token:
            continue
        if len(token.split()) != 1:
            raise StudyError(
                f"fitted-a draws must be one numeric value per line (line {line_number})"
            )
        try:
            value = float(token)
        except ValueError as error:
            raise StudyError(f"invalid fitted-a draw on line {line_number}") from error
        if not math.isfinite(value) or value < 0.0:
            raise StudyError(f"invalid fitted-a draw on line {line_number}")
        draws.append(value)
    if len(draws) < 500:
        raise StudyError("fitted-a draws file must contain at least 500 draws")
    return draws


def invoke_analyzer(
    *,
    binary: Path,
    design: dict[str, Any],
    design_path: Path,
    output_dir: Path,
    fitted_a: float,
    bootstrap_replicates: int,
    bootstrap_seed: int,
    fitted_a_draws_path: Path | None,
    temporary: Path,
    label: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    specs = verified_complete_specs(design, design_path, output_dir)
    point_by_id = {point["id"]: point for point in design["points"]}
    specs_path = temporary / f"inputs_{label}.tsv"
    raw_output = temporary / f"raw_metrics_{label}.json"
    lines = ["# energy_kev\tx_mm\troot_path"]
    for spec in specs:
        point = point_by_id[spec["point"]]
        root_path = Path(spec["output"]).resolve()
        if "\t" in str(root_path):
            raise StudyError("ROOT path contains a tab and cannot be serialized")
        lines.append(
            f"{compact_number(float(point['kinetic_energy_kev']))}\t"
            f"{compact_number(float(point['vertex_global_mm'][0]))}\t{root_path}"
        )
    write_text(specs_path, "\n".join(lines) + "\n")
    command = [
        str(binary),
        "--output",
        str(raw_output),
        "--fitted-a",
        compact_number(fitted_a),
        "--specs",
        str(specs_path),
        "--bootstrap-replicates",
        str(bootstrap_replicates),
        "--bootstrap-seed",
        str(bootstrap_seed),
    ]
    if fitted_a_draws_path is not None:
        command.extend(["--fitted-a-draws", str(fitted_a_draws_path)])
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    payload = load_json(raw_output)

    rows = payload.get("rows")
    if not math.isclose(float(payload.get("fitted_a", math.nan)), fitted_a, abs_tol=1e-12):
        raise StudyError("analyzer fitted-a value differs from the requested value")
    if not isinstance(rows, list) or len(rows) != 9:
        raise StudyError("analyzer did not return nine response rows")
    expected_events = {str(Path(spec["output"]).resolve()): int(spec["events"]) for spec in specs}
    for row in rows:
        path = row.get("input_root")
        if path not in expected_events or row.get("generated_entries") != expected_events[path]:
            raise StudyError(f"analyzer entry-count mismatch: {path}")
        qa = row.get("qa", {})
        if any(qa.get(name) != 0 for name in (
            "negative_mcpecount_entries",
            "malformed_pmt_vector_entries",
            "pmt_sum_mismatch_entries",
            "unknown_pmt_id_occurrences",
        )):
            raise StudyError(f"analyzer PMT-vector QA failed: {path}")
    if not isinstance(payload.get("x_dependent_energy_resolutions"), list) or len(
        payload["x_dependent_energy_resolutions"]
    ) != 3:
        raise StudyError("analyzer did not return three x-dependent energy resolutions")
    bootstrap = payload.get("bootstrap", {})
    conditional_convergence = float(
        bootstrap.get("conditional_on_point_fitted_a", {}).get(
            "convergence_fraction", math.nan
        )
    )
    if not (
        bootstrap.get("requested_replicates") == bootstrap_replicates
        and bootstrap.get("seed") == bootstrap_seed
        and math.isfinite(conditional_convergence)
        and 0.0 <= conditional_convergence <= 1.0
    ):
        raise StudyError("analyzer returned malformed event-bootstrap metadata")
    joint = bootstrap.get("mc_and_fitted_a_conditional_on_selected_r_eff", {})
    if fitted_a_draws_path is not None and not (
        joint.get("enabled") is True
        and int(joint.get("a_draw_count", -1)) >= 500
        and math.isfinite(float(joint.get("convergence_fraction", math.nan)))
    ):
        raise StudyError("analyzer did not propagate the supplied fitted-a draws")
    return payload, specs


def x_energy_resolution_records(payload: dict[str, Any]) -> dict[float, dict[str, float]]:
    result: dict[float, dict[str, float]] = {}
    for record in payload.get("x_dependent_energy_resolutions", []):
        x_mm = float(record.get("x_mm", math.nan))
        nominal = float(
            record.get("total_with_fitted_a", {}).get(
                "sigma_E_over_E_rms_at_477p334kev", math.nan
            )
        )
        standard_error = float(
            record.get("mc_stat_bootstrap_conditional_on_fitted_a", {})
            .get("total_with_fitted_a", {})
            .get("sigma_E_over_E_rms_at_477p334kev", {})
            .get("bootstrap_standard_error", math.nan)
        )
        if not (
            x_mm in POSITIONS_MM
            and math.isfinite(nominal)
            and nominal > 0.0
            and math.isfinite(standard_error)
            and standard_error >= 0.0
        ):
            raise StudyError("malformed x-dependent energy-resolution bootstrap result")
        result[x_mm] = {"nominal": nominal, "mc_stat_standard_error": standard_error}
    if set(result) != set(POSITIONS_MM):
        raise StudyError("x-dependent energy-resolution positions are incomplete")
    return result


def assert_independent_seed_ranges(
    named_specs: Sequence[tuple[str, Sequence[dict[str, Any]]]],
) -> None:
    ranges: list[tuple[int, int, str, str]] = []
    roots: dict[Path, tuple[str, str]] = {}
    for label, specs in named_specs:
        for spec in specs:
            point = str(spec["point"])
            ranges.append(
                (int(spec["seed"]), int(spec["seed_last_worker"]), label, point)
            )
            root = Path(spec["output"]).resolve()
            if root in roots:
                prior = roots[root]
                raise StudyError(
                    f"seed replicate reuses ROOT input {root} ({prior} and {(label, point)})"
                )
            roots[root] = (label, point)
    ranges.sort()
    for left, right in zip(ranges, ranges[1:]):
        if left[1] >= right[0]:
            raise StudyError(
                "primary/replicate RAT worker seed ranges overlap: "
                f"{left[2]}:{left[3]} and {right[2]}:{right[3]}"
            )


def seed_replicate_closure(
    primary_payload: dict[str, Any],
    replicate_payloads: Sequence[tuple[Path, dict[str, Any]]],
) -> dict[str, Any]:
    if not replicate_payloads:
        return {
            "evaluated": False,
            "pass": None,
            "criterion": (
                "for each x and independent seed replicate, absolute relative difference "
                "must be <= max(1%, 2*combined conditional-MC bootstrap SE / primary)"
            ),
            "reason": "no --replicate-output-dir was supplied",
            "comparisons": [],
        }
    primary = x_energy_resolution_records(primary_payload)
    comparisons: list[dict[str, Any]] = []
    for output_dir, payload in replicate_payloads:
        replicate = x_energy_resolution_records(payload)
        for x_mm in POSITIONS_MM:
            primary_value = primary[x_mm]["nominal"]
            replicate_value = replicate[x_mm]["nominal"]
            difference = abs(replicate_value - primary_value)
            combined_mc_se = math.hypot(
                primary[x_mm]["mc_stat_standard_error"],
                replicate[x_mm]["mc_stat_standard_error"],
            )
            relative_difference = difference / primary_value
            relative_tolerance = max(0.01, 2.0 * combined_mc_se / primary_value)
            comparisons.append(
                {
                    "replicate_output_dir": str(output_dir),
                    "x_mm": x_mm,
                    "primary_sigma_E_over_E_rms": primary_value,
                    "replicate_sigma_E_over_E_rms": replicate_value,
                    "absolute_relative_difference": relative_difference,
                    "combined_conditional_mc_standard_error": combined_mc_se,
                    "allowed_relative_difference": relative_tolerance,
                    "pass": relative_difference <= relative_tolerance,
                }
            )
    return {
        "evaluated": True,
        "pass": all(record["pass"] for record in comparisons),
        "criterion": (
            "for each x and independent seed replicate, absolute relative difference "
            "must be <= max(1%, 2*combined conditional-MC bootstrap SE / primary)"
        ),
        "comparisons": comparisons,
    }


def command_analyze(arguments: argparse.Namespace) -> None:
    fitted_a = float(arguments.fitted_a)
    if not math.isfinite(fitted_a) or fitted_a < 0.0:
        raise StudyError("fitted-a must be a finite non-negative number")
    if arguments.bootstrap_replicates < 500:
        raise StudyError("event bootstrap requires at least 500 replicates")
    if not 0 <= arguments.bootstrap_seed <= 18_446_744_073_709_551_615:
        raise StudyError("bootstrap seed is outside the unsigned 64-bit range")
    design_path = arguments.design.expanduser().resolve()
    design = load_json(design_path)
    verify_design(design, design_path)
    output_dir = arguments.output_dir.expanduser().resolve()
    replicate_output_dirs = [
        path.expanduser().resolve() for path in arguments.replicate_output_dir
    ]
    if output_dir in replicate_output_dirs or len(set(replicate_output_dirs)) != len(
        replicate_output_dirs
    ):
        raise StudyError("primary and replicate output directories must be unique")
    fitted_a_draws_path = (
        arguments.fitted_a_draws.expanduser().resolve()
        if arguments.fitted_a_draws is not None
        else None
    )
    fitted_a_draws = read_fitted_a_draws(fitted_a_draws_path)
    binary = compile_analyzer()

    with tempfile.TemporaryDirectory(prefix="md_mono_e_analysis_") as temporary_raw:
        temporary = Path(temporary_raw)
        payload, specs = invoke_analyzer(
            binary=binary,
            design=design,
            design_path=design_path,
            output_dir=output_dir,
            fitted_a=fitted_a,
            bootstrap_replicates=arguments.bootstrap_replicates,
            bootstrap_seed=arguments.bootstrap_seed,
            fitted_a_draws_path=fitted_a_draws_path,
            temporary=temporary,
            label="primary",
        )
        replicate_results: list[tuple[Path, dict[str, Any], list[dict[str, Any]]]] = []
        for index, replicate_dir in enumerate(replicate_output_dirs, start=1):
            replicate_seed = arguments.bootstrap_seed + index
            if replicate_seed > 18_446_744_073_709_551_615:
                raise StudyError("replicate bootstrap seed exceeds unsigned 64-bit range")
            replicate_payload, replicate_specs = invoke_analyzer(
                binary=binary,
                design=design,
                design_path=design_path,
                output_dir=replicate_dir,
                fitted_a=fitted_a,
                bootstrap_replicates=arguments.bootstrap_replicates,
                bootstrap_seed=replicate_seed,
                fitted_a_draws_path=fitted_a_draws_path,
                temporary=temporary,
                label=f"replicate_{index}",
            )
            replicate_results.append((replicate_dir, replicate_payload, replicate_specs))

    assert_independent_seed_ranges(
        [("primary", specs)]
        + [
            (f"replicate_{index}", replicate_specs)
            for index, (_, _, replicate_specs) in enumerate(replicate_results, start=1)
        ]
    )
    closure = seed_replicate_closure(
        payload,
        [(directory, result) for directory, result, _ in replicate_results],
    )
    replicate_preseed_pass = all(
        result.get("quality_gates_before_seed_closure", {}).get("pass") is True
        for _, result, _ in replicate_results
    )
    final_gate_pass = bool(
        payload.get("quality_gates_before_seed_closure", {}).get("pass") is True
        and replicate_preseed_pass
        and closure["evaluated"]
        and closure["pass"]
    )

    payload.update(
        {
            "schema_version": SCHEMA_VERSION,
            "study": "fixed_position_mono_e_energy_resolution",
            "r_eff_flat_wet_dry": float(design["r_eff_flat_wet_dry"]),
            "gdls_attenuation_scale": float(design["gdls_attenuation_scale"]),
            "gdls_attenuation_definition": design["gdls_attenuation_definition"],
            "gdls_force_full_record_override": design[
                "gdls_force_full_record_override"
            ],
            "gdls_full_record_override_loaded": design[
                "gdls_full_record_override_loaded"
            ],
            "pmt_efficiency_corr_id0_id1": list(PMT_EFFICIENCY_CORR),
            "pmt_efficiency_corr_contract": pmt_efficiency_corr_contract(),
            "fitted_a_definition": "sigma_additional_NPE = fitted_a * sqrt(integer_NPE)",
            "resolution_definition": (
                "sigma_E/E at 477.334 keV = conditional response width / "
                "(0.477334 MeV * local d<q>/dE from 452.334 and 502.334 keV)"
            ),
            "resolution_scope": (
                "energy resolution at three fixed x positions; no position estimator is "
                "constructed, so this is not reconstructed position resolution"
            ),
            "uncertainty_mode": {
                "mc_stat": (
                    f"{arguments.bootstrap_replicates} independent-event bootstrap "
                    "replicates per nine-sample analysis"
                ),
                "fitted_a": (
                    "propagated jointly with mono-e MC statistics from raw fitted-a "
                    "bootstrap draws, conditional on selected R_eff"
                    if fitted_a_draws_path is not None
                    else "conditional on the supplied point fitted-a; no fitted-a uncertainty"
                ),
                "r_eff": (
                    "conditional on the selected flat wet=dry R_eff; R_eff selection "
                    "uncertainty is excluded and requires adjacent-R mono-e runs or a "
                    "separate systematic"
                ),
                "gdls_attenuation_scale": (
                    "conditional on the selected multiplicative scale applied to the "
                    "complete spectral GdLS absorption-length curve; attenuation-scale "
                    "selection uncertainty is excluded"
                ),
            },
            "seed_replicate_closure": closure,
            "final_quality_gate": {
                "requires_primary_and_replicate_preseed_gates": True,
                "requires_independent_seed_closure": True,
                "pass": final_gate_pass,
            },
            "replicate_analyses": [
                {
                    "output_dir": str(directory),
                    "run_manifest": str((directory / "run_manifest.json").resolve()),
                    "run_manifest_sha256": sha256(directory / "run_manifest.json"),
                    "bootstrap_seed": result.get("bootstrap", {}).get("seed"),
                    "quality_gates_before_seed_closure": result.get(
                        "quality_gates_before_seed_closure"
                    ),
                    "x_dependent_energy_resolutions": result.get(
                        "x_dependent_energy_resolutions"
                    ),
                }
                for directory, result, _ in replicate_results
            ],
            "provenance": {
                "design": str(design_path),
                "design_sha256": sha256(design_path),
                "run_manifest": str((output_dir / "run_manifest.json").resolve()),
                "run_manifest_sha256": sha256(output_dir / "run_manifest.json"),
                "driver": str(Path(__file__).resolve()),
                "driver_sha256": sha256(Path(__file__).resolve()),
                "analyzer": str(ANALYZER_PATH.resolve()),
                "analyzer_sha256": sha256(ANALYZER_PATH),
                "fitted_a_draws": (
                    {
                        "path": str(fitted_a_draws_path),
                        "sha256": sha256(fitted_a_draws_path),
                        "draw_count": len(fitted_a_draws),
                    }
                    if fitted_a_draws_path is not None
                    else None
                ),
                "root_inputs": [
                    {
                        "path": str(Path(spec["output"]).resolve()),
                        "sha256": sha256(Path(spec["output"])),
                        "rat_manifest_sha256": sha256(
                            Path(spec["output"]).with_suffix(".manifest.json")
                        ),
                        "validation_sha256": sha256(
                            Path(spec["output"]).with_suffix(".validation.json")
                        ),
                    }
                    for spec in specs
                ],
                "replicate_run_manifests": [
                    {
                        "path": str((directory / "run_manifest.json").resolve()),
                        "sha256": sha256(directory / "run_manifest.json"),
                    }
                    for directory, _, _ in replicate_results
                ],
            },
        }
    )
    summary_path = output_dir / "mono_e_resolution_summary.json"
    write_json(summary_path, payload)
    analysis_manifest = {
        "schema_version": SCHEMA_VERSION,
        "study": "fixed_position_mono_e_energy_resolution_analysis",
        "summary": str(summary_path.resolve()),
        "summary_sha256": sha256(summary_path),
        "design_sha256": sha256(design_path),
        "r_eff_flat_wet_dry": float(design["r_eff_flat_wet_dry"]),
        "gdls_attenuation_scale": float(design["gdls_attenuation_scale"]),
        "gdls_full_record_override_loaded": design[
            "gdls_full_record_override_loaded"
        ],
        "run_manifest_sha256": sha256(output_dir / "run_manifest.json"),
        "driver_sha256": sha256(Path(__file__).resolve()),
        "analyzer_sha256": sha256(ANALYZER_PATH),
        "fitted_a_draws_sha256": (
            sha256(fitted_a_draws_path) if fitted_a_draws_path is not None else None
        ),
        "final_quality_gate_pass": final_gate_pass,
    }
    manifest_path = output_dir / "analysis_manifest.json"
    write_json(manifest_path, analysis_manifest)
    print(f"Analysis summary: {summary_path}")
    print(f"Analysis manifest: {manifest_path}")


def command_smoke(arguments: argparse.Namespace) -> None:
    """Exercise design locks, dry-run construction, and analyzer math only."""
    correction = pmt_efficiency_corr_contract()
    if not (
        correction["raw_id0_id1"] == [1.261, 0.946]
        and math.isclose(
            float(correction["raw_geometric_mean"]),
            1.09220236220217,
            rel_tol=0.0,
            abs_tol=5e-15,
        )
        and math.isclose(
            float(correction["relative_ratio_id0_over_id1"]),
            1.261 / 0.946,
            rel_tol=0.0,
            abs_tol=1e-15,
        )
        and correction["normalized_id0_id1"]
        == [1.1545479515879176, 0.8661398590025138]
        and math.isclose(
            float(correction["normalized_geometric_mean"]),
            1.0,
            rel_tol=0.0,
            abs_tol=5e-15,
        )
        and correction["normalization_target_geometric_mean"] == 1.0
        and correction["convention"]
        == "frozen_exact_cs_grid_pair_geometric_mean_one"
    ):
        raise StudyError("GM-normalized PMT correction contract regression failed")
    binary = compile_analyzer()
    with tempfile.TemporaryDirectory(prefix="md_mono_e_smoke_") as temporary_raw:
        temporary = Path(temporary_raw)
        self_test_output = temporary / "analyzer_self_test.json"
        subprocess.run(
            [str(binary), "--self-test-output", str(self_test_output)], check=True
        )
        self_test_payload = load_json(self_test_output)
        if not (
            self_test_payload.get("raw_schema_version") == 2
            and self_test_payload.get("quality_gates_before_seed_closure", {}).get("pass")
            is True
            and len(self_test_payload.get("x_dependent_energy_resolutions", [])) == 3
            and self_test_payload.get("bootstrap", {})
            .get("mc_and_fitted_a_conditional_on_selected_r_eff", {})
            .get("enabled")
            is True
        ):
            raise StudyError("smoke analyzer JSON/gate regression failed")
        generated = temporary / "generated"
        runs = temporary / "runs"
        a_draws_path = temporary / "fitted_a_draws.txt"
        write_text(a_draws_path, "\n".join(["0.4"] * 500) + "\n")
        if len(read_fitted_a_draws(a_draws_path)) != 500:
            raise StudyError("smoke fitted-a draw validation failed")
        invalid_a_draws_path = temporary / "invalid_fitted_a_draws.txt"
        write_text(invalid_a_draws_path, "\n".join(["0.4"] * 499) + "\n")
        try:
            read_fitted_a_draws(invalid_a_draws_path)
        except StudyError:
            pass
        else:
            raise StudyError("smoke failed to enforce 500 fitted-a draws")

        def synthetic_resolution_payload(scale: float) -> dict[str, Any]:
            return {
                "x_dependent_energy_resolutions": [
                    {
                        "x_mm": x_mm,
                        "total_with_fitted_a": {
                            "sigma_E_over_E_rms_at_477p334kev": 0.1 * scale
                        },
                        "mc_stat_bootstrap_conditional_on_fitted_a": {
                            "total_with_fitted_a": {
                                "sigma_E_over_E_rms_at_477p334kev": {
                                    "bootstrap_standard_error": 0.0001
                                }
                            }
                        },
                    }
                    for x_mm in POSITIONS_MM
                ]
            }

        closure_pass = seed_replicate_closure(
            synthetic_resolution_payload(1.0),
            [(temporary / "replicate", synthetic_resolution_payload(1.005))],
        )
        closure_fail = seed_replicate_closure(
            synthetic_resolution_payload(1.0),
            [(temporary / "replicate", synthetic_resolution_payload(1.02))],
        )
        if closure_pass["pass"] is not True or closure_fail["pass"] is not False:
            raise StudyError("smoke seed-replicate closure regression failed")
        command_design(
            SimpleNamespace(
                r_eff=0.56,
                gdls_attenuation_scale=2.0,
                gdls_force_full_record_override=False,
                output_dir=generated,
            )
        )
        design_path = generated / "design.json"
        design = load_json(design_path)
        verify_design(design, design_path)
        if not (
            design.get("schema_version") == SCHEMA_VERSION
            and float(design.get("r_eff_flat_wet_dry", math.nan)) == 0.56
            and float(design.get("gdls_attenuation_scale", math.nan)) == 2.0
            and design.get("gdls_force_full_record_override") is False
            and design.get("gdls_full_record_override_loaded") is True
            and all(point.get("gdls_override") for point in design["points"])
            and all(
                point.get("derived_optics", {}).get(
                    "gdls_full_record_override_loaded"
                )
                is True
                for point in design["points"]
            )
        ):
            raise StudyError(
                "smoke conditional R=0.56/Lscale=2 full-record override regression failed"
            )
        center_point = next(
            point
            for point in design["points"]
            if point["vertex_global_mm"][0] == 0.0
            and point["kinetic_energy_kev"] == ENERGIES_KEV[1]
        )
        center_macro = Path(center_point["macro"])
        expected_position = f"/generator/pos/set 0 0.0 {compact_number(VERTEX_GLOBAL_Z_MM)}"
        if expected_position not in center_macro.read_text(encoding="utf-8"):
            raise StudyError("smoke macro does not use the asserted global liquid center")
        original_macro = center_macro.read_text(encoding="utf-8")
        write_text(center_macro, original_macro + "# intentional smoke tamper\n")
        try:
            verify_design(design, design_path)
        except StudyError:
            pass
        else:
            raise StudyError("smoke failed to reject a modified generated macro")
        finally:
            write_text(center_macro, original_macro)
        verify_design(design, design_path)
        command_run(
            SimpleNamespace(
                design=design_path,
                output_dir=runs,
                events=9,
                jobs=3,
                seed=26082001,
                point=None,
                force=False,
                dry_run=True,
            )
        )
        manifest = load_json(runs / "run_manifest.json")
        specs = manifest.get("runs", [])
        if len(specs) != 9 or {spec.get("status") for spec in specs} != {"dry_run"}:
            raise StudyError("smoke dry-run manifest is incomplete")
        if len({spec["seed"] for spec in specs}) != 9:
            raise StudyError("smoke detected duplicate seeds")
        if not all(
            float(spec.get("gdls_attenuation_scale", math.nan)) == 2.0
            and spec.get("gdls_force_full_record_override") is False
            and spec.get("gdls_full_record_override_loaded") is True
            and spec.get("gdls_override")
            for spec in specs
        ):
            raise StudyError("smoke run manifest lost the GdLS attenuation contract")
    print(
        "SMOKE PASS: GM-normalized PMT correction contract, global coordinates, "
        "R=0.56/Lscale=2 full-record override lock, tamper rejection, nine dry "
        "runs, unique seeds, >=500 bootstrap/a-draw contract, seed-closure "
        "criterion, analyzer self-test"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Schema-v3 fixed-position mono-electron MD response study"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    design = subparsers.add_parser("design", help="generate and hash-lock nine points")
    design.add_argument("--r-eff", type=float, required=True)
    design.add_argument(
        "--gdls-attenuation-scale",
        type=float,
        required=True,
        help=(
            "required multiplicative scale for the complete spectral GdLS "
            "absorption-length curve"
        ),
    )
    design.add_argument(
        "--gdls-force-full-record-override",
        action="store_true",
        help=(
            "load a generated complete GdLS_RENE record even when the attenuation "
            "scale and light yield otherwise equal the database defaults"
        ),
    )
    design.add_argument("--output-dir", type=Path, required=True)
    design.set_defaults(function=command_design)

    run = subparsers.add_parser("run", help="run an already locked design")
    run.add_argument("--design", type=Path, required=True)
    run.add_argument("--output-dir", type=Path, required=True)
    run.add_argument(
        "--events",
        type=int,
        required=True,
        help=(
            "events per point; production requires >=100000, while smaller values are "
            "accepted only for --dry-run"
        ),
    )
    run.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    run.add_argument("--seed", type=int, default=26082001)
    run.add_argument("--point", action="append")
    run.add_argument("--force", action="store_true")
    run.add_argument("--dry-run", action="store_true")
    run.set_defaults(function=command_run)

    analyze = subparsers.add_parser(
        "analyze", help="calculate intrinsic and fitted-a total response metrics"
    )
    analyze.add_argument("--design", type=Path, required=True)
    analyze.add_argument("--output-dir", type=Path, required=True)
    analyze.add_argument("--fitted-a", type=float, required=True)
    analyze.add_argument(
        "--bootstrap-replicates",
        type=int,
        default=500,
        help="independent event-bootstrap replicates (minimum 500)",
    )
    analyze.add_argument("--bootstrap-seed", type=int, default=26082002)
    analyze.add_argument(
        "--fitted-a-draws",
        type=Path,
        help=(
            "optional one-column raw fitted-a bootstrap draws from the selected fixed "
            "R_eff fit (minimum 500)"
        ),
    )
    analyze.add_argument(
        "--replicate-output-dir",
        type=Path,
        action="append",
        default=[],
        help="independent-seed completed run; repeat for additional closure samples",
    )
    analyze.set_defaults(function=command_analyze)

    smoke = subparsers.add_parser(
        "smoke", help="compile and test without running detector simulation"
    )
    smoke.set_defaults(function=command_smoke)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    try:
        arguments.function(arguments)
    except StudyError as error:
        parser.error(str(error))
    except subprocess.CalledProcessError as error:
        print(f"command failed ({error.returncode}): {error.cmd}", file=sys.stderr)
        return error.returncode or 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
