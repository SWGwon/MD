#!/usr/bin/env python3
"""Generate, run, and summarize isolated MD RAT-PAC optical scans."""

from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Iterable, Sequence


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[2]
SIMULATION_DIR = PROJECT_ROOT / "simulation"
OPTICS_PATH = SIMULATION_DIR / "ratdb" / "MD" / "OPTICS.ratdb"
MD_DB_DIR = SIMULATION_DIR / "ratdb" / "MD"
SURFACES_PATH = SCRIPT_DIR / "scan_surfaces.ratdb"
EXTRACTOR_PATH = SCRIPT_DIR / "extract_metrics.C"
DEFAULT_GRID_PATH = SCRIPT_DIR / "grid_pilot.json"
DEFAULT_DATA_METRICS = (
    PROJECT_ROOT
    / "results"
    / "analysis"
    / "data_mc_optical_gel"
    / "20260819_current_geometry_20000evt"
    / "metrics.json"
)
DESIGN_SCHEMA_VERSION = 2

PARAMETER_DEFAULTS: dict[str, Any] = {
    "ptfe_wet_scale": 1.0,
    "ptfe_dry_scale": 1.0,
    "ptfe_wet_flat_reflectivity": None,
    "ptfe_dry_flat_reflectivity": None,
    "ptfe_wet_coverage": 1.0,
    "ptfe_dry_coverage": 1.0,
    "gdls_attenuation_scale": 1.0,
    "gdls_abs_length_mm": None,
    "gdls_force_full_record_override": False,
    "light_yield_ph_per_mev": 8000.0,
    "pmt_pde_scale": 1.0,
    "pmt0_efficiency_corr": 1.0,
    "pmt1_efficiency_corr": 1.0,
    "rtv_abs_length_mm": None,
    "source_x_mm": 0.0,
}

# RAT-PAC 2.1.3 default stainless_steel surface.  The point manifest records
# these values explicitly, so effective-coverage calculations stay auditable.
STAINLESS_WAVELENGTH_NM = [60.0, 200.0, 300.0, 400.0, 600.0, 800.0]
STAINLESS_REFLECTIVITY = [0.35, 0.35, 0.45, 0.55, 0.65, 0.67]

SOURCE_BODY = {
    "Cs137": """/rat/proc splitevdaq
/rat/proc count
/rat/procset update 100
/rat/proclast outntuple

/generator/clear
/generator/add combo gun2:point:poisson
/generator/pos/set {source_x} 0.0 87.1
/generator/vtx/set gamma 0.0 0.0 0.0 0.0 0.661657 0.661657 0.0 0.0 0.0 1
""",
    "Co60": """/rat/proc splitevdaq
/rat/proc count
/rat/procset update 100
/rat/proclast outntuple

/generator/clear
/generator/add combo decay0:point:poisson
/generator/pos/set {source_x} 0.0 87.1
/generator/vtx/set backg Co60
""",
}


class ScanError(RuntimeError):
    """User-facing scan configuration or execution error."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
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
        raise ScanError(f"file does not exist: {path}") from error
    except json.JSONDecodeError as error:
        raise ScanError(f"invalid JSON in {path}: {error}") from error


def design_input_paths(grid_path: Path) -> list[Path]:
    """Return every file whose content defines a generated scan design."""
    paths = {
        grid_path.resolve(),
        SURFACES_PATH.resolve(),
        EXTRACTOR_PATH.resolve(),
        Path(__file__).resolve(),
        *(
            path.resolve()
            for path in MD_DB_DIR.rglob("*")
            if path.is_file()
        ),
    }
    return sorted(paths)


def point_artifact_paths(point: dict[str, Any]) -> list[Path]:
    """Resolve the generated files that must remain identical to a design."""
    try:
        paths = [
            Path(point["initializer"]).resolve(),
            Path(point["parameters_file"]).resolve(),
            *(
                Path(path).resolve()
                for path in point["source_macros"].values()
            ),
        ]
        if point.get("gdls_override"):
            paths.append(Path(point["gdls_override"]).resolve())
    except (KeyError, TypeError, AttributeError) as error:
        raise ScanError(
            f"malformed generated-artifact paths for point {point.get('id')}"
        ) from error
    if len(paths) != len(set(paths)):
        raise ScanError(f"duplicate generated-artifact path for point {point.get('id')}")
    return sorted(paths)


def verify_design_locks(design: dict[str, Any], design_path: Path) -> str:
    """Verify immutable design inputs/artifacts before running or summarizing."""
    schema_version = design.get("schema_version")
    if schema_version == 1:
        # Pilot and phase-2 were produced before artifact locks were added. Their
        # RAT manifests still lock every actual run input and output. Keep those
        # completed studies readable, but never generate a new unlocked design.
        return "legacy_schema_v1_run_manifest_locked"
    if schema_version != DESIGN_SCHEMA_VERSION:
        raise ScanError(
            f"unsupported design schema_version in {design_path}: {schema_version}"
        )

    try:
        grid_path = Path(design["grid"]).resolve()
        recorded_inputs = design["input_sha256"]
    except (KeyError, TypeError) as error:
        raise ScanError(f"schema-v2 design is missing input locks: {design_path}") from error
    if not isinstance(recorded_inputs, dict):
        raise ScanError(f"schema-v2 design input_sha256 must be an object: {design_path}")
    if design.get("grid_sha256") != sha256(grid_path):
        raise ScanError(f"design grid changed after generation: {grid_path}")

    expected_inputs = design_input_paths(grid_path)
    normalized_recorded: dict[Path, str] = {}
    for raw_path, expected_hash in recorded_inputs.items():
        if not isinstance(raw_path, str) or not isinstance(expected_hash, str):
            raise ScanError("design input_sha256 contains a non-string path/hash")
        normalized_recorded[Path(raw_path).resolve()] = expected_hash
    if set(normalized_recorded) != set(expected_inputs):
        missing = sorted(str(path) for path in set(expected_inputs) - set(normalized_recorded))
        extra = sorted(str(path) for path in set(normalized_recorded) - set(expected_inputs))
        raise ScanError(
            "design input lock set differs from current generator inputs; "
            f"missing={missing}, extra={extra}"
        )
    for path in expected_inputs:
        if not path.is_file() or normalized_recorded[path] != sha256(path):
            raise ScanError(f"design input changed after generation: {path}")

    points = design.get("points")
    if not isinstance(points, list):
        raise ScanError("design manifest has no points array")
    seen_ids: set[str] = set()
    for point in points:
        if not isinstance(point, dict) or not isinstance(point.get("id"), str):
            raise ScanError("schema-v2 design contains a malformed point")
        if point["id"] in seen_ids:
            raise ScanError(f"duplicate point identifier in design: {point['id']}")
        seen_ids.add(point["id"])
        locks = point.get("artifact_sha256")
        if not isinstance(locks, dict):
            raise ScanError(f"point lacks generated artifact locks: {point['id']}")
        normalized_locks: dict[Path, str] = {}
        for raw_path, expected_hash in locks.items():
            if not isinstance(raw_path, str) or not isinstance(expected_hash, str):
                raise ScanError(f"malformed artifact lock for point {point['id']}")
            normalized_locks[Path(raw_path).resolve()] = expected_hash
        expected_artifacts = point_artifact_paths(point)
        if set(normalized_locks) != set(expected_artifacts):
            raise ScanError(f"artifact lock set mismatch for point {point['id']}")
        for path in expected_artifacts:
            if not path.is_file() or normalized_locks[path] != sha256(path):
                raise ScanError(f"generated artifact changed after design: {path}")
    return "schema_v2_input_and_artifact_sha256_locked"


def strip_line_comments(text: str) -> str:
    return "\n".join(line.split("//", 1)[0] for line in text.splitlines())


def ratdb_records(text: str) -> list[str]:
    clean = strip_line_comments(text)
    records: list[str] = []
    depth = 0
    start: int | None = None
    in_string = False
    escaped = False
    for index, character in enumerate(clean):
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character == "{":
            if depth == 0:
                start = index
            depth += 1
        elif character == "}":
            depth -= 1
            if depth < 0:
                raise ScanError("unbalanced RATDB closing brace")
            if depth == 0 and start is not None:
                records.append(clean[start : index + 1])
                start = None
    if depth != 0 or in_string:
        raise ScanError("unbalanced RATDB record or string")
    return records


def find_record(text: str, table: str, index: str) -> str:
    for record in ratdb_records(text):
        table_match = re.search(r"\bname\s*:\s*\"([^\"]+)\"", record)
        index_match = re.search(r"\bindex\s*:\s*\"([^\"]+)\"", record)
        if (
            table_match
            and index_match
            and table_match.group(1) == table
            and index_match.group(1) == index
        ):
            return record
    raise ScanError(f"RATDB record not found: {table}[{index}]")


def parse_numeric_array(record: str, field: str) -> list[float]:
    match = re.search(rf"\b{re.escape(field)}\s*:\s*\[(.*?)\]", record, re.S)
    if not match:
        raise ScanError(f"field not found in RATDB record: {field}")
    values: list[float] = []
    for raw_token in match.group(1).split(","):
        token = raw_token.strip()
        if not token:
            continue
        try:
            values.append(float(re.sub(r"([0-9.])[dD]([+-]?[0-9]+)$", r"\1e\2", token)))
        except ValueError as error:
            raise ScanError(f"non-numeric token in {field}: {token}") from error
    if not values:
        raise ScanError(f"empty RATDB numeric array: {field}")
    return values


def interpolate(x_value: float, x_values: Sequence[float], y_values: Sequence[float]) -> float:
    if len(x_values) != len(y_values) or not x_values:
        raise ScanError("cannot interpolate malformed curve")
    if x_value <= x_values[0]:
        return y_values[0]
    if x_value >= x_values[-1]:
        return y_values[-1]
    for index in range(1, len(x_values)):
        if x_value <= x_values[index]:
            fraction = (x_value - x_values[index - 1]) / (
                x_values[index] - x_values[index - 1]
            )
            return y_values[index - 1] + fraction * (
                y_values[index] - y_values[index - 1]
            )
    raise AssertionError("unreachable interpolation branch")


def compact_number(value: float) -> str:
    if not math.isfinite(value):
        raise ScanError(f"non-finite number cannot be written to a RAT macro: {value}")
    return format(value, ".12g")


def compact_array(values: Iterable[float]) -> str:
    return "[" + ",".join(compact_number(value) for value in values) + "]"


def replace_record_array(record: str, field: str, values: Sequence[float]) -> str:
    pattern = rf"(\b{re.escape(field)}\s*:\s*)\[(.*?)\]"
    replacement = rf"\g<1>{compact_array(values)}"
    updated, count = re.subn(pattern, replacement, record, count=1, flags=re.S)
    if count != 1:
        raise ScanError(f"could not replace {field} in full GdLS RATDB record")
    return updated


def base_gdls_light_yield() -> float:
    """LIGHT_YIELD of the project OPTICS[GdLS_RENE] record.

    The MD default became 10000 photons/MeV on 2026-11-09 (paper-tuned model).
    Scan points keep their explicit light_yield_ph_per_mev, so a full-record
    override is needed whenever the point differs from this base value.
    """
    record = find_record(OPTICS_PATH.read_text(encoding="utf-8"), "OPTICS", "GdLS_RENE")
    match = re.search(r"\bLIGHT_YIELD\s*:\s*([-+0-9.eE]+)", strip_line_comments(record))
    if match is None:
        raise ScanError("OPTICS[GdLS_RENE] has no LIGHT_YIELD")
    return float(match.group(1))


def replace_record_scalar(record: str, field: str, value: float) -> str:
    pattern = rf"(\b{re.escape(field)}\s*:\s*)[^,\n}}]+"
    replacement = rf"\g<1>{compact_number(value)}"
    updated, count = re.subn(pattern, replacement, record, count=1)
    if count != 1:
        raise ScanError(f"could not replace {field} in full GdLS RATDB record")
    return updated


def build_gdls_override(
    base_record: str, parameters: dict[str, Any], curves: dict[str, list[float]]
) -> str:
    if parameters["gdls_abs_length_mm"] is None:
        wavelengths = curves["gdls_abs_wavelength_nm"]
        lengths = [
            value * float(parameters["gdls_attenuation_scale"])
            for value in curves["gdls_abs_length_mm"]
        ]
    else:
        wavelengths = [200.0, 800.0]
        lengths = [
            float(parameters["gdls_abs_length_mm"]),
            float(parameters["gdls_abs_length_mm"]),
        ]
    override = replace_record_array(base_record, "ABSLENGTH_value1", wavelengths)
    override = replace_record_array(override, "ABSLENGTH_value2", lengths)
    override = replace_record_scalar(
        override, "LIGHT_YIELD", float(parameters["light_yield_ph_per_mev"])
    )
    # Loading a record with an existing name/index replaces the complete
    # table in RAT 2.1.3.  This is intentionally the complete original record,
    # not a partial overlay, so no scintillation/re-emission fields disappear.
    return (
        "// Generated from the complete project OPTICS[GdLS_RENE] record.\n"
        "// Only ABSLENGTH_value1/value2 and LIGHT_YIELD are patched.\n"
        + override.strip()
        + "\n"
    )


def slug_value(value: Any) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        text = format(float(value), ".8g")
        return text.replace("-", "m").replace("+", "p").replace(".", "p")
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(value)).strip("_")


def safe_identifier(value: str) -> str:
    identifier = re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_")
    if not identifier:
        raise ScanError(f"invalid empty point identifier derived from {value!r}")
    return identifier


def macro_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(PROJECT_ROOT)
    except ValueError:
        result = str(resolved)
    else:
        result = "{MD_RATPAC_PROJECT_ROOT}/" + relative.as_posix()
    if any(character.isspace() for character in result):
        raise ScanError(f"Geant4 macro paths cannot contain whitespace: {resolved}")
    return result


def validate_parameters(parameters: dict[str, Any]) -> None:
    unknown = sorted(set(parameters) - set(PARAMETER_DEFAULTS))
    if unknown:
        raise ScanError(f"unknown scan parameter(s): {', '.join(unknown)}")
    if not isinstance(parameters["gdls_force_full_record_override"], bool):
        raise ScanError("gdls_force_full_record_override must be boolean")
    for name in (
        "ptfe_wet_scale",
        "ptfe_dry_scale",
        "gdls_attenuation_scale",
        "light_yield_ph_per_mev",
        "pmt_pde_scale",
        "pmt0_efficiency_corr",
        "pmt1_efficiency_corr",
    ):
        value = parameters[name]
        if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            raise ScanError(f"{name} must be finite")
        if float(value) < 0.0:
            raise ScanError(f"{name} cannot be negative")
    if parameters["light_yield_ph_per_mev"] <= 0.0:
        raise ScanError("light_yield_ph_per_mev must be positive")
    for name in ("ptfe_wet_coverage", "ptfe_dry_coverage"):
        value = parameters[name]
        if not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
            raise ScanError(f"{name} must be between 0 and 1")
    for name in ("ptfe_wet_flat_reflectivity", "ptfe_dry_flat_reflectivity"):
        value = parameters[name]
        if value is not None and (
            not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0
        ):
            raise ScanError(f"{name} must be null or between 0 and 1")
    for name in ("gdls_abs_length_mm", "rtv_abs_length_mm"):
        value = parameters[name]
        if value is not None and (
            not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) <= 0.0
        ):
            raise ScanError(f"{name} must be null or a positive finite length in mm")
    source_x = parameters["source_x_mm"]
    if (
        not isinstance(source_x, (int, float))
        or not math.isfinite(float(source_x))
        or not -499.0 <= float(source_x) <= 499.0
    ):
        raise ScanError("source_x_mm must be finite and within [-499, 499] mm")


def load_base_curves() -> dict[str, list[float]]:
    optics_text = OPTICS_PATH.read_text(encoding="utf-8")
    ptfe_record = find_record(optics_text, "OPTICS", "ptfe_500um")
    gdls_record = find_record(optics_text, "OPTICS", "GdLS_RENE")
    pmt_record = find_record(optics_text, "OPTICS", "photocathode_h6527")
    curves = {
        "ptfe_wavelength_nm": parse_numeric_array(ptfe_record, "REFLECTIVITY_value1"),
        "ptfe_reflectivity": parse_numeric_array(ptfe_record, "REFLECTIVITY_value2"),
        "gdls_abs_wavelength_nm": parse_numeric_array(gdls_record, "ABSLENGTH_value1"),
        "gdls_abs_length_mm": parse_numeric_array(gdls_record, "ABSLENGTH_value2"),
        "pmt_pde_wavelength_nm": parse_numeric_array(pmt_record, "EFFICIENCY_value1"),
        "pmt_pde": parse_numeric_array(pmt_record, "EFFICIENCY_value2"),
    }
    for prefix in ("ptfe", "gdls_abs", "pmt_pde"):
        x_key = prefix + "_wavelength_nm"
        y_key = {
            "ptfe": "ptfe_reflectivity",
            "gdls_abs": "gdls_abs_length_mm",
            "pmt_pde": "pmt_pde",
        }[prefix]
        if len(curves[x_key]) != len(curves[y_key]):
            raise ScanError(f"base {prefix} curve has unequal wavelength/value arrays")
        if any(
            right <= left
            for left, right in zip(curves[x_key], curves[x_key][1:])
        ):
            raise ScanError(f"base {prefix} wavelengths are not strictly increasing")
    return curves


def effective_surface_curve(
    wavelengths: Sequence[float],
    base_ptfe: Sequence[float],
    scale: float,
    flat_reflectivity: float | None,
    coverage: float,
) -> list[float]:
    values: list[float] = []
    for wavelength, base_value in zip(wavelengths, base_ptfe):
        physical_ptfe = (
            float(flat_reflectivity)
            if flat_reflectivity is not None
            else float(scale) * base_value
        )
        physical_ptfe = min(1.0, max(0.0, physical_ptfe))
        stainless = interpolate(
            wavelength, STAINLESS_WAVELENGTH_NM, STAINLESS_REFLECTIVITY
        )
        values.append(float(coverage) * physical_ptfe + (1.0 - float(coverage)) * stainless)
    return values


def build_initializer(
    parameters: dict[str, Any],
    curves: dict[str, list[float]],
    gdls_override_path: Path | None = None,
) -> tuple[str, dict[str, Any]]:
    wavelengths = curves["ptfe_wavelength_nm"]
    base_ptfe = curves["ptfe_reflectivity"]
    wet = effective_surface_curve(
        wavelengths,
        base_ptfe,
        parameters["ptfe_wet_scale"],
        parameters["ptfe_wet_flat_reflectivity"],
        parameters["ptfe_wet_coverage"],
    )
    dry = effective_surface_curve(
        wavelengths,
        base_ptfe,
        parameters["ptfe_dry_scale"],
        parameters["ptfe_dry_flat_reflectivity"],
        parameters["ptfe_dry_coverage"],
    )
    wet_surface = (
        "stainless_steel"
        if float(parameters["ptfe_wet_coverage"]) == 0.0
        else "md_scan_ptfe_wet"
    )
    dry_surface = (
        "stainless_steel"
        if float(parameters["ptfe_dry_coverage"]) == 0.0
        else "md_scan_ptfe_dry"
    )

    if parameters["gdls_abs_length_mm"] is None:
        attenuation_wavelengths = curves["gdls_abs_wavelength_nm"]
        attenuation_values = [
            value * float(parameters["gdls_attenuation_scale"])
            for value in curves["gdls_abs_length_mm"]
        ]
        attenuation_mode = "scaled_current_spectral"
    else:
        attenuation_wavelengths = [200.0, 800.0]
        attenuation_values = [
            float(parameters["gdls_abs_length_mm"]),
            float(parameters["gdls_abs_length_mm"]),
        ]
        attenuation_mode = "flat_effective_length"

    pde = [
        min(1.0, value * float(parameters["pmt_pde_scale"]))
        for value in curves["pmt_pde"]
    ]
    lines = [
        "# Generated optical-systematics initializer; do not edit by hand.",
        "# Exact 2 L underfill: 11.764705882353 mm horizontal headspace.",
        "/control/getEnv MD_RATPAC_PROJECT_ROOT",
        f"/rat/db/load {macro_path(MD_DB_DIR)}",
    ]
    needs_gdls_override = (
        parameters["gdls_abs_length_mm"] is not None
        or float(parameters["gdls_attenuation_scale"]) != 1.0
        or float(parameters["light_yield_ph_per_mev"]) != base_gdls_light_yield()
        or parameters["gdls_force_full_record_override"]
    )
    if needs_gdls_override != (gdls_override_path is not None):
        raise ScanError("internal error: GdLS override requirement/path mismatch")
    if gdls_override_path is not None:
        lines.append(f"/rat/db/load {macro_path(gdls_override_path)}")
    lines.extend(
        [
        f"/rat/db/load {macro_path(SURFACES_PATH)}",
        f'/rat/db/set DETECTOR geo_file "{macro_path(MD_DB_DIR / "MD.geo")}"',
        "/rat/db/set GEO[target_GdLS] size [500.0,85.0,79.1176470588235]",
        "/rat/db/set GEO[target_GdLS] position [0.0,0.0,-18.8823529411765]",
        "/rat/db/set GEO[air_headspace_underfill_2L] enable 1",
        "/rat/db/set GEO[ptfe_headspace_to_vessel] enable 1",
        '/rat/db/set GEO[optical_coupling] material "optical_gel_rtv27905"',
        f'/rat/db/set GEO[ptfe_target_to_vessel] surface "{wet_surface}"',
        f'/rat/db/set GEO[ptfe_end_plus_to_vessel] surface "{wet_surface}"',
        f'/rat/db/set GEO[ptfe_end_minus_to_vessel] surface "{wet_surface}"',
        f'/rat/db/set GEO[ptfe_headspace_to_vessel] surface "{dry_surface}"',
        "/rat/db/set OPTICS[md_scan_ptfe_wet] REFLECTIVITY_value1 "
        + compact_array(wavelengths),
        "/rat/db/set OPTICS[md_scan_ptfe_wet] REFLECTIVITY_value2 "
        + compact_array(wet),
        "/rat/db/set OPTICS[md_scan_ptfe_dry] REFLECTIVITY_value1 "
        + compact_array(wavelengths),
        "/rat/db/set OPTICS[md_scan_ptfe_dry] REFLECTIVITY_value2 "
        + compact_array(dry),
        ]
    )
    if float(parameters["pmt_pde_scale"]) != 1.0:
        lines.append(
            "/rat/db/set OPTICS[photocathode_h6527] EFFICIENCY_value2 "
            + compact_array(pde)
        )
    # Always explicit: PMTINFO_MD_5inch carries a non-unit default since
    # 2026-11-09, so a 1.0 scan point must still be written out.
    lines.append(
        "/rat/db/set PMTINFO_MD_5inch efficiency_corr "
        + compact_array(
            [
                float(parameters["pmt0_efficiency_corr"]),
                float(parameters["pmt1_efficiency_corr"]),
            ]
        )
    )
    if parameters["rtv_abs_length_mm"] is not None:
        absorption_length = float(parameters["rtv_abs_length_mm"])
        lines.extend(
            [
                '/rat/db/set OPTICS[optical_gel_rtv27905] ABSLENGTH_option "wavelength"',
                "/rat/db/set OPTICS[optical_gel_rtv27905] ABSLENGTH_value1 [200.0,800.0]",
                "/rat/db/set OPTICS[optical_gel_rtv27905] ABSLENGTH_value2 "
                + compact_array([absorption_length, absorption_length]),
                '/rat/db/set OPTICS[optical_gel_rtv27905] PROPERTY_LIST ["RINDEX","ABSLENGTH"]',
            ]
        )
    lines.append("/run/initialize")
    diagnostics = {
        "wet_reflectivity_at_420nm": interpolate(420.0, wavelengths, wet),
        "dry_reflectivity_at_420nm": interpolate(420.0, wavelengths, dry),
        "base_ptfe_reflectivity_at_420nm": interpolate(
            420.0, wavelengths, base_ptfe
        ),
        "stainless_reflectivity_at_420nm": interpolate(
            420.0, STAINLESS_WAVELENGTH_NM, STAINLESS_REFLECTIVITY
        ),
        "gdls_attenuation_mode": attenuation_mode,
        "gdls_full_record_override_loaded": needs_gdls_override,
        "gdls_abs_length_at_420nm": interpolate(
            420.0, attenuation_wavelengths, attenuation_values
        ),
        "pmt_pde_at_420nm": interpolate(
            420.0, curves["pmt_pde_wavelength_nm"], pde
        ),
        "pmt0_efficiency_corr": float(parameters["pmt0_efficiency_corr"]),
        "pmt1_efficiency_corr": float(parameters["pmt1_efficiency_corr"]),
        "rtv_transmission_at_normal_2mm": (
            1.0
            if parameters["rtv_abs_length_mm"] is None
            else math.exp(-2.0 / float(parameters["rtv_abs_length_mm"]))
        ),
        "wet_surface_mode": (
            "exact_RAT_stainless_surface"
            if wet_surface == "stainless_steel"
            else "effective_PTFE_surface"
        ),
        "dry_surface_mode": (
            "exact_RAT_stainless_surface"
            if dry_surface == "stainless_steel"
            else "effective_PTFE_surface"
        ),
    }
    return "\n".join(lines) + "\n", diagnostics


def expand_points(grid: dict[str, Any]) -> list[dict[str, Any]]:
    if grid.get("schema_version") != 1:
        raise ScanError("grid schema_version must be 1")
    base = dict(PARAMETER_DEFAULTS)
    supplied_base = grid.get("base", {})
    if not isinstance(supplied_base, dict):
        raise ScanError("grid base must be an object")
    base.update(supplied_base)
    validate_parameters(base)
    include_baseline = grid.get("include_baseline", True)
    if not isinstance(include_baseline, bool):
        raise ScanError("grid include_baseline must be boolean")
    points: list[dict[str, Any]] = (
        [{"id": "baseline", "parameters": dict(base)}] if include_baseline else []
    )
    sweeps = grid.get("sweeps", [])
    if not isinstance(sweeps, list):
        raise ScanError("grid sweeps must be an array")
    for sweep in sweeps:
        if not isinstance(sweep, dict) or set(sweep) != {"parameter", "values"}:
            raise ScanError("each sweep requires exactly parameter and values")
        parameter = sweep["parameter"]
        values = sweep["values"]
        if parameter not in PARAMETER_DEFAULTS or not isinstance(values, list):
            raise ScanError(f"invalid sweep for {parameter!r}")
        for value in values:
            if value == base[parameter]:
                continue
            parameters = dict(base)
            parameters[parameter] = value
            validate_parameters(parameters)
            points.append(
                {
                    "id": safe_identifier(f"{parameter}_{slug_value(value)}"),
                    "parameters": parameters,
                }
            )
    explicit_points = grid.get("explicit_points", [])
    if not isinstance(explicit_points, list):
        raise ScanError("grid explicit_points must be an array")
    for explicit in explicit_points:
        if (
            not isinstance(explicit, dict)
            or not isinstance(explicit.get("id"), str)
            or not isinstance(explicit.get("parameters"), dict)
        ):
            raise ScanError("each explicit point requires string id and parameters object")
        parameters = dict(base)
        parameters.update(explicit["parameters"])
        validate_parameters(parameters)
        points.append({"id": safe_identifier(explicit["id"]), "parameters": parameters})

    matrix = grid.get("matrix")
    if matrix is not None:
        if not isinstance(matrix, dict) or not matrix:
            raise ScanError("grid matrix must be a non-empty object")
        matrix_names = list(matrix)
        for name in matrix_names:
            if name != "ptfe_common_flat_reflectivity" and name not in PARAMETER_DEFAULTS:
                raise ScanError(f"unknown matrix parameter: {name}")
            if not isinstance(matrix[name], list) or not matrix[name]:
                raise ScanError(f"matrix axis {name} must be a non-empty array")
        for values in itertools.product(*(matrix[name] for name in matrix_names)):
            parameters = dict(base)
            labels: list[str] = []
            for name, value in zip(matrix_names, values):
                if name == "ptfe_common_flat_reflectivity":
                    parameters["ptfe_wet_flat_reflectivity"] = value
                    parameters["ptfe_dry_flat_reflectivity"] = value
                else:
                    parameters[name] = value
                labels.append(f"{name}_{slug_value(value)}")
            validate_parameters(parameters)
            points.append(
                {
                    "id": safe_identifier("__".join(labels)),
                    "parameters": parameters,
                }
            )

    identifiers: set[str] = set()
    parameter_sets: set[str] = set()
    unique: list[dict[str, Any]] = []
    for point in points:
        identifier = point["id"]
        canonical = json.dumps(point["parameters"], sort_keys=True, separators=(",", ":"))
        if identifier in identifiers:
            raise ScanError(f"duplicate point identifier: {identifier}")
        if canonical in parameter_sets:
            # Avoid accidentally spending CPU on a duplicate explicit point.
            continue
        identifiers.add(identifier)
        parameter_sets.add(canonical)
        unique.append(point)
    return unique


def command_design(arguments: argparse.Namespace) -> None:
    grid_path = arguments.grid.resolve()
    output_dir = arguments.output_dir.resolve()
    grid = load_json(grid_path)
    curves = load_base_curves()
    gdls_base_record = find_record(
        OPTICS_PATH.read_text(encoding="utf-8"), "OPTICS", "GdLS_RENE"
    )
    points = expand_points(grid)
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_points: list[dict[str, Any]] = []
    for point_index, point in enumerate(points):
        point_dir = output_dir / point["id"]
        point_dir.mkdir(parents=True, exist_ok=True)
        needs_gdls_override = (
            point["parameters"]["gdls_abs_length_mm"] is not None
            or float(point["parameters"]["gdls_attenuation_scale"]) != 1.0
            or float(point["parameters"]["light_yield_ph_per_mev"]) != base_gdls_light_yield()
            or point["parameters"]["gdls_force_full_record_override"]
        )
        gdls_override_path: Path | None = None
        if needs_gdls_override:
            gdls_override_path = point_dir / "GdLS_RENE_override.ratdb"
            write_text(
                gdls_override_path,
                build_gdls_override(gdls_base_record, point["parameters"], curves),
            )
        initializer, diagnostics = build_initializer(
            point["parameters"], curves, gdls_override_path
        )
        initializer_path = point_dir / "initialize.mac"
        write_text(initializer_path, initializer)
        source_macros: dict[str, str] = {}
        for source, body in SOURCE_BODY.items():
            source_path = point_dir / f"{source}.mac"
            source_text = (
                "# Generated source macro; simulation/run.sh appends /run/beamOn.\n"
                "/control/getEnv MD_RATPAC_PROJECT_ROOT\n"
                f"/control/execute {macro_path(initializer_path)}\n\n"
                + body.format(
                    source_x=compact_number(float(point["parameters"]["source_x_mm"]))
                )
            )
            write_text(source_path, source_text)
            source_macros[source] = str(source_path)
        point_payload = {
            "index": point_index,
            "id": point["id"],
            "parameters": point["parameters"],
            "derived": diagnostics,
            "initializer": str(initializer_path),
            "parameters_file": str(point_dir / "parameters.json"),
            "gdls_override": str(gdls_override_path) if gdls_override_path else None,
            "source_macros": source_macros,
        }
        write_json(point_dir / "parameters.json", point_payload)
        design_point = dict(point_payload)
        design_point["artifact_sha256"] = {
            str(path): sha256(path) for path in point_artifact_paths(point_payload)
        }
        generated_points.append(design_point)

    design = {
        "schema_version": DESIGN_SCHEMA_VERSION,
        "description": grid.get("description", ""),
        "grid": str(grid_path),
        "grid_sha256": sha256(grid_path),
        "generated_dir": str(output_dir),
        "input_sha256": {
            str(path): sha256(path) for path in design_input_paths(grid_path)
        },
        "fixed_geometry": {
            "fill": "exact_2L_underfill",
            "headspace_mm": 11.764705882353,
            "source_z_mm": 87.1,
            "source_y_mm": 0.0,
        },
        "coverage_model": (
            "effective reflectivity = coverage * PTFE reflectivity + "
            "(1-coverage) * RAT-2.1.3 stainless reflectivity; this is an "
            "area-averaged optical systematic, not explicit patch geometry"
        ),
        "stainless_curve": {
            "wavelength_nm": STAINLESS_WAVELENGTH_NM,
            "reflectivity": STAINLESS_REFLECTIVITY,
        },
        "points": generated_points,
    }
    design_path = output_dir / "design.json"
    write_json(design_path, design)
    print(f"Generated {len(points)} scan points in {output_dir}")
    print(f"Design manifest: {design_path}")


def selected_points(design: dict[str, Any], identifiers: list[str] | None) -> list[dict[str, Any]]:
    points = design.get("points")
    if not isinstance(points, list):
        raise ScanError("design manifest has no points array")
    if not identifiers:
        return points
    requested = set(identifiers)
    selected = [point for point in points if point.get("id") in requested]
    missing = sorted(requested - {point.get("id") for point in selected})
    if missing:
        raise ScanError(f"unknown requested point(s): {', '.join(missing)}")
    return selected


def resolve_manifest_path(path_value: str) -> Path:
    path = Path(path_value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def validate_run_artifacts(
    spec: dict[str, Any], design_path: Path
) -> tuple[bool, str]:
    output_path = Path(spec["output"])
    validation_path = output_path.with_suffix(".validation.json")
    manifest_path = output_path.with_suffix(".manifest.json")
    for path in (output_path, validation_path, manifest_path):
        if not path.is_file() or path.stat().st_size <= 0:
            return False, f"missing or empty artifact: {path}"
    try:
        validation = load_json(validation_path)
        manifest = load_json(manifest_path)
    except ScanError as error:
        return False, str(error)
    expected_events = int(spec["events"])
    if not (
        validation.get("ok") is True
        and validation.get("mode") == "outntuple"
        and validation.get("expected_ds_events") == expected_events
        and validation.get("processed_ds_events") == expected_events
        and validation.get("output_entries") == expected_events
        and not validation.get("error")
    ):
        return False, "validation JSON does not prove the requested outntuple event count"
    request = manifest.get("request", {})
    if not (
        request.get("events") == expected_events
        and request.get("base_seed") == int(spec["seed"])
        and request.get("jobs_used") == int(spec["jobs"])
        and request.get("validation_mode") == "outntuple"
    ):
        return False, "RAT manifest request does not match events/jobs/seed/mode"
    root_hash = sha256(output_path)
    if manifest.get("assets", {}).get("output", {}).get("sha256") != root_hash:
        return False, "ROOT hash differs from the RAT manifest"
    if manifest.get("validation", {}).get("ok") is not True:
        return False, "RAT manifest embeds a failed validation"
    if manifest.get("diagnostics", {}).get("fatal_log_patterns"):
        return False, "RAT manifest records fatal worker-log patterns"

    user_macro = manifest.get("inputs", {}).get("user_macro", {})
    macro_path_value = Path(spec["macro"]).resolve()
    if user_macro.get("sha256") != sha256(macro_path_value):
        return False, "source macro changed since the completed run"
    declared_entries = manifest.get("inputs", {}).get("declared", [])
    declared: dict[Path, str] = {}
    for entry in declared_entries:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            declared[resolve_manifest_path(entry["path"]).resolve()] = entry.get("sha256", "")
    expected_inputs = [
        Path(spec["initializer"]),
        Path(spec["parameters_file"]),
        SURFACES_PATH,
        design_path,
        *sorted(path for path in MD_DB_DIR.rglob("*") if path.is_file()),
    ]
    if spec.get("gdls_override"):
        expected_inputs.append(Path(spec["gdls_override"]))
    for expected_input in expected_inputs:
        resolved = expected_input.resolve()
        if declared.get(resolved) != sha256(resolved):
            return False, f"declared input missing or changed: {resolved}"
    return True, "ok"


def command_run(arguments: argparse.Namespace) -> None:
    design_path = arguments.design.resolve()
    design = load_json(design_path)
    design_lock_mode = verify_design_locks(design, design_path)
    if design.get("schema_version") == 1:
        print(
            "WARNING: running legacy schema-v1 design; generated artifacts are "
            "validated by per-run RAT manifests but are not design-locked",
            file=sys.stderr,
        )
    points = selected_points(design, arguments.point)
    output_dir = arguments.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if arguments.events <= 0 or arguments.jobs <= 0 or arguments.seed <= 0:
        raise ScanError("events, jobs, and seed must be positive integers")
    jobs = min(arguments.jobs, arguments.events)
    run_specs: list[dict[str, Any]] = []
    for point in points:
        point_index = int(point["index"])
        point_output = output_dir / point["id"]
        for source_index, source in enumerate(arguments.source):
            seed = arguments.seed + point_index * 100_000 + source_index * 50_000
            if seed + jobs - 1 > 2_147_483_646:
                raise ScanError("seed grid exceeds RAT's supported 32-bit range")
            output_path = point_output / f"{source}.root"
            run_specs.append(
                {
                    "point": point["id"],
                    "point_index": point_index,
                    "source": source,
                    "seed": seed,
                    "seed_last_worker": seed + jobs - 1,
                    "events": arguments.events,
                    "jobs": jobs,
                    "macro": point["source_macros"][source],
                    "initializer": point["initializer"],
                    "gdls_override": point.get("gdls_override"),
                    "parameters_file": str(
                        Path(point["initializer"]).parent / "parameters.json"
                    ),
                    "output": str(output_path),
                    "status": "pending",
                }
            )
    run_manifest_path = output_dir / "run_manifest.json"
    run_manifest = {
        "schema_version": 1,
        "design": str(design_path),
        "design_sha256": sha256(design_path),
        "design_lock_mode": design_lock_mode,
        "events_per_source_point": arguments.events,
        "jobs_per_run": jobs,
        "base_seed": arguments.seed,
        "runs": run_specs,
    }
    write_json(run_manifest_path, run_manifest)

    for spec in run_specs:
        output_path = Path(spec["output"])
        validation_path = output_path.with_suffix(".validation.json")
        rat_manifest_path = output_path.with_suffix(".manifest.json")
        valid_complete, validity_reason = validate_run_artifacts(spec, design_path)
        any_artifact = any(
            path.exists() for path in (output_path, validation_path, rat_manifest_path)
        )
        if valid_complete and not arguments.force:
            spec["status"] = "skipped_complete"
            write_json(run_manifest_path, run_manifest)
            print(f"SKIP complete: {spec['point']} {spec['source']}")
            continue
        if any_artifact and not arguments.force:
            raise ScanError(
                f"existing run is not safely reusable ({validity_reason}); "
                f"inspect it or rerun with --force: {output_path}"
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
            "--input",
            spec["initializer"],
            "--input",
            spec["parameters_file"],
            "--input",
            str(SURFACES_PATH),
            "--input",
            str(MD_DB_DIR),
            "--input",
            str(design_path),
        ]
        if spec["gdls_override"]:
            command.extend(["--input", spec["gdls_override"]])
        if arguments.force:
            command.append("--force")
        print("RUN", spec["point"], spec["source"], "seed", spec["seed"])
        if arguments.dry_run:
            print(" ".join(command))
            spec["status"] = "dry_run"
        else:
            spec["status"] = "running"
            write_json(run_manifest_path, run_manifest)
            subprocess.run(command, cwd=PROJECT_ROOT, check=True)
            valid_complete, validity_reason = validate_run_artifacts(spec, design_path)
            if not valid_complete:
                raise ScanError(
                    f"new run failed post-run provenance validation: {validity_reason}"
                )
            spec["status"] = "complete"
            spec["output_sha256"] = sha256(output_path)
        write_json(run_manifest_path, run_manifest)
    print(f"Run manifest: {run_manifest_path}")


def cpp_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def metrics_cache_is_current(
    metrics: dict[str, Any], root_hash: str, extractor_hash: str
) -> bool:
    provenance = metrics.get("provenance", {})
    return (
        provenance.get("input_root_sha256") == root_hash
        and provenance.get("extractor_sha256") == extractor_hash
    )


def extract_one(root_path: Path, metrics_path: Path, force: bool) -> dict[str, Any]:
    root_hash = sha256(root_path)
    extractor_hash = sha256(EXTRACTOR_PATH)
    if metrics_path.is_file() and not force:
        existing = load_json(metrics_path)
        if metrics_cache_is_current(existing, root_hash, extractor_hash):
            return existing
    invocation = (
        f'{EXTRACTOR_PATH}("{cpp_string(str(root_path))}",'
        f'"{cpp_string(str(metrics_path))}")'
    )
    root_executable = shutil.which("root")
    if root_executable:
        command = [root_executable, "-l", "-b", "-q", invocation]
    else:
        command = [
            "bash",
            "-c",
            'source "$1" && exec root -l -b -q "$2"',
            "bash",
            str(SIMULATION_DIR / "env.sh"),
            invocation,
        ]
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)
    metrics = load_json(metrics_path)
    metrics["provenance"] = {
        "input_root": str(root_path.resolve()),
        "input_root_sha256": root_hash,
        "extractor": str(EXTRACTOR_PATH),
        "extractor_sha256": extractor_hash,
    }
    write_json(metrics_path, metrics)
    return metrics


def validate_metrics_payload(
    metrics: dict[str, Any], expected_entries: int, metrics_path: Path
) -> None:
    """Reject silently truncated trees and any extractor consistency failure."""
    if metrics.get("schema_version") != 1:
        raise ScanError(f"unsupported metrics schema in {metrics_path}")
    generated_entries = metrics.get("generated_entries")
    if (
        isinstance(generated_entries, bool)
        or not isinstance(generated_entries, int)
        or generated_entries != expected_entries
    ):
        raise ScanError(
            f"metrics event count mismatch in {metrics_path}: "
            f"expected {expected_entries}, found {generated_entries}"
        )
    qa = metrics.get("qa")
    required_qa = {
        "malformed_pmt_vector_entries",
        "unknown_pmt_id_occurrences",
        "pmt_sum_mismatch_entries",
    }
    if not isinstance(qa, dict) or not required_qa.issubset(qa):
        raise ScanError(f"metrics QA fields are missing in {metrics_path}")
    nonzero_or_invalid: dict[str, Any] = {}
    for name, value in qa.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) != 0.0
        ):
            nonzero_or_invalid[name] = value
    if nonzero_or_invalid:
        raise ScanError(
            f"metrics QA failed in {metrics_path}: {nonzero_or_invalid}"
        )


def load_data_anchors(metrics_path: Path) -> dict[str, float]:
    payload = load_json(metrics_path)
    try:
        return {
            "Cs137_p90": float(
                payload["sources"]["Cs137"]["data"]["total_quantiles_nominal_npe"]["p90"]
            ),
            "Co60_p90": float(
                payload["sources"]["Co60"]["data"]["total_quantiles_nominal_npe"]["p90"]
            ),
        }
    except (KeyError, TypeError, ValueError) as error:
        raise ScanError(f"data metrics have incompatible anchor schema: {metrics_path}") from error


def count_trapped_pmt_loops(root_path: Path) -> int:
    workers_dir = root_path.with_suffix(".workers")
    message = "GLG4PMTOpticalModel::DoIt(): Too many loops, particle trapped! Killing it."
    count = 0
    if not workers_dir.is_dir():
        return count
    # The same RAT warning is present in both stdout and rat.log. Count only
    # stdout so each killed optical photon contributes once.
    for log_path in sorted(workers_dir.glob("worker_*.stdout.log")):
        count += log_path.read_text(encoding="utf-8", errors="replace").count(message)
    return count


def index_run_specs(run_manifest: dict[str, Any]) -> dict[tuple[Any, Any], dict[str, Any]]:
    specs = run_manifest.get("runs")
    if not isinstance(specs, list):
        raise ScanError("run manifest has no runs array")
    indexed: dict[tuple[Any, Any], dict[str, Any]] = {}
    for spec in specs:
        if not isinstance(spec, dict):
            raise ScanError("run manifest contains a non-object run spec")
        key = (spec.get("point"), spec.get("source"))
        if key in indexed:
            raise ScanError(f"duplicate run manifest spec: {key}")
        indexed[key] = spec
    return indexed


def require_matching_output_path(
    spec: dict[str, Any], root_path: Path, point_id: str, source: str
) -> None:
    try:
        spec_output = Path(spec["output"]).resolve()
    except (KeyError, TypeError) as error:
        raise ScanError(
            f"run manifest has malformed output for {point_id} {source}"
        ) from error
    expected = root_path.resolve()
    if spec_output != expected:
        raise ScanError(
            f"run manifest output does not match summary path for {point_id} "
            f"{source}: {spec_output} != {expected}"
        )


def command_summarize(arguments: argparse.Namespace) -> None:
    design_path = arguments.design.resolve()
    design = load_json(design_path)
    design_lock_mode = verify_design_locks(design, design_path)
    points = selected_points(design, arguments.point)
    output_dir = arguments.output_dir.resolve()
    data_metrics_path = arguments.data_metrics.resolve()
    anchors = load_data_anchors(data_metrics_path)
    run_manifest_path = output_dir / "run_manifest.json"
    run_manifest = load_json(run_manifest_path)
    if run_manifest.get("design_sha256") != sha256(design_path):
        raise ScanError("run manifest design hash does not match the requested design")
    manifest_design_path = Path(run_manifest.get("design", "")).resolve()
    if manifest_design_path != design_path:
        raise ScanError("run manifest design path does not match the requested design")
    run_specs = index_run_specs(run_manifest)
    rows: list[dict[str, Any]] = []
    for point in points:
        source_metrics: dict[str, dict[str, Any]] = {}
        missing = False
        for source in ("Cs137", "Co60"):
            root_path = output_dir / point["id"] / f"{source}.root"
            spec = run_specs.get((point["id"], source))
            if not spec:
                print(f"MISSING run manifest spec for {point['id']} {source}", file=sys.stderr)
                missing = True
                break
            require_matching_output_path(spec, root_path, point["id"], source)
            valid_complete, validity_reason = validate_run_artifacts(spec, design_path)
            if not valid_complete:
                raise ScanError(
                    f"cannot summarize unverified run {point['id']} {source}: "
                    f"{validity_reason}"
                )
            if not root_path.is_file():
                print(f"MISSING {root_path}", file=sys.stderr)
                missing = True
                break
            metrics_path = root_path.with_suffix(".metrics.json")
            source_metrics[source] = extract_one(
                root_path, metrics_path, arguments.force_metrics
            )
            validate_metrics_payload(
                source_metrics[source], int(spec["events"]), metrics_path
            )
            source_metrics[source]["trapped_pmt_loop_count"] = count_trapped_pmt_loops(
                root_path
            )
        if missing:
            continue
        cs_p90 = float(source_metrics["Cs137"]["total_npe"]["p90"])
        co_p90 = float(source_metrics["Co60"]["total_npe"]["p90"])
        cs_scale = anchors["Cs137_p90"] / cs_p90 if cs_p90 > 0.0 else 0.0
        co_prediction = cs_scale * co_p90
        co_residual = (
            (co_prediction - anchors["Co60_p90"]) / anchors["Co60_p90"]
            if anchors["Co60_p90"] > 0.0
            else 0.0
        )
        cs_absolute_residual = (
            (cs_p90 - anchors["Cs137_p90"]) / anchors["Cs137_p90"]
            if anchors["Cs137_p90"] > 0.0
            else 0.0
        )
        co_absolute_residual = (
            (co_p90 - anchors["Co60_p90"]) / anchors["Co60_p90"]
            if anchors["Co60_p90"] > 0.0
            else 0.0
        )
        absolute_rms = math.sqrt(
            (cs_absolute_residual**2 + co_absolute_residual**2) / 2.0
        )
        cs_metrics_path = output_dir / point["id"] / "Cs137.metrics.json"
        co_metrics_path = output_dir / point["id"] / "Co60.metrics.json"
        row: dict[str, Any] = {
            "point": point["id"],
            "cs_mc_p90_pe": cs_p90,
            "co_mc_p90_pe": co_p90,
            "cs_data_over_mc_scale": cs_scale,
            "co_predicted_p90_nominal_npe": co_prediction,
            "co_data_p90_nominal_npe": anchors["Co60_p90"],
            "co_fractional_residual": co_residual,
            "cs_absolute_fractional_residual": cs_absolute_residual,
            "co_absolute_fractional_residual": co_absolute_residual,
            "absolute_p90_rms_fractional": absolute_rms,
            "cs_mean_pe_selected": source_metrics["Cs137"]["total_npe"]["mean"],
            "co_mean_pe_selected": source_metrics["Co60"]["total_npe"]["mean"],
            "cs_npe_per_mev_quenched": source_metrics["Cs137"]
            ["npe_per_mev_quenched_ratio_of_sums"],
            "co_npe_per_mev_quenched": source_metrics["Co60"]
            ["npe_per_mev_quenched_ratio_of_sums"],
            "cs_trapped_pmt_loop_count": source_metrics["Cs137"]
            ["trapped_pmt_loop_count"],
            "co_trapped_pmt_loop_count": source_metrics["Co60"]
            ["trapped_pmt_loop_count"],
            "total_trapped_pmt_loop_count": source_metrics["Cs137"]
            ["trapped_pmt_loop_count"]
            + source_metrics["Co60"]["trapped_pmt_loop_count"],
            "cs_root": str((output_dir / point["id"] / "Cs137.root").resolve()),
            "co_root": str((output_dir / point["id"] / "Co60.root").resolve()),
            "cs_root_sha256": source_metrics["Cs137"]["provenance"]
            ["input_root_sha256"],
            "co_root_sha256": source_metrics["Co60"]["provenance"]
            ["input_root_sha256"],
            "cs_metrics": str(cs_metrics_path.resolve()),
            "co_metrics": str(co_metrics_path.resolve()),
            "cs_metrics_sha256": sha256(cs_metrics_path),
            "co_metrics_sha256": sha256(co_metrics_path),
            "cs_rat_manifest_sha256": sha256(
                (output_dir / point["id"] / "Cs137.manifest.json")
            ),
            "co_rat_manifest_sha256": sha256(
                (output_dir / point["id"] / "Co60.manifest.json")
            ),
            "cs_selected_fraction": source_metrics["Cs137"]["selected_fraction"],
            "co_selected_fraction": source_metrics["Co60"]["selected_fraction"],
            "cs_pmt1_over_pmt0_mean": source_metrics["Cs137"]["pmt1_over_pmt0_mean"],
            "co_pmt1_over_pmt0_mean": source_metrics["Co60"]["pmt1_over_pmt0_mean"],
            **point["parameters"],
        }
        rows.append(row)
    if not rows:
        raise ScanError("no complete Cs137/Co60 point pairs were available")
    rows.sort(key=lambda row: float(row["absolute_p90_rms_fractional"]))
    for rank, row in enumerate(rows, start=1):
        row["absolute_response_rank"] = rank
    summary_csv = output_dir / "summary.csv"
    with summary_csv.open("w", encoding="utf-8", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary_payload = {
        "schema_version": 2,
        "design": str(design_path),
        "data_metrics": str(data_metrics_path),
        "data_anchors": anchors,
        "quantile_definition": (
            "type-7 empirical quantile of MC events with mcpecount>0; unlike the "
            "existing 0.5-PE histogram quantile, this uses exact integer event NPE"
        ),
        "ranking": (
            "ascending RMS of the unscaled Cs137 and Co60 P90 fractional "
            "residuals; the Cs-calibrated Co60 transfer residual is retained "
            "as a separate shape diagnostic"
        ),
        "provenance": {
            "design": str(design_path),
            "design_sha256": sha256(design_path),
            "design_lock_mode": design_lock_mode,
            "run_manifest": str(run_manifest_path),
            "run_manifest_sha256": sha256(run_manifest_path),
            "data_metrics": str(data_metrics_path),
            "data_metrics_sha256": sha256(data_metrics_path),
            "extractor": str(EXTRACTOR_PATH),
            "extractor_sha256": sha256(EXTRACTOR_PATH),
            "scan_driver": str(Path(__file__).resolve()),
            "scan_driver_sha256": sha256(Path(__file__).resolve()),
        },
        "rows": rows,
    }
    write_json(output_dir / "summary.json", summary_payload)
    markdown = [
        "# Optical scan summary",
        "",
        f"Data anchors: Cs-137 P90 = {anchors['Cs137_p90']:.3f} nominal NPE; "
        f"Co-60 P90 = {anchors['Co60_p90']:.3f} nominal NPE.",
        "",
        "Rows are ranked by the RMS of the raw Cs-137 and Co-60 P90 residuals.",
        "The Cs-calibrated Co-60 residual separately tests transfer between sources;",
        "it cannot by itself identify light yield versus PDE because those are",
        "nearly globally degenerate.",
        "",
        "| rank | point | Cs MC P90 | Co MC P90 | PE/qMeV Cs | raw RMS | Co transfer | trapped |",
        "|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        markdown.append(
            f"| {row['absolute_response_rank']} | {row['point']} | "
            f"{row['cs_mc_p90_pe']:.2f} | "
            f"{row['co_mc_p90_pe']:.2f} | {row['cs_npe_per_mev_quenched']:.2f} | "
            f"{100.0 * row['absolute_p90_rms_fractional']:.2f}% | "
            f"{100.0 * row['co_fractional_residual']:+.2f}% | "
            f"{row['total_trapped_pmt_loop_count']} |"
        )
    markdown.extend(
        [
            "",
            "Coverage points use an area-averaged effective reflectivity, not explicit",
            "PTFE patches. Source-x and PMT-PDE asymmetry remain degenerate until a",
            "position scan or channel-specific PDE scan is performed.",
            "",
        ]
    )
    write_text(output_dir / "SUMMARY.md", "\n".join(markdown))
    print(f"Summarized {len(rows)} complete point pairs in {summary_csv}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Isolated RAT-PAC optical-systematics scan for the MD detector"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    design = subparsers.add_parser("design", help="generate point macros and manifest")
    design.add_argument("--grid", type=Path, default=DEFAULT_GRID_PATH)
    design.add_argument(
        "--output-dir", type=Path, default=SCRIPT_DIR / "generated" / "pilot"
    )
    design.set_defaults(function=command_design)

    run = subparsers.add_parser("run", help="run generated point/source pairs")
    run.add_argument(
        "--design", type=Path, default=SCRIPT_DIR / "generated" / "pilot" / "design.json"
    )
    run.add_argument("--output-dir", type=Path, default=SCRIPT_DIR / "runs" / "pilot")
    run.add_argument("--events", type=int, default=4000)
    run.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    run.add_argument("--seed", type=int, default=26081901)
    run.add_argument(
        "--source",
        action="append",
        choices=sorted(SOURCE_BODY),
        help="source to run; repeatable (default: Cs137 and Co60)",
    )
    run.add_argument("--point", action="append", help="point id; repeatable")
    run.add_argument("--force", action="store_true")
    run.add_argument("--dry-run", action="store_true")
    run.set_defaults(function=command_run)

    summarize = subparsers.add_parser(
        "summarize", help="extract MC metrics and compare cross-source transfer"
    )
    summarize.add_argument(
        "--design", type=Path, default=SCRIPT_DIR / "generated" / "pilot" / "design.json"
    )
    summarize.add_argument(
        "--output-dir", type=Path, default=SCRIPT_DIR / "runs" / "pilot"
    )
    summarize.add_argument("--data-metrics", type=Path, default=DEFAULT_DATA_METRICS)
    summarize.add_argument("--point", action="append", help="point id; repeatable")
    summarize.add_argument("--force-metrics", action="store_true")
    summarize.set_defaults(function=command_summarize)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.command == "run" and arguments.source is None:
        arguments.source = ["Cs137", "Co60"]
    try:
        arguments.function(arguments)
    except ScanError as error:
        parser.error(str(error))
    except subprocess.CalledProcessError as error:
        print(f"command failed with exit status {error.returncode}: {error.cmd}", file=sys.stderr)
        return error.returncode or 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
