#!/usr/bin/env python3
"""Render the project MD RATDB geometry as publication-quality vector art.

The primary input is MD.geo.  Referenced PMTINFO/PMT records are resolved from
the sibling RATDB directory so that array positions and the H6527 profile are
drawn from data rather than duplicated constants.  SVG output uses only the
Python standard library.  PDF output is drawn independently from the same
scene with PyCairo (or cairocffi), so it remains true vector artwork.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Iterable, Sequence


PAGE_WIDTH = 841.89  # A4 landscape, PDF points
PAGE_HEIGHT = 595.28
AXIS_INDEX = {"x": 0, "y": 1, "z": 2}
NUMBER_RE = re.compile(
    r"[+-]?(?:0[xX][0-9A-Fa-f]+|"
    r"(?:(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?[dD]?))"
)


class SchematicError(RuntimeError):
    """User-facing parse, model, or rendering error."""


@dataclass(frozen=True)
class Token:
    kind: str
    value: Any
    line: int
    column: int


class RatdbLexer:
    """Small stateful lexer for the RATDB subset used by detector tables."""

    def __init__(self, text: str, source: Path):
        self.text = text
        self.source = source
        self.pos = 0
        self.line = 1
        self.column = 1

    def _peek(self, offset: int = 0) -> str:
        index = self.pos + offset
        return self.text[index] if index < len(self.text) else ""

    def _advance(self) -> str:
        char = self._peek()
        if not char:
            return ""
        self.pos += 1
        if char == "\n":
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        return char

    def _error(self, message: str) -> SchematicError:
        return SchematicError(
            f"{self.source}:{self.line}:{self.column}: {message}"
        )

    def _skip_space_and_comments(self) -> None:
        while True:
            while self._peek() and self._peek().isspace():
                self._advance()
            if self._peek() == "/" and self._peek(1) == "/":
                while self._peek() and self._peek() != "\n":
                    self._advance()
                continue
            if self._peek() == "/" and self._peek(1) == "*":
                self._advance()
                self._advance()
                while self._peek() and not (
                    self._peek() == "*" and self._peek(1) == "/"
                ):
                    self._advance()
                if not self._peek():
                    raise self._error("unterminated block comment")
                self._advance()
                self._advance()
                continue
            break

    def _string(self) -> Token:
        quote = self._advance()
        line, column = self.line, self.column - 1
        chars: list[str] = []
        escapes = {
            "n": "\n",
            "r": "\r",
            "t": "\t",
            "b": "\b",
            "f": "\f",
            "\\": "\\",
            "\"": "\"",
            "'": "'",
            "/": "/",
        }
        while True:
            char = self._advance()
            if not char:
                raise self._error("unterminated string")
            if char == quote:
                break
            if char == "\\":
                escaped = self._advance()
                if not escaped:
                    raise self._error("unterminated string escape")
                if escaped == "u":
                    digits = "".join(self._advance() for _ in range(4))
                    if len(digits) != 4 or not all(
                        digit in "0123456789abcdefABCDEF" for digit in digits
                    ):
                        raise self._error("invalid Unicode escape")
                    chars.append(chr(int(digits, 16)))
                else:
                    chars.append(escapes.get(escaped, escaped))
            else:
                chars.append(char)
        return Token("STRING", "".join(chars), line, column)

    def next(self) -> Token:
        self._skip_space_and_comments()
        line, column = self.line, self.column
        char = self._peek()
        if not char:
            return Token("EOF", None, line, column)
        if char in "{}[]:,":
            self._advance()
            return Token(char, char, line, column)
        if char == "\"":
            return self._string()
        if char == "'":
            raise self._error("RATDB strings must use double quotes")
        if char == "#":
            raise self._error("#include directives are not supported")

        number_match = NUMBER_RE.match(self.text, self.pos)
        if number_match:
            raw = number_match.group(0)
            for _ in raw:
                self._advance()
            if raw.lower().startswith(("0x", "+0x", "-0x")):
                sign = -1 if raw.startswith("-") else 1
                digits = raw[3:] if raw[0] in "+-" else raw[2:]
                value: int | float = sign * int(digits, 16)
            else:
                normalized = raw
                if normalized[-1:] in "dD" and not re.search(
                    r"[dD][+-]?\d+$", normalized
                ):
                    normalized = normalized[:-1]
                value = float(normalized)
                if (
                    "." not in normalized
                    and "e" not in normalized.lower()
                    and value.is_integer()
                ):
                    value = int(value)
            return Token("NUMBER", value, line, column)

        start = self.pos
        while self._peek() and not self._peek().isspace() and self._peek() not in "{}[]:,\"'":
            if self._peek() == "/" and self._peek(1) in "/*":
                break
            self._advance()
        if self.pos == start:
            raise self._error(f"unexpected character {char!r}")
        return Token("IDENT", self.text[start:self.pos], line, column)


class RatdbParser:
    def __init__(self, text: str, source: Path):
        self.source = source
        self.lexer = RatdbLexer(text, source)
        self.token = self.lexer.next()

    def _advance(self) -> Token:
        previous = self.token
        self.token = self.lexer.next()
        return previous

    def _accept(self, kind: str) -> Token | None:
        if self.token.kind == kind:
            return self._advance()
        return None

    def _expect(self, kind: str) -> Token:
        token = self._accept(kind)
        if token is None:
            raise SchematicError(
                f"{self.source}:{self.token.line}:{self.token.column}: "
                f"expected {kind!r}, found {self.token.kind!r}"
            )
        return token

    def parse_all(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        while self.token.kind != "EOF":
            value = self._value()
            if not isinstance(value, dict):
                raise SchematicError(
                    f"{self.source}:{self.token.line}:{self.token.column}: "
                    "top-level RATDB values must be records"
                )
            records.append(value)
            self._accept(",")
        return records

    def _value(self) -> Any:
        if self.token.kind == "{":
            return self._object()
        if self.token.kind == "[":
            return self._array()
        if self.token.kind in {"STRING", "NUMBER"}:
            return self._advance().value
        if self.token.kind == "IDENT":
            value = str(self._advance().value)
            lowered = value.lower()
            if lowered == "true":
                return True
            if lowered == "false":
                return False
            if lowered == "null":
                return None
            return value
        raise SchematicError(
            f"{self.source}:{self.token.line}:{self.token.column}: "
            f"unexpected token {self.token.kind!r}"
        )

    def _object(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        self._expect("{")
        while self.token.kind != "}":
            if self.token.kind == "EOF":
                self._expect("}")
            if self.token.kind not in {"STRING", "IDENT"}:
                self._expect("IDENT")
            key = str(self._advance().value)
            self._expect(":")
            result[key] = self._value()
            if not self._accept(",") and self.token.kind not in {
                "}",
                "STRING",
                "IDENT",
            }:
                self._expect(",")
        self._expect("}")
        return result

    def _array(self) -> list[Any]:
        result: list[Any] = []
        self._expect("[")
        while self.token.kind != "]":
            if self.token.kind == "EOF":
                self._expect("]")
            value = self._value()
            if self._accept(":"):
                count = self._expect("NUMBER").value
                if not isinstance(count, int) or count < 0:
                    raise SchematicError(
                        f"{self.source}:{self.token.line}:{self.token.column}: "
                        "RATDB array repetition count must be a non-negative integer"
                    )
                result.extend([value] * count)
            else:
                result.append(value)
            if not self._accept(",") and self.token.kind != "]":
                self._expect(",")
        self._expect("]")
        return result


def parse_ratdb(path: Path) -> list[dict[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SchematicError(f"cannot read {path}: {exc}") from exc
    records = RatdbParser(text, path).parse_all()
    for record in records:
        record["__source__"] = str(path)
    return records


Matrix = tuple[tuple[float, float, float], ...]
Vector = tuple[float, float, float]


def identity_matrix() -> Matrix:
    return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def matrix_multiply(left: Matrix, right: Matrix) -> Matrix:
    return tuple(
        tuple(sum(left[row][k] * right[k][col] for k in range(3)) for col in range(3))
        for row in range(3)
    )


def matrix_vector(matrix: Matrix, vector: Sequence[float]) -> Vector:
    return tuple(
        sum(matrix[row][col] * float(vector[col]) for col in range(3))
        for row in range(3)
    )  # type: ignore[return-value]


def vector_add(left: Sequence[float], right: Sequence[float]) -> Vector:
    return tuple(float(left[i]) + float(right[i]) for i in range(3))  # type: ignore[return-value]


def _clean_float(value: float) -> float:
    if abs(value) < 1e-12:
        return 0.0
    nearest = round(value)
    if abs(value - nearest) < 1e-12:
        return float(nearest)
    return value


def rotation_matrix(rotation: Sequence[float] | None) -> Matrix:
    if not rotation:
        return identity_matrix()
    if len(rotation) != 3:
        raise SchematicError(f"rotation must contain three angles, got {rotation!r}")
    rx, ry, rz = (math.radians(float(value)) for value in rotation)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    xmat: Matrix = ((1, 0, 0), (0, cx, -sx), (0, sx, cx))
    ymat: Matrix = ((cy, 0, sy), (0, 1, 0), (-sy, 0, cy))
    zmat: Matrix = ((cz, -sz, 0), (sz, cz, 0), (0, 0, 1))
    result = matrix_multiply(zmat, matrix_multiply(ymat, xmat))
    return tuple(tuple(_clean_float(value) for value in row) for row in result)


@dataclass
class Volume:
    index: str
    type: str
    material: str
    mother: str
    record: dict[str, Any]
    center: Vector
    rotation: Matrix
    half_extent: Vector | None

    @property
    def bounds(self) -> tuple[Vector, Vector] | None:
        if self.half_extent is None:
            return None
        low = tuple(self.center[i] - self.half_extent[i] for i in range(3))
        high = tuple(self.center[i] + self.half_extent[i] for i in range(3))
        return low, high  # type: ignore[return-value]

    @property
    def full_size(self) -> Vector | None:
        if self.half_extent is None:
            return None
        return tuple(2.0 * value for value in self.half_extent)  # type: ignore[return-value]


@dataclass
class ArrayInstance:
    origin: Vector
    direction: Vector


@dataclass
class DetectorModel:
    source: Path
    source_sha256: str
    inputs_sha256: str
    input_hashes: dict[str, str]
    resolved_files: list[str]
    volumes: dict[str, Volume]
    lead: Volume
    hdpe: Volume
    cavity: Volume
    target: Volume
    vessel: Volume
    acrylic: list[Volume]
    ports: list[Volume]
    interior_ptfe_borders: list[Volume]
    interior_ptfe_surfaces: list[str]
    coupling_volume: Volume
    coupling_instances: list[ArrayInstance]
    pmt_case_volume: Volume
    pmt_case_instances: list[ArrayInstance]
    pmt_housing_volume: Volume
    pmt_housing_instances: list[ArrayInstance]
    pmt_volume: Volume
    pmt_instances: list[ArrayInstance]
    pmt_z_inner: list[float]
    pmt_rho_inner: list[float]
    pmt_z_edge: list[float]
    pmt_rho_edge: list[float]
    warnings: list[str] = field(default_factory=list)


def _float_vector(value: Any, name: str, length: int = 3) -> list[float]:
    if not isinstance(value, list) or len(value) != length:
        raise SchematicError(f"{name} must be an array of length {length}")
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError) as exc:
        raise SchematicError(f"{name} must contain only numbers") from exc


def _aabb_half_extent(record: dict[str, Any], rotation: Matrix) -> Vector | None:
    volume_type = str(record.get("type", ""))
    if volume_type in {"box", "perfbox"}:
        half = _float_vector(record.get("size"), f"GEO[{record.get('index')}].size")
        return tuple(
            _clean_float(
                sum(abs(rotation[row][col]) * half[col] for col in range(3))
            )
            for row in range(3)
        )  # type: ignore[return-value]
    if volume_type == "tube":
        radius = float(record.get("r_max", 0.0))
        half_z = float(record.get("size_z", 0.0))
        return tuple(
            abs(rotation[row][2]) * half_z
            + radius * math.sqrt(rotation[row][0] ** 2 + rotation[row][1] ** 2)
            for row in range(3)
        )  # type: ignore[return-value]
    return None


def _record_index(record: dict[str, Any]) -> str:
    return str(record.get("index", ""))


def _is_gdls_port(volume: Volume) -> bool:
    """Return true only for physical Gd-LS aperture plugs.

    Optical border records may legitimately contain ``port`` in their index,
    but they are not drawable volumes.  Requiring both the Geant4 solid type
    and the active material prevents those records from leaking into the
    detector-port role used by the schematic.
    """

    return (
        "port" in volume.index.lower()
        and volume.type == "tube"
        and "gdls" in volume.material.lower()
    )


# MD default since 2026-11-09: effective R=0.50 from the MD-single-module
# paper tuned model wet050light125 (ratdb/MD/PROVENANCE.md).
TUNED_PTFE_SURFACE = "ptfe_md_tuned_r050"


def _ptfe_calibration_status(surfaces: list[str]) -> str:
    if TUNED_PTFE_SURFACE in surfaces:
        return (
            "data-tuned effective R=0.50 (MD-single-module wet050light125); "
            "installed product and thickness are unknown"
        )
    return (
        "provisional legacy response; installed product, thickness, "
        "and wet/dry reflectivity are unknown"
    )


def _is_active_interior_ptfe_border(volume: Volume, vessel: Volume) -> bool:
    if volume.type != "border" or not bool(volume.record.get("enable", 1)):
        return False
    surface = str(volume.record.get("surface", "")).lower()
    return (
        str(volume.record.get("volume2", "")) == vessel.index
        and (surface.startswith("ptfe") or "teflon" in surface)
    )


def _pick_volume(
    volumes: dict[str, Volume],
    exact: str,
    predicate: Any,
    role: str,
) -> Volume:
    if exact in volumes:
        volume = volumes[exact]
        if not predicate(volume):
            raise SchematicError(
                f"GEO[{exact}] exists but does not satisfy the {role} definition"
            )
        return volume
    candidates = [volume for volume in volumes.values() if predicate(volume)]
    if len(candidates) != 1:
        names = ", ".join(sorted(volume.index for volume in candidates)) or "none"
        raise SchematicError(
            f"cannot identify exactly one {role} volume (candidates: {names})"
        )
    return candidates[0]


def _validate_concentric(outer: Volume, inner: Volume, label: str) -> None:
    offsets = [abs(outer.center[axis] - inner.center[axis]) for axis in range(3)]
    if max(offsets) > 1e-6:
        raise SchematicError(
            f"{label} must be concentric for symmetric thickness annotations; "
            f"center offset is {tuple(_clean_float(value) for value in offsets)} mm"
        )


def _table_instances(record: dict[str, Any], table_name: str) -> list[ArrayInstance]:
    axes = []
    directions = []
    for key in ("x", "y", "z"):
        values = record.get(key)
        if not isinstance(values, list):
            raise SchematicError(f"position table {table_name!r} is missing {key}[]")
        axes.append([float(value) for value in values])
    count = len(axes[0])
    if any(len(values) != count for values in axes):
        raise SchematicError(f"position table {table_name!r} has unequal coordinate arrays")
    for key in ("dir_x", "dir_y", "dir_z"):
        values = record.get(key)
        if not isinstance(values, list) or len(values) != count:
            raise SchematicError(f"position table {table_name!r} has invalid {key}[]")
        directions.append([float(value) for value in values])
    instances = []
    for index in range(count):
        direction = tuple(directions[axis][index] for axis in range(3))
        norm = math.sqrt(sum(value * value for value in direction))
        if norm <= 0:
            raise SchematicError(f"position table {table_name!r} has a zero direction")
        instances.append(
            ArrayInstance(
                origin=tuple(axes[axis][index] for axis in range(3)),  # type: ignore[arg-type]
                direction=tuple(value / norm for value in direction),  # type: ignore[arg-type]
            )
        )
    return instances


def _instances_in_parent(
    instances: Sequence[ArrayInstance], parent: Volume
) -> list[ArrayInstance]:
    transformed = []
    for instance in instances:
        transformed.append(
            ArrayInstance(
                origin=vector_add(
                    parent.center, matrix_vector(parent.rotation, instance.origin)
                ),
                direction=matrix_vector(parent.rotation, instance.direction),
            )
        )
    return transformed


def build_detector_model(geo_path: Path, ratdb_dir: Path | None = None) -> DetectorModel:
    geo_path = geo_path.resolve()
    if not geo_path.is_file():
        raise SchematicError(f"geometry input does not exist: {geo_path}")
    ratdb_dir = (ratdb_dir or geo_path.parent).resolve()
    if not ratdb_dir.is_dir():
        raise SchematicError(f"RATDB directory does not exist: {ratdb_dir}")

    geo_records = parse_ratdb(geo_path)
    aux_records: list[dict[str, Any]] = []
    resolved_files = [str(geo_path)]
    for path in sorted(ratdb_dir.glob("*.ratdb")):
        aux_records.extend(parse_ratdb(path))
        resolved_files.append(str(path.resolve()))

    raw_geo = [record for record in geo_records if record.get("name") == "GEO"]
    if not raw_geo:
        raise SchematicError(f"no GEO records found in {geo_path}")
    by_index: dict[str, dict[str, Any]] = {}
    for record in raw_geo:
        index = _record_index(record)
        if not index:
            raise SchematicError("every GEO record must have an index")
        if index in by_index:
            raise SchematicError(f"duplicate GEO index {index!r}")
        by_index[index] = record

    volumes: dict[str, Volume] = {}
    visiting: set[str] = set()

    def resolve(index: str) -> Volume:
        if index in volumes:
            return volumes[index]
        if index in visiting:
            raise SchematicError(f"cycle in GEO mother hierarchy at {index!r}")
        if index not in by_index:
            raise SchematicError(f"unknown GEO mother/index {index!r}")
        visiting.add(index)
        record = by_index[index]
        mother = str(record.get("mother", ""))
        local_position = _float_vector(
            record.get("position", [0.0, 0.0, 0.0]), f"GEO[{index}].position"
        )
        local_rotation = rotation_matrix(record.get("rotation"))
        if mother:
            parent = resolve(mother)
            world_rotation = matrix_multiply(parent.rotation, local_rotation)
            center = vector_add(parent.center, matrix_vector(parent.rotation, local_position))
        else:
            world_rotation = local_rotation
            center = tuple(local_position)  # type: ignore[assignment]
        volume = Volume(
            index=index,
            type=str(record.get("type", "")),
            material=str(record.get("material", "")),
            mother=mother,
            record=record,
            center=center,
            rotation=world_rotation,
            half_extent=_aabb_half_extent(record, world_rotation),
        )
        volumes[index] = volume
        visiting.remove(index)
        return volume

    for index in by_index:
        resolve(index)

    lead = _pick_volume(
        volumes,
        "lead_shield",
        lambda volume: volume.material.lower() in {"lead", "pb"},
        "lead shield",
    )
    hdpe = _pick_volume(
        volumes,
        "hdpe_shield",
        lambda volume: volume.type == "box" and "hdpe" in volume.material.lower(),
        "HDPE shield",
    )
    cavity = _pick_volume(
        volumes,
        "shield_cavity",
        lambda volume: volume.mother == hdpe.index and volume.material.lower() == "air",
        "shield cavity",
    )
    target = _pick_volume(
        volumes,
        "target_GdLS",
        lambda volume: "gdls" in volume.material.lower() and volume.type == "box",
        "Gd-LS target",
    )
    vessel = _pick_volume(
        volumes,
        "stainless_vessel",
        lambda volume: "stainless" in volume.material.lower(),
        "stainless vessel",
    )
    acrylic = sorted(
        [
            volume
            for volume in volumes.values()
            if "acrylic" in volume.material.lower() and volume.type == "box"
        ],
        key=lambda volume: volume.center[0],
    )
    ports = sorted(
        [volume for volume in volumes.values() if _is_gdls_port(volume)],
        key=lambda volume: volume.center[0],
    )
    interior_ptfe_borders = sorted(
        [
            volume
            for volume in volumes.values()
            if _is_active_interior_ptfe_border(volume, vessel)
        ],
        key=lambda volume: volume.index,
    )
    interior_ptfe_surfaces = sorted(
        {
            str(volume.record.get("surface", ""))
            for volume in interior_ptfe_borders
        }
    )
    coupling = _pick_volume(
        volumes,
        "optical_coupling",
        lambda volume: volume.type == "tubearray" and "coupling" in volume.index.lower(),
        "optical coupling array",
    )
    pmt_case = _pick_volume(
        volumes,
        "h6527_magnetic_shield_case",
        lambda volume: (
            volume.type == "tubearray"
            and "magnetic" in volume.index.lower()
            and "case" in volume.index.lower()
        ),
        "H6527 magnetic-shield case array",
    )
    pmt_housing = _pick_volume(
        volumes,
        "h6527_socket_housing",
        lambda volume: (
            volume.type == "tubearray"
            and "socket" in volume.index.lower()
            and "housing" in volume.index.lower()
        ),
        "H6527 socket-housing array",
    )
    pmts = _pick_volume(
        volumes,
        "pmts",
        lambda volume: volume.type == "pmtarray",
        "PMT array",
    )
    if len(acrylic) != 2:
        raise SchematicError(f"expected two acrylic windows, found {len(acrylic)}")

    table_by_name: dict[str, dict[str, Any]] = {}
    table_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for record in aux_records:
        name = str(record.get("name", ""))
        index = str(record.get("index", ""))
        if name:
            table_by_name.setdefault(name, record)
            table_by_key[(name, index)] = record

    coupling_table_name = str(coupling.record.get("pos_table", ""))
    pmt_case_table_name = str(pmt_case.record.get("pos_table", ""))
    pmt_housing_table_name = str(pmt_housing.record.get("pos_table", ""))
    pmt_table_name = str(pmts.record.get("pos_table", ""))
    if coupling_table_name not in table_by_name:
        raise SchematicError(f"cannot resolve coupling pos_table {coupling_table_name!r}")
    if pmt_case_table_name not in table_by_name:
        raise SchematicError(
            f"cannot resolve H6527 case pos_table {pmt_case_table_name!r}"
        )
    if pmt_housing_table_name not in table_by_name:
        raise SchematicError(
            f"cannot resolve H6527 housing pos_table {pmt_housing_table_name!r}"
        )
    if pmt_table_name not in table_by_name:
        raise SchematicError(f"cannot resolve PMT pos_table {pmt_table_name!r}")
    coupling_instances = _instances_in_parent(
        _table_instances(table_by_name[coupling_table_name], coupling_table_name),
        volumes[coupling.mother],
    )
    pmt_case_instances = _instances_in_parent(
        _table_instances(
            table_by_name[pmt_case_table_name], pmt_case_table_name
        ),
        volumes[pmt_case.mother],
    )
    pmt_housing_instances = _instances_in_parent(
        _table_instances(
            table_by_name[pmt_housing_table_name], pmt_housing_table_name
        ),
        volumes[pmt_housing.mother],
    )
    # RAT PMTInfoParser defines PMTINFO positions and directions in global
    # coordinates, unlike ordinary solid-array position tables.
    pmt_instances = _table_instances(table_by_name[pmt_table_name], pmt_table_name)

    pmt_model = str(pmts.record.get("pmt_model", ""))
    pmt_record = table_by_key.get(("PMT", pmt_model))
    if pmt_record is None:
        raise SchematicError(f"cannot resolve PMT[{pmt_model}] in {ratdb_dir}")
    pmt_z_inner = _float_vector_variable(pmt_record.get("z_inner"), "PMT.z_inner")
    pmt_rho_inner = _float_vector_variable(
        pmt_record.get("rho_inner"), "PMT.rho_inner"
    )
    pmt_z_edge = _float_vector_variable(pmt_record.get("z_edge"), "PMT.z_edge")
    pmt_rho_edge = _float_vector_variable(pmt_record.get("rho_edge"), "PMT.rho_edge")
    if len(pmt_z_inner) != len(pmt_rho_inner) or len(pmt_z_inner) < 2:
        raise SchematicError("PMT z_inner/rho_inner arrays must have equal length >= 2")
    if len(pmt_z_edge) != len(pmt_rho_edge) or len(pmt_z_edge) < 2:
        raise SchematicError("PMT z_edge/rho_edge arrays must have equal length >= 2")

    warnings: list[str] = []
    for role_name, volume in (
        ("lead", lead),
        ("HDPE", hdpe),
        ("cavity", cavity),
        ("target", target),
        ("vessel", vessel),
    ):
        if volume.bounds is None:
            raise SchematicError(f"{role_name} volume {volume.index!r} has no supported bounds")
    _validate_nested(lead, hdpe, "HDPE inside lead")
    _validate_nested(hdpe, cavity, "cavity inside HDPE")
    _validate_nested(cavity, vessel, "vessel inside cavity")
    _validate_concentric(lead, hdpe, "lead and HDPE shields")
    _validate_concentric(hdpe, cavity, "HDPE shield and cavity")
    _validate_concentric(vessel, target, "stainless vessel and Gd-LS target")

    vessel_size = vessel.full_size
    acrylic_size = acrylic[0].full_size
    if vessel_size and acrylic_size:
        vessel_transverse = sorted(vessel_size)[:2]
        acrylic_transverse = sorted(acrylic_size)[1:]
        if any(abs(a - b) > 1e-6 for a, b in zip(vessel_transverse, acrylic_transverse)):
            warnings.append(
                "Acrylic transverse dimensions differ from the stainless-vessel face; "
                "the schematic uses the parsed MD.geo values."
            )

    input_hashes = {
        str(Path(path).resolve()): hashlib.sha256(Path(path).read_bytes()).hexdigest()
        for path in resolved_files
    }
    composite = hashlib.sha256()
    for name, digest in sorted(
        (Path(path).name, digest) for path, digest in input_hashes.items()
    ):
        composite.update(name.encode("utf-8"))
        composite.update(b"\0")
        composite.update(digest.encode("ascii"))
        composite.update(b"\0")
    source_hash = input_hashes[str(geo_path)]
    return DetectorModel(
        source=geo_path,
        source_sha256=source_hash,
        inputs_sha256=composite.hexdigest(),
        input_hashes=input_hashes,
        resolved_files=resolved_files,
        volumes=volumes,
        lead=lead,
        hdpe=hdpe,
        cavity=cavity,
        target=target,
        vessel=vessel,
        acrylic=acrylic,
        ports=ports,
        interior_ptfe_borders=interior_ptfe_borders,
        interior_ptfe_surfaces=interior_ptfe_surfaces,
        coupling_volume=coupling,
        coupling_instances=coupling_instances,
        pmt_case_volume=pmt_case,
        pmt_case_instances=pmt_case_instances,
        pmt_housing_volume=pmt_housing,
        pmt_housing_instances=pmt_housing_instances,
        pmt_volume=pmts,
        pmt_instances=pmt_instances,
        pmt_z_inner=pmt_z_inner,
        pmt_rho_inner=pmt_rho_inner,
        pmt_z_edge=pmt_z_edge,
        pmt_rho_edge=pmt_rho_edge,
        warnings=warnings,
    )


def _float_vector_variable(value: Any, name: str) -> list[float]:
    if not isinstance(value, list):
        raise SchematicError(f"{name} must be an array")
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError) as exc:
        raise SchematicError(f"{name} must contain only numbers") from exc


def _validate_nested(outer: Volume, inner: Volume, label: str) -> None:
    assert outer.bounds is not None and inner.bounds is not None
    outer_low, outer_high = outer.bounds
    inner_low, inner_high = inner.bounds
    if any(
        inner_low[axis] < outer_low[axis] - 1e-6
        or inner_high[axis] > outer_high[axis] + 1e-6
        for axis in range(3)
    ):
        raise SchematicError(f"invalid containment: {label}")


@dataclass(frozen=True)
class Box2D:
    x: float
    y: float
    width: float
    height: float

    @property
    def left(self) -> float:
        return self.x

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def top(self) -> float:
        return self.y

    @property
    def bottom(self) -> float:
        return self.y + self.height


@dataclass
class Primitive:
    kind: str
    data: dict[str, Any]


class Scene:
    def __init__(self, width: float, height: float, metadata: dict[str, Any]):
        self.width = width
        self.height = height
        self.metadata = metadata
        self.items: list[Primitive] = []

    def add(self, kind: str, **data: Any) -> None:
        self.items.append(Primitive(kind, data))

    def rect(self, box: Box2D, **style: Any) -> None:
        self.add("rect", box=box, **style)

    def line(self, x1: float, y1: float, x2: float, y2: float, **style: Any) -> None:
        self.add("line", x1=x1, y1=y1, x2=x2, y2=y2, **style)

    def polygon(self, points: Sequence[tuple[float, float]], **style: Any) -> None:
        self.add("polygon", points=list(points), **style)

    def circle(self, x: float, y: float, radius: float, **style: Any) -> None:
        self.add("circle", x=x, y=y, radius=radius, **style)

    def text(self, x: float, y: float, text: str, **style: Any) -> None:
        self.add("text", x=x, y=y, text=text, **style)

    def shell(self, outer: Box2D, inner: Box2D, **style: Any) -> None:
        self.add("shell", outer=outer, inner=inner, **style)


def _palette(theme: str) -> dict[str, str]:
    if theme == "grayscale":
        return {
            "page": "#F7F7F7",
            "panel": "#FFFFFF",
            "panel_border": "#C9CDD2",
            "ink": "#16191D",
            "muted": "#626A73",
            "lead": "#666A70",
            "lead_line": "#3F4348",
            "hdpe": "#C5C9CD",
            "hdpe_line": "#777D84",
            "air": "#F7F9FA",
            "steel": "#92979C",
            "gdls": "#50555A",
            "ptfe": "#FFFFFF",
            "acrylic": "#DDE0E3",
            "coupling": "#B0B4B8",
            "pmt": "#292D32",
            "glass": "#AEB3B8",
            "magnetic_case": "#555B62",
            "socket_housing": "#24282D",
            "photocathode": "#15181B",
            "white": "#FFFFFF",
        }
    return {
        "page": "#F6F8FB",
        "panel": "#FFFFFF",
        "panel_border": "#D3DAE6",
        "ink": "#172033",
        "muted": "#667085",
        "lead": "#697386",
        "lead_line": "#414B5C",
        "hdpe": "#79D2E3",
        "hdpe_line": "#168AA5",
        "air": "#F8FCFF",
        "steel": "#A6ADB8",
        "gdls": "#2F6FED",
        "ptfe": "#FFFFFF",
        "acrylic": "#C9F0FA",
        "coupling": "#F3A712",
        "pmt": "#27364F",
        "glass": "#8EC5DD",
        "magnetic_case": "#46536A",
        "socket_housing": "#202633",
        "photocathode": "#202A44",
        "white": "#FFFFFF",
    }


@dataclass(frozen=True)
class Projection:
    horizontal_axis: int
    vertical_axis: int
    center_x: float
    center_y: float
    scale: float
    horizontal_mid: float = 0.0
    vertical_mid: float = 0.0

    def point(self, horizontal: float, vertical: float) -> tuple[float, float]:
        return (
            self.center_x + (horizontal - self.horizontal_mid) * self.scale,
            self.center_y - (vertical - self.vertical_mid) * self.scale,
        )

    def volume_box(self, volume: Volume) -> Box2D:
        if volume.bounds is None:
            raise SchematicError(f"volume {volume.index!r} has no 2D bounds")
        low, high = volume.bounds
        left, bottom = self.point(low[self.horizontal_axis], low[self.vertical_axis])
        right, top = self.point(high[self.horizontal_axis], high[self.vertical_axis])
        return Box2D(min(left, right), min(top, bottom), abs(right - left), abs(bottom - top))


def _panel(scene: Scene, box: Box2D, label: str, title: str, colors: dict[str, str]) -> None:
    scene.rect(
        box,
        fill=colors["panel"],
        stroke=colors["panel_border"],
        line_width=0.8,
        radius=5.0,
    )
    scene.text(
        box.x + 12,
        box.y + 19,
        label,
        size=10.0,
        weight="bold",
        color=colors["ink"],
    )
    scene.text(
        box.x + 30,
        box.y + 19,
        title,
        size=9.4,
        weight="bold",
        color=colors["ink"],
    )


def _subtract_interval(
    start: float, end: float, cut_start: float, cut_end: float
) -> list[tuple[float, float]]:
    if cut_end <= start or cut_start >= end:
        return [(start, end)]
    pieces = []
    if cut_start > start:
        pieces.append((start, min(cut_start, end)))
    if cut_end < end:
        pieces.append((max(cut_end, start), end))
    return [(a, b) for a, b in pieces if b - a > 0.05]


def _brick_pattern(
    scene: Scene,
    outer: Box2D,
    inner: Box2D,
    brick_width: float,
    brick_height: float,
    color: str,
    phase: float = 0.0,
) -> None:
    if brick_width <= 0 or brick_height <= 0:
        return
    line_style = dict(stroke=color, line_width=0.32, opacity=0.78)
    row = 1
    y = outer.top + brick_height
    while y < outer.bottom - 0.05:
        if inner.top < y < inner.bottom:
            spans = _subtract_interval(outer.left, outer.right, inner.left, inner.right)
        else:
            spans = [(outer.left, outer.right)]
        for start, end in spans:
            scene.line(start, y, end, y, **line_style)
        y += brick_height
        row += 1

    row_index = 0
    row_top = outer.top
    while row_top < outer.bottom - 0.05:
        row_bottom = min(row_top + brick_height, outer.bottom)
        offset = outer.left + phase + (
            0.5 * brick_width if row_index % 2 else 0.0
        )
        start_index = math.floor((outer.left - offset) / brick_width) - 1
        x = offset + start_index * brick_width
        while x < outer.right:
            if outer.left + 0.05 < x < outer.right - 0.05:
                if inner.left < x < inner.right:
                    spans = _subtract_interval(row_top, row_bottom, inner.top, inner.bottom)
                else:
                    spans = [(row_top, row_bottom)]
                for start, end in spans:
                    scene.line(x, start, x, end, **line_style)
            x += brick_width
        row_top = row_bottom
        row_index += 1


def _dimension_horizontal(
    scene: Scene,
    x1: float,
    x2: float,
    y: float,
    label: str,
    colors: dict[str, str],
) -> None:
    color = colors["muted"]
    scene.line(x1, y - 4, x1, y + 4, stroke=color, line_width=0.55)
    scene.line(x2, y - 4, x2, y + 4, stroke=color, line_width=0.55)
    scene.line(x1, y, x2, y, stroke=color, line_width=0.55)
    arrow = 4.2
    scene.polygon([(x1, y), (x1 + arrow, y - 2.2), (x1 + arrow, y + 2.2)], fill=color)
    scene.polygon([(x2, y), (x2 - arrow, y - 2.2), (x2 - arrow, y + 2.2)], fill=color)
    scene.text(
        (x1 + x2) / 2,
        y - 4.5,
        label,
        size=7.4,
        anchor="middle",
        color=color,
    )


def _dimension_vertical(
    scene: Scene,
    x: float,
    y1: float,
    y2: float,
    label: str,
    colors: dict[str, str],
) -> None:
    color = colors["muted"]
    scene.line(x - 4, y1, x + 4, y1, stroke=color, line_width=0.55)
    scene.line(x - 4, y2, x + 4, y2, stroke=color, line_width=0.55)
    scene.line(x, y1, x, y2, stroke=color, line_width=0.55)
    arrow = 4.2
    scene.polygon([(x, y1), (x - 2.2, y1 + arrow), (x + 2.2, y1 + arrow)], fill=color)
    scene.polygon([(x, y2), (x - 2.2, y2 - arrow), (x + 2.2, y2 - arrow)], fill=color)
    scene.text(
        x + 5.5,
        (y1 + y2) / 2,
        label,
        size=7.4,
        anchor="middle",
        rotate=-90,
        color=color,
    )


def _format_dimension(value: float) -> str:
    rounded = round(value)
    return str(int(rounded)) if abs(value - rounded) < 1e-6 else f"{value:.1f}"


def _full_dimensions(volume: Volume) -> list[float]:
    if volume.full_size is None:
        raise SchematicError(f"volume {volume.index!r} has no dimensions")
    return [float(value) for value in volume.full_size]


def _pmt_polygon(
    model: DetectorModel,
    instance: ArrayInstance,
    projection: Projection,
) -> list[tuple[float, float]]:
    h = projection.horizontal_axis
    v = projection.vertical_axis
    direction_h = instance.direction[h]
    direction_v = instance.direction[v]
    if abs(direction_h) < 0.9 or abs(direction_v) > 1e-6:
        raise SchematicError("publication layout currently requires axial PMTs")
    physical_upper = []
    physical_lower = []
    for axial, radius in zip(model.pmt_z_edge, model.pmt_rho_edge):
        center_h = instance.origin[h] + direction_h * axial
        center_v = instance.origin[v]
        physical_upper.append(projection.point(center_h, center_v + radius))
        physical_lower.append(projection.point(center_h, center_v - radius))
    return physical_upper + list(reversed(physical_lower))


def _instance_box(
    instance: ArrayInstance,
    projection: Projection,
    axial_half: float,
    radius: float,
) -> Box2D:
    h = projection.horizontal_axis
    v = projection.vertical_axis
    center_h = instance.origin[h]
    center_v = instance.origin[v]
    half_h = abs(instance.direction[h]) * axial_half
    left, bottom = projection.point(center_h - half_h, center_v - radius)
    right, top = projection.point(center_h + half_h, center_v + radius)
    return Box2D(min(left, right), min(top, bottom), abs(right - left), abs(bottom - top))


def _array_radii(volume: Volume) -> tuple[float, float]:
    """Return and validate the inner/outer radii of an annular solid array."""

    inner = float(volume.record.get("r_min", 0.0))
    outer = float(volume.record.get("r_max", 0.0))
    if inner < 0.0 or outer <= inner:
        raise SchematicError(
            f"GEO[{volume.index}] must satisfy 0 <= r_min < r_max"
        )
    return inner, outer


def _instance_axial_interval(
    instance: ArrayInstance,
    horizontal_axis: int,
    vertical_axis: int,
    axial_half: float,
) -> tuple[float, float]:
    """Return an axial-array instance interval in physical coordinates."""

    direction_h = instance.direction[horizontal_axis]
    direction_v = instance.direction[vertical_axis]
    if abs(direction_h) < 0.9 or abs(direction_v) > 1e-6:
        raise SchematicError("publication layout currently requires axial solid arrays")
    half_h = abs(direction_h) * axial_half
    center_h = instance.origin[horizontal_axis]
    return center_h - half_h, center_h + half_h


def _instance_annulus_boxes(
    instance: ArrayInstance,
    projection: Projection,
    axial_half: float,
    inner_radius: float,
    outer_radius: float,
) -> tuple[Box2D, Box2D]:
    """Project an axial annulus as its two longitudinal section walls."""

    interval = _instance_axial_interval(
        instance,
        projection.horizontal_axis,
        projection.vertical_axis,
        axial_half,
    )
    center_v = instance.origin[projection.vertical_axis]
    x0, _ = projection.point(interval[0], center_v)
    x1, _ = projection.point(interval[1], center_v)
    left, right = sorted((x0, x1))

    def radial_box(low: float, high: float) -> Box2D:
        _, y0 = projection.point(interval[0], center_v + low)
        _, y1 = projection.point(interval[0], center_v + high)
        top, bottom = sorted((y0, y1))
        return Box2D(left, top, right - left, bottom - top)

    return (
        radial_box(inner_radius, outer_radius),
        radial_box(-outer_radius, -inner_radius),
    )


def _ptfe_source_volumes(model: DetectorModel) -> set[str]:
    """Physical volumes whose vessel-facing boundary uses the PTFE surface."""

    return {
        str(border.record.get("volume1", ""))
        for border in model.interior_ptfe_borders
    }


def _draw_longitudinal_ptfe_surface(
    scene: Scene,
    model: DetectorModel,
    projection: Projection,
    target_box: Box2D,
    color: str,
) -> None:
    """Draw the zero-thickness PTFE boundary without closing the apertures."""

    sources = _ptfe_source_volumes(model)
    style = {"stroke": color, "line_width": 1.25, "dash": [3.0, 2.0]}
    if model.target.index in sources:
        scene.line(target_box.left, target_box.top, target_box.right, target_box.top, **style)
        scene.line(
            target_box.left,
            target_box.bottom,
            target_box.right,
            target_box.bottom,
            **style,
        )

        aperture_radius_values = model.vessel.record.get("r_hole", [0.0])
        aperture_radius = float(aperture_radius_values[0])
        center_vertical = model.vessel.center[projection.vertical_axis]
        _, aperture_top = projection.point(0.0, center_vertical + aperture_radius)
        _, aperture_bottom = projection.point(0.0, center_vertical - aperture_radius)
        aperture_top, aperture_bottom = sorted((aperture_top, aperture_bottom))
        for boundary_x in (target_box.left, target_box.right):
            scene.line(
                boundary_x,
                target_box.top,
                boundary_x,
                aperture_top,
                **style,
            )
            scene.line(
                boundary_x,
                aperture_bottom,
                boundary_x,
                target_box.bottom,
                **style,
            )

    # The two short horizontal segments show the PTFE-coated aperture bore.
    for port in model.ports:
        if port.index not in sources or port.bounds is None:
            continue
        port_box = projection.volume_box(port)
        scene.line(port_box.left, port_box.top, port_box.right, port_box.top, **style)
        scene.line(
            port_box.left,
            port_box.bottom,
            port_box.right,
            port_box.bottom,
            **style,
        )


def build_scene(
    model: DetectorModel,
    title: str,
    theme: str,
    brick_seams: str,
    long_axis: str,
    vertical_axis: str,
) -> Scene:
    if long_axis == vertical_axis:
        raise SchematicError("long and vertical axes must be different")
    h_axis = AXIS_INDEX[long_axis]
    v_axis = AXIS_INDEX[vertical_axis]
    transverse_axis = next(axis for axis in range(3) if axis not in {h_axis, v_axis})
    transverse_name = next(name for name, axis in AXIS_INDEX.items() if axis == transverse_axis)
    colors = _palette(theme)
    case_inner_radius, case_outer_radius = _array_radii(model.pmt_case_volume)
    housing_inner_radius, housing_outer_radius = _array_radii(
        model.pmt_housing_volume
    )
    case_half_length = float(model.pmt_case_volume.record.get("size_z", 0.0))
    housing_half_length = float(
        model.pmt_housing_volume.record.get("size_z", 0.0)
    )
    glass_diameter = 2.0 * max(model.pmt_rho_edge)
    active_diameter = 2.0 * max(model.pmt_rho_inner)
    assembly_diameter = 2.0 * case_outer_radius
    metadata = {
        "title": title,
        "source": model.source.name,
        "source_sha256": model.source_sha256,
        "inputs_sha256": model.inputs_sha256,
        "input_hashes": [
            {"file": name, "sha256": digest}
            for name, digest in sorted(
                (Path(path).name, digest)
                for path, digest in model.input_hashes.items()
            )
        ],
        "resolved_files": [Path(path).name for path in model.resolved_files],
        "brick_seams": "schematic-only" if brick_seams == "schematic" else "none",
        "axes": {"long": long_axis, "vertical": vertical_axis, "transverse": transverse_name},
        "optical_surfaces": {
            "interior_ptfe": model.interior_ptfe_surfaces,
            "geometric_thickness_mm": 0.0,
            "calibration_status": _ptfe_calibration_status(model.interior_ptfe_surfaces),
            "exterior_steel": "bare stainless fallback",
        },
        "h6527_assembly": {
            "assembly_outer_diameter_mm": assembly_diameter,
            "glass_envelope_diameter_mm": glass_diameter,
            "photocathode_minimum_diameter_mm": active_diameter,
            "magnetic_case_wall_mm": case_outer_radius - case_inner_radius,
            "magnetic_case_axial_length_mm": 2.0 * case_half_length,
            "socket_housing_outer_diameter_mm": 2.0 * housing_outer_radius,
            "socket_housing_axial_length_mm": 2.0 * housing_half_length,
            "magnetic_case_instances": [
                asdict(instance) for instance in model.pmt_case_instances
            ],
            "socket_housing_instances": [
                asdict(instance) for instance in model.pmt_housing_instances
            ],
            "axial_mapping_status": (
                "simplified cylindrical mapping of the manufacturer outline"
            ),
            "surface_status": (
                f"{model.pmt_case_volume.record.get('surface', 'unspecified')}; "
                "optical finish is a provisional transport proxy"
            ),
        },
    }
    scene = Scene(PAGE_WIDTH, PAGE_HEIGHT, metadata)
    scene.rect(Box2D(0, 0, PAGE_WIDTH, PAGE_HEIGHT), fill=colors["page"])
    scene.text(30, 30, title, size=18, weight="bold", color=colors["ink"])
    scene.text(
        30,
        49,
        "Geometry-derived vector schematic | dimensions in mm",
        size=8.5,
        color=colors["muted"],
    )

    main_panel = Box2D(28, 68, 785.9, 258)
    cross_panel = Box2D(28, 338, 238, 222)
    detail_panel = Box2D(278, 338, 337, 222)
    summary_panel = Box2D(627, 338, 186.9, 222)
    _panel(
        scene,
        main_panel,
        "A",
        f"Longitudinal section ({long_axis}-{vertical_axis}, {transverse_name}=0)",
        colors,
    )
    _panel(
        scene,
        cross_panel,
        "B",
        f"Central transverse section ({transverse_name}-{vertical_axis})",
        colors,
    )
    _panel(scene, detail_panel, "C", "Optical-interface detail", colors)
    _panel(scene, summary_panel, "", "Geometry summary", colors)

    if model.interior_ptfe_surfaces:
        ptfe_surface_label = ", ".join(model.interior_ptfe_surfaces)
        scene.text(
            main_panel.right - 12,
            main_panel.y + 31,
            "Provisional PTFE optical surface (zero geometric thickness; "
            "product/thickness unknown)",
            size=6.3,
            weight="bold",
            anchor="end",
            color=colors["ink"],
        )
        scene.text(
            main_panel.right - 12,
            main_panel.y + 41,
            ("Tuned table: " if TUNED_PTFE_SURFACE in model.interior_ptfe_surfaces else "Legacy table: ")
            + ptfe_surface_label
            + (
                "; R=0.50 wet/dry (paper-tuned)"
                if TUNED_PTFE_SURFACE in model.interior_ptfe_surfaces
                else "; wet/dry uncalibrated"
            )
            + " | exterior steel: bare stainless fallback",
            size=6.1,
            anchor="end",
            color=colors["muted"],
        )

    assert model.lead.bounds is not None
    lead_low, lead_high = model.lead.bounds
    physical_width = lead_high[h_axis] - lead_low[h_axis]
    physical_height = lead_high[v_axis] - lead_low[v_axis]
    main_scale = min(716.0 / physical_width, 151.0 / physical_height)
    main_projection = Projection(
        h_axis,
        v_axis,
        main_panel.x + main_panel.width / 2,
        188.0,
        main_scale,
        (lead_low[h_axis] + lead_high[h_axis]) / 2,
        (lead_low[v_axis] + lead_high[v_axis]) / 2,
    )
    lead_box = main_projection.volume_box(model.lead)
    hdpe_box = main_projection.volume_box(model.hdpe)
    cavity_box = main_projection.volume_box(model.cavity)
    scene.shell(
        lead_box,
        hdpe_box,
        fill=colors["lead"],
        stroke=colors["lead_line"],
        line_width=0.9,
    )
    scene.shell(
        hdpe_box,
        cavity_box,
        fill=colors["hdpe"],
        stroke=colors["hdpe_line"],
        line_width=0.85,
    )
    scene.rect(cavity_box, fill=colors["air"], stroke=colors["panel_border"], line_width=0.45)
    if brick_seams == "schematic":
        _brick_pattern(
            scene,
            lead_box,
            hdpe_box,
            200.0 * main_scale,
            100.0 * main_scale,
            colors["lead_line"],
        )
        _brick_pattern(
            scene,
            hdpe_box,
            cavity_box,
            200.0 * main_scale,
            100.0 * main_scale,
            colors["hdpe_line"],
            phase=100.0 * main_scale,
        )

    scene.line(
        cavity_box.left + 2,
        main_projection.point(0, 0)[1],
        cavity_box.right - 2,
        main_projection.point(0, 0)[1],
        stroke=colors["panel_border"],
        line_width=0.45,
        dash=[4, 3],
    )

    for instance in model.pmt_instances:
        scene.polygon(
            _pmt_polygon(model, instance, main_projection),
            fill=colors["glass"],
            stroke=colors["ink"],
            line_width=0.7,
        )
    for instance in model.pmt_case_instances:
        for wall in _instance_annulus_boxes(
            instance,
            main_projection,
            case_half_length,
            case_inner_radius,
            case_outer_radius,
        ):
            scene.rect(
                wall,
                fill=colors["magnetic_case"],
                stroke=colors["ink"],
                line_width=0.55,
            )
    for instance in model.pmt_housing_instances:
        for wall in _instance_annulus_boxes(
            instance,
            main_projection,
            housing_half_length,
            housing_inner_radius,
            housing_outer_radius,
        ):
            scene.rect(
                wall,
                fill=colors["socket_housing"],
                stroke=colors["ink"],
                line_width=0.55,
            )

    vessel_box = main_projection.volume_box(model.vessel)
    target_box = main_projection.volume_box(model.target)
    scene.rect(vessel_box, fill=colors["steel"], stroke=colors["ink"], line_width=0.65)
    scene.rect(target_box, fill=colors["gdls"], stroke=colors["ink"], line_width=0.55)
    for port in model.ports:
        if port.bounds is not None:
            scene.rect(main_projection.volume_box(port), fill=colors["gdls"], stroke="none")
    for window in model.acrylic:
        scene.rect(
            main_projection.volume_box(window),
            fill=colors["acrylic"],
            stroke=colors["hdpe_line"],
            line_width=0.5,
        )
    coupling_radius = float(model.coupling_volume.record.get("r_max", 0.0))
    coupling_half = float(model.coupling_volume.record.get("size_z", 0.0))
    for instance in model.coupling_instances:
        scene.rect(
            _instance_box(instance, main_projection, coupling_half, coupling_radius),
            fill=colors["coupling"],
            stroke=colors["ink"],
            line_width=0.35,
        )
    if model.interior_ptfe_surfaces:
        _draw_longitudinal_ptfe_surface(
            scene,
            model,
            main_projection,
            target_box,
            colors["ptfe"],
        )

    lead_size = _full_dimensions(model.lead)
    hdpe_size = _full_dimensions(model.hdpe)
    cavity_size = _full_dimensions(model.cavity)
    target_size = _full_dimensions(model.target)
    lead_thickness = [
        (lead_size[axis] - hdpe_size[axis]) / 2.0 for axis in range(3)
    ]
    hdpe_thickness = [
        (hdpe_size[axis] - cavity_size[axis]) / 2.0 for axis in range(3)
    ]
    pmt_model_name = str(model.pmt_volume.record.get("pmt_model", "PMT"))
    pmt_model_label = pmt_model_name.upper()
    scene.text(
        lead_box.left + 8,
        lead_box.top + 12,
        f"Lead  {_format_dimension(lead_thickness[v_axis])} mm",
        size=6.9,
        weight="bold",
        color=colors["white"],
    )
    scene.text(
        hdpe_box.left + 8,
        hdpe_box.top + 12,
        f"HDPE  {_format_dimension(hdpe_thickness[v_axis])} mm",
        size=6.9,
        weight="bold",
        color=colors["ink"],
    )
    scene.text(
        cavity_box.right - 7,
        cavity_box.top + 11,
        f"{model.cavity.material.replace('_', ' ')} cavity",
        size=6.7,
        anchor="end",
        color=colors["muted"],
    )
    scene.text(
        target_box.x + target_box.width / 2,
        target_box.y + target_box.height / 2 + 2.7,
        "Gd-loaded liquid scintillator",
        size=7.3,
        weight="bold",
        anchor="middle",
        color=colors["white"],
    )
    pmt_label_x, pmt_label_y = main_projection.point(
        model.pmt_instances[-1].origin[h_axis]
        + model.pmt_instances[-1].direction[h_axis] * min(model.pmt_z_edge),
        72,
    )
    scene.text(
        pmt_label_x,
        pmt_label_y,
        f"{pmt_model_label} assembly (Ø{_format_dimension(assembly_diameter)} case)",
        size=6.7,
        anchor="middle",
        color=colors["ink"],
    )
    overall_y = lead_box.bottom + 18
    _dimension_horizontal(
        scene,
        lead_box.left,
        lead_box.right,
        overall_y,
        f"{_format_dimension(lead_size[h_axis])} mm",
        colors,
    )
    _dimension_vertical(
        scene,
        lead_box.right + 14,
        lead_box.top,
        lead_box.bottom,
        f"{_format_dimension(lead_size[v_axis])} mm",
        colors,
    )
    axis_origin_x = main_panel.right - 54
    axis_origin_y = main_panel.bottom - 20
    scene.line(axis_origin_x, axis_origin_y, axis_origin_x + 24, axis_origin_y, stroke=colors["ink"], line_width=0.8)
    scene.polygon(
        [(axis_origin_x + 24, axis_origin_y), (axis_origin_x + 19, axis_origin_y - 2.3), (axis_origin_x + 19, axis_origin_y + 2.3)],
        fill=colors["ink"],
    )
    scene.line(axis_origin_x, axis_origin_y, axis_origin_x, axis_origin_y - 24, stroke=colors["ink"], line_width=0.8)
    scene.polygon(
        [(axis_origin_x, axis_origin_y - 24), (axis_origin_x - 2.3, axis_origin_y - 19), (axis_origin_x + 2.3, axis_origin_y - 19)],
        fill=colors["ink"],
    )
    scene.text(axis_origin_x + 28, axis_origin_y + 2.5, long_axis, size=7, weight="bold", color=colors["ink"])
    scene.text(axis_origin_x - 2, axis_origin_y - 29, vertical_axis, size=7, weight="bold", anchor="middle", color=colors["ink"])

    # Panel B: true-scale central transverse section.
    cross_width = lead_size[transverse_axis]
    cross_height = lead_size[v_axis]
    cross_scale = min(154.0 / cross_width, 154.0 / cross_height)
    cross_projection = Projection(
        transverse_axis,
        v_axis,
        cross_panel.x + 105,
        cross_panel.y + 112,
        cross_scale,
        model.lead.center[transverse_axis],
        model.lead.center[v_axis],
    )
    cross_lead = cross_projection.volume_box(model.lead)
    cross_hdpe = cross_projection.volume_box(model.hdpe)
    cross_cavity = cross_projection.volume_box(model.cavity)
    cross_vessel = cross_projection.volume_box(model.vessel)
    cross_target = cross_projection.volume_box(model.target)
    scene.shell(cross_lead, cross_hdpe, fill=colors["lead"], stroke=colors["lead_line"], line_width=0.8)
    scene.shell(cross_hdpe, cross_cavity, fill=colors["hdpe"], stroke=colors["hdpe_line"], line_width=0.75)
    scene.rect(cross_cavity, fill=colors["air"], stroke=colors["panel_border"], line_width=0.4)
    if brick_seams == "schematic":
        _brick_pattern(scene, cross_lead, cross_hdpe, 200 * cross_scale, 100 * cross_scale, colors["lead_line"])
        _brick_pattern(scene, cross_hdpe, cross_cavity, 200 * cross_scale, 100 * cross_scale, colors["hdpe_line"], phase=100 * cross_scale)
    scene.rect(cross_vessel, fill=colors["steel"], stroke=colors["ink"], line_width=0.65)
    scene.rect(cross_target, fill=colors["gdls"], stroke=colors["ink"], line_width=0.5)
    if model.target.index in _ptfe_source_volumes(model):
        scene.rect(
            cross_target,
            fill="none",
            stroke=colors["ptfe"],
            line_width=1.25,
            dash=[3.0, 2.0],
        )
    scene.text(
        cross_target.x + cross_target.width / 2,
        cross_target.y + cross_target.height / 2 - 1,
        "Gd-LS",
        size=7.4,
        weight="bold",
        anchor="middle",
        color=colors["white"],
    )
    scene.text(
        cross_target.x + cross_target.width / 2,
        cross_target.y + cross_target.height / 2 + 9,
        f"{_format_dimension(target_size[transverse_axis])} x {_format_dimension(target_size[v_axis])}",
        size=6.2,
        anchor="middle",
        color=colors["white"],
    )
    _dimension_horizontal(
        scene,
        cross_lead.left,
        cross_lead.right,
        cross_lead.bottom + 13,
        f"{_format_dimension(cross_width)} mm",
        colors,
    )
    scene.text(cross_lead.left + 3, cross_lead.top + 10, "Pb", size=6.3, weight="bold", color=colors["white"])
    scene.text(cross_hdpe.left + 3, cross_hdpe.top + 10, "HDPE", size=6.0, weight="bold", color=colors["ink"])

    # Panel C: deliberately enlarged axial interfaces, including the passive
    # H6527 assembly solids.  Radial proportions are shared by the aperture,
    # gel, glass, active face, magnetic case, and socket housing; the axial
    # direction is enlarged to make the 2 mm gel and 0.8 mm case legible.
    vessel_thickness = float(model.vessel.record.get("thickness", 0.0))
    aperture_radius_values = model.vessel.record.get("r_hole", [0.0])
    aperture_diameter = 2.0 * float(aperture_radius_values[0])
    acrylic_axis_thickness = sum(
        _full_dimensions(window)[h_axis] for window in model.acrylic
    ) / len(model.acrylic)
    acrylic_full_size = _full_dimensions(model.acrylic[0])
    acrylic_transverse = [
        acrylic_full_size[axis] for axis in range(3) if axis != h_axis
    ]
    coupling_thickness = 2.0 * coupling_half
    pmt_diameter = glass_diameter
    detail_cy = detail_panel.y + 112
    detail_top = detail_cy - 53
    detail_bottom = detail_cy + 53
    aperture_top = detail_cy - 40
    aperture_bottom = detail_cy + 40
    x_scint_0, x_steel_0, x_steel_1 = 292, 371, 388
    x_acrylic_1, x_coupling_1, x_pmt_1 = 430, 443, 599
    scene.rect(
        Box2D(
            x_scint_0,
            aperture_top,
            x_steel_1 - x_scint_0,
            aperture_bottom - aperture_top,
        ),
        fill=colors["gdls"],
        stroke=colors["ink"],
        line_width=0.55,
    )
    scene.rect(
        Box2D(
            x_steel_0,
            detail_top,
            x_steel_1 - x_steel_0,
            detail_bottom - detail_top,
        ),
        fill=colors["steel"],
        stroke=colors["ink"],
        line_width=0.55,
    )
    scene.rect(
        Box2D(
            x_steel_0,
            aperture_top,
            x_steel_1 - x_steel_0,
            aperture_bottom - aperture_top,
        ),
        fill=colors["gdls"],
        stroke="none",
    )
    scene.rect(
        Box2D(
            x_steel_1,
            detail_top,
            x_acrylic_1 - x_steel_1,
            detail_bottom - detail_top,
        ),
        fill=colors["acrylic"],
        stroke=colors["hdpe_line"],
        line_width=0.55,
    )

    radial_scale = (aperture_bottom - aperture_top) / aperture_diameter
    coupling_half_pixels = coupling_radius * radial_scale
    coupling_y0 = detail_cy - coupling_half_pixels
    coupling_y1 = detail_cy + coupling_half_pixels
    scene.rect(
        Box2D(
            x_acrylic_1,
            coupling_y0,
            x_coupling_1 - x_acrylic_1,
            coupling_y1 - coupling_y0,
        ),
        fill=colors["coupling"],
        stroke=colors["ink"],
        line_width=0.45,
    )

    detail_pmt = max(model.pmt_instances, key=lambda item: item.origin[h_axis])
    pmt_positions = [
        detail_pmt.origin[h_axis] + detail_pmt.direction[h_axis] * axial
        for axial in model.pmt_z_edge
    ]
    outward_sign = 1.0 if detail_pmt.origin[h_axis] >= 0.0 else -1.0
    pmt_front = min(pmt_positions) if outward_sign > 0.0 else max(pmt_positions)
    pmt_span = max(pmt_positions) - min(pmt_positions)
    if pmt_span <= 0.0:
        raise SchematicError("H6527 PMT profile must have a positive axial span")
    detail_axial_scale = (x_pmt_1 - x_coupling_1) / pmt_span

    def detail_x(physical_h: float) -> float:
        distance = outward_sign * (physical_h - pmt_front)
        return x_coupling_1 + distance * detail_axial_scale

    pmt_upper = []
    pmt_lower = []
    for physical_h, radius in zip(pmt_positions, model.pmt_rho_edge):
        x = detail_x(physical_h)
        pmt_upper.append((x, detail_cy - radius * radial_scale))
        pmt_lower.append((x, detail_cy + radius * radial_scale))
    scene.polygon(
        pmt_upper + list(reversed(pmt_lower)),
        fill=colors["glass"],
        stroke=colors["ink"],
        line_width=0.65,
    )

    detail_case = max(
        model.pmt_case_instances, key=lambda item: item.origin[h_axis]
    )
    detail_housing = max(
        model.pmt_housing_instances, key=lambda item: item.origin[h_axis]
    )

    def draw_detail_annulus(
        instance: ArrayInstance,
        half_length: float,
        inner_radius: float,
        outer_radius: float,
        fill: str,
    ) -> tuple[float, float]:
        physical_interval = _instance_axial_interval(
            instance, h_axis, v_axis, half_length
        )
        x0, x1 = sorted(detail_x(value) for value in physical_interval)
        outer_pixels = outer_radius * radial_scale
        inner_pixels = inner_radius * radial_scale
        for box in (
            Box2D(x0, detail_cy - outer_pixels, x1 - x0, outer_pixels - inner_pixels),
            Box2D(x0, detail_cy + inner_pixels, x1 - x0, outer_pixels - inner_pixels),
        ):
            scene.rect(box, fill=fill, stroke=colors["ink"], line_width=0.55)
        return x0, x1

    case_detail_x = draw_detail_annulus(
        detail_case,
        case_half_length,
        case_inner_radius,
        case_outer_radius,
        colors["magnetic_case"],
    )
    housing_detail_x = draw_detail_annulus(
        detail_housing,
        housing_half_length,
        housing_inner_radius,
        housing_outer_radius,
        colors["socket_housing"],
    )

    # The modeled inner front face is the minimum-120-mm photocathode region.
    active_surface_h = (
        detail_pmt.origin[h_axis]
        + detail_pmt.direction[h_axis] * max(model.pmt_z_inner)
    )
    active_half_pixels = max(model.pmt_rho_inner) * radial_scale
    active_x = detail_x(active_surface_h)
    scene.line(
        active_x,
        detail_cy - active_half_pixels,
        active_x,
        detail_cy + active_half_pixels,
        stroke=colors["photocathode"],
        line_width=1.8,
    )

    if model.target.index in _ptfe_source_volumes(model):
        ptfe_detail_style = {
            "stroke": colors["ptfe"],
            "line_width": 1.25,
            "dash": [3.0, 2.0],
        }
        scene.line(
            x_steel_0,
            detail_top,
            x_steel_0,
            aperture_top,
            **ptfe_detail_style,
        )
        scene.line(
            x_steel_0,
            aperture_bottom,
            x_steel_0,
            detail_bottom,
            **ptfe_detail_style,
        )
    scene.text(
        (x_scint_0 + x_steel_0) / 2,
        detail_top - 8,
        "Gd-LS",
        size=6.8,
        weight="bold",
        anchor="middle",
        color=colors["ink"],
    )
    scene.text(
        (x_steel_0 + x_steel_1) / 2,
        detail_top - 8,
        "steel",
        size=6.5,
        anchor="middle",
        color=colors["ink"],
    )
    scene.text(
        (x_steel_1 + x_acrylic_1) / 2,
        detail_top - 8,
        "acrylic",
        size=6.5,
        anchor="middle",
        color=colors["ink"],
    )
    coupling_material_label = (
        "RTV27905 gel"
        if model.coupling_volume.material == "optical_gel_rtv27905"
        else model.coupling_volume.material.replace("_", " ")
    )
    scene.text(
        (x_acrylic_1 + x_coupling_1) / 2,
        detail_top - 8,
        coupling_material_label,
        size=4.2,
        anchor="middle",
        color=colors["ink"],
    )
    scene.text(
        (x_coupling_1 + x_pmt_1) / 2,
        detail_top - 8,
        f"{pmt_model_label} glass + external assembly",
        size=6.2,
        weight="bold",
        anchor="middle",
        color=colors["ink"],
    )
    scene.text(
        sum(case_detail_x) / 2,
        detail_top + 9,
        "magnetic case",
        size=5.1,
        anchor="middle",
        color=colors["muted"],
    )
    scene.text(
        sum(housing_detail_x) / 2,
        detail_cy - housing_outer_radius * radial_scale - 5,
        "socket housing",
        size=5.1,
        anchor="middle",
        color=colors["muted"],
    )
    dimension_y = detail_bottom + 15
    _dimension_horizontal(
        scene,
        x_steel_0,
        x_steel_1,
        dimension_y,
        f"{_format_dimension(vessel_thickness)}",
        colors,
    )
    _dimension_horizontal(
        scene,
        x_steel_1,
        x_acrylic_1,
        dimension_y,
        f"{_format_dimension(acrylic_axis_thickness)}",
        colors,
    )
    _dimension_horizontal(
        scene,
        x_acrylic_1,
        x_coupling_1,
        dimension_y,
        f"{_format_dimension(coupling_thickness)}",
        colors,
    )
    scene.text(
        detail_panel.x + detail_panel.width / 2,
        detail_panel.bottom - 24,
        "Aperture/gel Ø"
        + _format_dimension(aperture_diameter)
        + "; acrylic "
        + " × ".join(_format_dimension(value) for value in acrylic_transverse)
        + f" | H6527 assembly Ø{_format_dimension(assembly_diameter)}",
        size=5.8,
        anchor="middle",
        color=colors["muted"],
    )
    scene.text(
        detail_panel.x + detail_panel.width / 2,
        detail_panel.bottom - 10,
        f"Glass Ø{_format_dimension(glass_diameter)}; active ≥Ø"
        f"{_format_dimension(active_diameter)}; case t="
        f"{_format_dimension(case_outer_radius - case_inner_radius)} × "
        f"{_format_dimension(2.0 * case_half_length)}; socket length "
        f"{_format_dimension(2.0 * housing_half_length)} | surface provisional",
        size=5.45,
        slant="italic",
        anchor="middle",
        color=colors["muted"],
    )

    # Summary panel: dimensions are all model-derived, not copied constants.
    summary_x = summary_panel.x + 13
    summary_y = summary_panel.y + 39
    scene.text(
        summary_panel.right - 13,
        summary_panel.y + 19,
        "x / y / z (mm)",
        size=5.6,
        anchor="end",
        color=colors["muted"],
    )
    entries = [
        ("lead", colors["lead"], lead_size),
        ("HDPE", colors["hdpe"], hdpe_size),
        (f"{model.cavity.material.replace('_', ' ')} cavity", colors["air"], cavity_size),
        ("Gd-LS", colors["gdls"], target_size),
    ]
    for label, fill, dimensions in entries:
        scene.rect(Box2D(summary_x, summary_y - 8, 13, 9), fill=fill, stroke=colors["ink"], line_width=0.35)
        scene.text(summary_x + 19, summary_y, label, size=6.8, weight="bold", color=colors["ink"])
        scene.text(
            summary_x + 19,
            summary_y + 10,
            " x ".join(_format_dimension(value) for value in dimensions),
            size=6.3,
            color=colors["muted"],
        )
        summary_y += 29
    pmt_length = max(model.pmt_z_edge) - min(model.pmt_z_edge)
    scene.rect(
        Box2D(summary_x, summary_y - 8, 13, 9),
        fill=colors["magnetic_case"],
        stroke=colors["ink"],
        line_width=0.35,
    )
    scene.text(
        summary_x + 19,
        summary_y,
        f"{pmt_model_label} assembly (x{len(model.pmt_instances)})",
        size=6.8,
        weight="bold",
        color=colors["ink"],
    )
    scene.text(
        summary_x + 19,
        summary_y + 10,
        f"Ø{_format_dimension(assembly_diameter)} × {_format_dimension(pmt_length)}; "
        f"glass Ø{_format_dimension(pmt_diameter)}; active ≥Ø"
        f"{_format_dimension(active_diameter)}",
        size=5.75,
        color=colors["muted"],
    )
    summary_y += 30
    scene.line(summary_x, summary_y - 5, summary_panel.right - 13, summary_y - 5, stroke=colors["panel_border"], line_width=0.5)
    lead_thickness_text = " / ".join(_format_dimension(value) for value in lead_thickness)
    hdpe_thickness_text = " / ".join(_format_dimension(value) for value in hdpe_thickness)
    if max(lead_thickness) - min(lead_thickness) < 1e-6:
        lead_thickness_text = _format_dimension(lead_thickness[0])
    if max(hdpe_thickness) - min(hdpe_thickness) < 1e-6:
        hdpe_thickness_text = _format_dimension(hdpe_thickness[0])
    scene.text(summary_x, summary_y + 7, f"Pb thickness: {lead_thickness_text} mm", size=6.5, color=colors["ink"])
    scene.text(summary_x, summary_y + 18, f"HDPE thickness: {hdpe_thickness_text} mm", size=6.5, color=colors["ink"])
    scene.text(summary_x, summary_y + 29, f"Steel wall: {_format_dimension(vessel_thickness)} mm", size=6.5, color=colors["ink"])

    footer_y = 579
    footer_note = (
        "Brick face 200 x 100 mm, depth 50 mm (schematic only); transport geometry is homogeneous."
        if brick_seams == "schematic"
        else "Shielding is modeled and rendered as continuous homogeneous layers."
    )
    scene.text(
        30,
        footer_y,
        footer_note,
        size=6.3,
        weight="bold",
        color=colors["muted"],
    )
    scene.text(
        PAGE_WIDTH - 30,
        footer_y,
        f"{model.source.name} | inputs SHA-256 {model.inputs_sha256[:12]}",
        size=6.1,
        anchor="end",
        color=colors["muted"],
    )
    return scene


def _svg_style(data: dict[str, Any], *, include_fill: bool = True) -> str:
    attrs: list[str] = []
    if include_fill:
        attrs.append(f'fill="{html.escape(str(data.get("fill", "none")))}"')
    stroke = data.get("stroke", "none")
    attrs.append(f'stroke="{html.escape(str(stroke))}"')
    if stroke != "none":
        attrs.append(f'stroke-width="{_num(float(data.get("line_width", 1.0)))}"')
        attrs.append('stroke-linejoin="round"')
        attrs.append('stroke-linecap="round"')
    opacity = float(data.get("opacity", 1.0))
    if opacity < 0.9999:
        attrs.append(f'opacity="{_num(opacity)}"')
    dash = data.get("dash")
    if dash:
        attrs.append('stroke-dasharray="' + " ".join(_num(float(v)) for v in dash) + '"')
    return " ".join(attrs)


def _num(value: float) -> str:
    if abs(value) < 5e-7:
        value = 0.0
    return f"{value:.3f}".rstrip("0").rstrip(".")


def render_svg(scene: Scene) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="297mm" height="210mm" '
            f'viewBox="0 0 {_num(scene.width)} {_num(scene.height)}" role="img">'
        ),
        f"  <title>{html.escape(str(scene.metadata['title']))}</title>",
        "  <desc>Publication schematic generated from RATDB geometry; all artwork is vector.</desc>",
        "  <metadata>" + html.escape(json.dumps(scene.metadata, sort_keys=True)) + "</metadata>",
        "  <g font-family=\"DejaVu Sans, Noto Sans CJK KR, sans-serif\">",
    ]
    for item in scene.items:
        data = item.data
        if item.kind == "rect":
            box: Box2D = data["box"]
            radius = float(data.get("radius", 0.0))
            lines.append(
                f'    <rect x="{_num(box.x)}" y="{_num(box.y)}" width="{_num(box.width)}" '
                f'height="{_num(box.height)}" rx="{_num(radius)}" {_svg_style(data)}/>'
            )
        elif item.kind == "line":
            lines.append(
                f'    <line x1="{_num(data["x1"])}" y1="{_num(data["y1"])}" '
                f'x2="{_num(data["x2"])}" y2="{_num(data["y2"])}" '
                f'{_svg_style(data, include_fill=False)}/>'
            )
        elif item.kind == "polygon":
            points = " ".join(f"{_num(x)},{_num(y)}" for x, y in data["points"])
            lines.append(f'    <polygon points="{points}" {_svg_style(data)}/>')
        elif item.kind == "circle":
            lines.append(
                f'    <circle cx="{_num(data["x"])}" cy="{_num(data["y"])}" '
                f'r="{_num(data["radius"])}" {_svg_style(data)}/>'
            )
        elif item.kind == "shell":
            outer: Box2D = data["outer"]
            inner: Box2D = data["inner"]
            path = (
                f"M {_num(outer.left)} {_num(outer.top)} H {_num(outer.right)} "
                f"V {_num(outer.bottom)} H {_num(outer.left)} Z "
                f"M {_num(inner.left)} {_num(inner.top)} H {_num(inner.right)} "
                f"V {_num(inner.bottom)} H {_num(inner.left)} Z"
            )
            lines.append(
                f'    <path d="{path}" fill-rule="evenodd" {_svg_style(data)}/>'
            )
        elif item.kind == "text":
            text_value = str(data["text"])
            anchor = {"start": "start", "middle": "middle", "end": "end"}.get(
                str(data.get("anchor", "start")), "start"
            )
            transform = ""
            if float(data.get("rotate", 0.0)):
                transform = (
                    f' transform="rotate({_num(float(data["rotate"]))} '
                    f'{_num(data["x"])} {_num(data["y"])})"'
                )
            lines.append(
                f'    <text x="{_num(data["x"])}" y="{_num(data["y"])}" '
                f'font-size="{_num(float(data.get("size", 8.0)))}" '
                f'font-weight="{html.escape(str(data.get("weight", "normal")))}" '
                f'font-style="{html.escape(str(data.get("slant", "normal")))}" '
                f'font-family="{html.escape(_svg_font_family(text_value))}" '
                f'text-anchor="{anchor}" fill="{html.escape(str(data.get("color", "#000000")))}"'
                f'{transform}>{html.escape(text_value)}</text>'
            )
        else:
            raise SchematicError(f"unknown scene primitive {item.kind!r}")
    lines.extend(["  </g>", "</svg>", ""])
    return "\n".join(lines)


def _load_cairo() -> Any:
    try:
        import cairo  # type: ignore

        return cairo
    except ImportError:
        try:
            import cairocffi as cairo  # type: ignore

            return cairo
        except ImportError as exc:
            raise SchematicError(
                "PDF output requires PyCairo or cairocffi; run "
                "simulation/setup_schematic.sh or request --format svg"
            ) from exc


def _rgb(color: str) -> tuple[float, float, float]:
    if not color.startswith("#") or len(color) != 7:
        raise SchematicError(f"unsupported color {color!r}")
    return tuple(int(color[index : index + 2], 16) / 255.0 for index in (1, 3, 5))  # type: ignore[return-value]


def _rounded_rectangle(ctx: Any, box: Box2D, radius: float) -> None:
    radius = min(radius, box.width / 2, box.height / 2)
    if radius <= 0:
        ctx.rectangle(box.x, box.y, box.width, box.height)
        return
    kappa = 0.5522847498
    ctx.new_sub_path()
    ctx.move_to(box.x + radius, box.y)
    ctx.line_to(box.right - radius, box.y)
    ctx.curve_to(box.right - radius + kappa * radius, box.y, box.right, box.y + radius - kappa * radius, box.right, box.y + radius)
    ctx.line_to(box.right, box.bottom - radius)
    ctx.curve_to(box.right, box.bottom - radius + kappa * radius, box.right - radius + kappa * radius, box.bottom, box.right - radius, box.bottom)
    ctx.line_to(box.x + radius, box.bottom)
    ctx.curve_to(box.x + radius - kappa * radius, box.bottom, box.x, box.bottom - radius + kappa * radius, box.x, box.bottom - radius)
    ctx.line_to(box.x, box.y + radius)
    ctx.curve_to(box.x, box.y + radius - kappa * radius, box.x + radius - kappa * radius, box.y, box.x + radius, box.y)
    ctx.close_path()


def _cairo_source(ctx: Any, color: str, opacity: float = 1.0) -> None:
    red, green, blue = _rgb(color)
    ctx.set_source_rgba(red, green, blue, opacity)


def _cairo_fill_stroke(ctx: Any, cairo: Any, data: dict[str, Any]) -> None:
    fill = str(data.get("fill", "none"))
    stroke = str(data.get("stroke", "none"))
    opacity = float(data.get("opacity", 1.0))
    if fill != "none":
        _cairo_source(ctx, fill, opacity)
        if stroke != "none":
            ctx.fill_preserve()
        else:
            ctx.fill()
    if stroke != "none":
        _cairo_source(ctx, stroke, opacity)
        ctx.set_line_width(float(data.get("line_width", 1.0)))
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        dash = data.get("dash")
        ctx.set_dash([float(value) for value in dash] if dash else [])
        ctx.stroke()
        ctx.set_dash([])


def _contains_cjk(text: str) -> bool:
    return any(
        "\u2e80" <= char <= "\u9fff"
        or "\u3040" <= char <= "\u30ff"
        or "\uac00" <= char <= "\ud7af"
        for char in text
    )


def _pdf_font_family(text: str) -> str:
    return "Noto Sans CJK KR" if _contains_cjk(text) else "DejaVu Sans"


def _svg_font_family(text: str) -> str:
    if _contains_cjk(text):
        return "Noto Sans CJK KR"
    return "DejaVu Sans"


def render_pdf(scene: Scene, destination: Path) -> None:
    cairo = _load_cairo()
    surface = cairo.PDFSurface(str(destination), scene.width, scene.height)
    if hasattr(surface, "restrict_to_version") and hasattr(cairo, "PDF_VERSION_1_5"):
        surface.restrict_to_version(cairo.PDF_VERSION_1_5)
    if hasattr(surface, "set_metadata"):
        surface.set_metadata(cairo.PDF_METADATA_TITLE, str(scene.metadata["title"]))
        surface.set_metadata(cairo.PDF_METADATA_CREATOR, "MD RATDB schematic renderer")
        surface.set_metadata(cairo.PDF_METADATA_SUBJECT, json.dumps(scene.metadata, sort_keys=True))
    ctx = cairo.Context(surface)
    for item in scene.items:
        data = item.data
        ctx.save()
        if item.kind == "rect":
            _rounded_rectangle(ctx, data["box"], float(data.get("radius", 0.0)))
            _cairo_fill_stroke(ctx, cairo, data)
        elif item.kind == "line":
            ctx.move_to(data["x1"], data["y1"])
            ctx.line_to(data["x2"], data["y2"])
            _cairo_fill_stroke(ctx, cairo, {**data, "fill": "none"})
        elif item.kind == "polygon":
            points = data["points"]
            if points:
                ctx.move_to(*points[0])
                for point in points[1:]:
                    ctx.line_to(*point)
                ctx.close_path()
                _cairo_fill_stroke(ctx, cairo, data)
        elif item.kind == "circle":
            ctx.arc(data["x"], data["y"], data["radius"], 0, 2 * math.pi)
            _cairo_fill_stroke(ctx, cairo, data)
        elif item.kind == "shell":
            outer: Box2D = data["outer"]
            inner: Box2D = data["inner"]
            ctx.rectangle(outer.x, outer.y, outer.width, outer.height)
            ctx.rectangle(inner.x, inner.y, inner.width, inner.height)
            ctx.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
            _cairo_fill_stroke(ctx, cairo, data)
        elif item.kind == "text":
            weight = cairo.FONT_WEIGHT_BOLD if data.get("weight") == "bold" else cairo.FONT_WEIGHT_NORMAL
            slant = cairo.FONT_SLANT_ITALIC if data.get("slant") == "italic" else cairo.FONT_SLANT_NORMAL
            text_value = str(data["text"])
            ctx.select_font_face(_pdf_font_family(text_value), slant, weight)
            ctx.set_font_size(float(data.get("size", 8.0)))
            _cairo_source(ctx, str(data.get("color", "#000000")))
            x, y = float(data["x"]), float(data["y"])
            rotation = math.radians(float(data.get("rotate", 0.0)))
            ctx.translate(x, y)
            if rotation:
                ctx.rotate(rotation)
            extents = ctx.text_extents(text_value)
            x_advance = extents.x_advance if hasattr(extents, "x_advance") else extents[4]
            anchor = data.get("anchor", "start")
            offset = -x_advance / 2 if anchor == "middle" else (-x_advance if anchor == "end" else 0)
            ctx.move_to(offset, 0)
            ctx.show_text(text_value)
        else:
            raise SchematicError(f"unknown scene primitive {item.kind!r}")
        ctx.restore()
    ctx.show_page()
    surface.finish()


def model_summary(model: DetectorModel) -> dict[str, Any]:
    def volume_dict(volume: Volume) -> dict[str, Any]:
        return {
            "index": volume.index,
            "type": volume.type,
            "material": volume.material,
            "mother": volume.mother,
            "center_mm": list(volume.center),
            "full_size_mm": list(volume.full_size) if volume.full_size else None,
            "bounds_mm": [list(vector) for vector in volume.bounds] if volume.bounds else None,
        }

    def annular_array_dict(volume: Volume) -> dict[str, Any]:
        inner, outer = _array_radii(volume)
        return {
            **volume_dict(volume),
            "inner_radius_mm": inner,
            "outer_radius_mm": outer,
            "axial_half_length_mm": float(volume.record.get("size_z", 0.0)),
            "surface": str(volume.record.get("surface", "")),
        }

    case_inner, case_outer = _array_radii(model.pmt_case_volume)
    housing_inner, housing_outer = _array_radii(model.pmt_housing_volume)

    return {
        "source": str(model.source),
        "source_sha256": model.source_sha256,
        "inputs_sha256": model.inputs_sha256,
        "input_hashes": model.input_hashes,
        "resolved_files": model.resolved_files,
        "roles": {
            "lead": volume_dict(model.lead),
            "hdpe": volume_dict(model.hdpe),
            "cavity": volume_dict(model.cavity),
            "target": volume_dict(model.target),
            "vessel": volume_dict(model.vessel),
            "acrylic": [volume_dict(volume) for volume in model.acrylic],
            "coupling": volume_dict(model.coupling_volume),
            "h6527_magnetic_shield_case": annular_array_dict(
                model.pmt_case_volume
            ),
            "h6527_socket_housing": annular_array_dict(
                model.pmt_housing_volume
            ),
            "pmts": volume_dict(model.pmt_volume),
        },
        "instances": {
            "coupling": [asdict(instance) for instance in model.coupling_instances],
            "h6527_magnetic_shield_case": [
                asdict(instance) for instance in model.pmt_case_instances
            ],
            "h6527_socket_housing": [
                asdict(instance) for instance in model.pmt_housing_instances
            ],
            "pmts": [asdict(instance) for instance in model.pmt_instances],
        },
        "pmt_profile_mm": {
            "z_inner": model.pmt_z_inner,
            "rho_inner": model.pmt_rho_inner,
            "z_edge": model.pmt_z_edge,
            "rho_edge": model.pmt_rho_edge,
        },
        "h6527_assembly": {
            "outer_diameter_mm": 2.0 * case_outer,
            "glass_envelope_diameter_mm": 2.0 * max(model.pmt_rho_edge),
            "photocathode_minimum_diameter_mm": 2.0 * max(model.pmt_rho_inner),
            "overall_length_mm": max(model.pmt_z_edge) - min(model.pmt_z_edge),
            "magnetic_case_wall_mm": case_outer - case_inner,
            "magnetic_case_length_mm": 2.0
            * float(model.pmt_case_volume.record.get("size_z", 0.0)),
            "socket_housing_outer_diameter_mm": 2.0 * housing_outer,
            "socket_housing_clearance_radius_mm": housing_inner,
            "socket_housing_length_mm": 2.0
            * float(model.pmt_housing_volume.record.get("size_z", 0.0)),
            "axial_mapping_status": (
                "simplified cylindrical mapping of the manufacturer outline"
            ),
            "surface_status": (
                f"{model.pmt_case_volume.record.get('surface', 'unspecified')}; "
                "optical finish is a provisional transport proxy"
            ),
        },
        "optical_surfaces": {
            "interior_ptfe": {
                "surfaces": model.interior_ptfe_surfaces,
                "border_indices": [
                    border.index for border in model.interior_ptfe_borders
                ],
                "volume_pairs": [
                    {
                        "volume1": str(border.record.get("volume1", "")),
                        "volume2": str(border.record.get("volume2", "")),
                    }
                    for border in model.interior_ptfe_borders
                ],
                "geometric_thickness_mm": 0.0,
                "calibration_status": (
                    "provisional legacy response; installed product, thickness, "
                    "and wet/dry reflectivity are unknown"
                ),
            },
            "exterior_steel": "bare stainless fallback",
        },
        "warnings": model.warnings,
    }


def _preflight_destinations(
    destinations: Sequence[Path], model: DetectorModel, force: bool
) -> None:
    resolved = [path.resolve() for path in destinations]
    if len(set(resolved)) != len(resolved):
        raise SchematicError("output destinations must be distinct")
    input_paths = {Path(path).resolve() for path in model.resolved_files}
    collisions = [path for path in resolved if path in input_paths]
    if collisions:
        raise SchematicError(
            "refusing to overwrite geometry/RATDB input: "
            + ", ".join(str(path) for path in collisions)
        )
    invalid = [
        path
        for path in destinations
        if os.path.lexists(path) and not path.is_file()
    ]
    if invalid:
        raise SchematicError(
            "output destination is not a regular file: "
            + ", ".join(str(path) for path in invalid)
        )
    existing = [path for path in destinations if os.path.lexists(path)]
    if existing and not force:
        raise SchematicError(
            "output exists (use --force): "
            + ", ".join(str(path) for path in existing)
        )


def _write_outputs(payloads: Sequence[tuple[str, Path, Any]]) -> None:
    staged: list[tuple[Path, Path]] = []
    operations: list[dict[str, Any]] = []
    preserve_backups = False
    current_umask = os.umask(0)
    os.umask(current_umask)
    output_mode = 0o666 & ~current_umask
    try:
        for kind, destination, payload in payloads:
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=f".{destination.name}.tmp.", dir=destination.parent
            )
            os.close(descriptor)
            temporary = Path(temporary_name)
            staged.append((temporary, destination))
            if kind == "text":
                temporary.write_text(str(payload), encoding="utf-8", newline="\n")
            elif kind == "pdf":
                render_pdf(payload, temporary)
            else:
                raise SchematicError(f"unknown output payload kind {kind!r}")
            temporary.chmod(output_mode)

        for ordinal, (temporary, destination) in enumerate(staged):
            backup: Path | None = None
            if os.path.lexists(destination):
                descriptor, backup_name = tempfile.mkstemp(
                    prefix=f".{destination.name}.backup.{ordinal}.",
                    dir=destination.parent,
                )
                os.close(descriptor)
                backup = Path(backup_name)
            operation = {
                "destination": destination,
                "backup": backup,
                "backed_up": False,
                "installed": False,
            }
            operations.append(operation)
            if backup is not None:
                os.replace(destination, backup)
                operation["backed_up"] = True
            os.replace(temporary, destination)
            operation["installed"] = True
    except BaseException as exc:
        # From this point onward an old destination may exist only as a
        # sidecar. Keep every such backup unless the entire rollback succeeds,
        # including when another interrupt arrives during rollback itself.
        preserve_backups = True
        rollback_errors: list[str] = []
        for operation in reversed(operations):
            destination = operation["destination"]
            backup = operation["backup"]
            try:
                if operation["backed_up"]:
                    os.replace(backup, destination)
                    operation["backed_up"] = False
                elif operation["installed"]:
                    destination.unlink(missing_ok=True)
            except BaseException as rollback_exc:
                rollback_errors.append(
                    f"{destination}: {type(rollback_exc).__name__}: {rollback_exc}"
                )
        if rollback_errors:
            preserved = [
                str(operation["backup"])
                for operation in operations
                if operation["backed_up"]
                and operation["backup"] is not None
                and os.path.lexists(operation["backup"])
            ]
            preserved_text = (
                "; preserved backups: " + ", ".join(preserved)
                if preserved
                else ""
            )
            raise SchematicError(
                f"cannot write schematic output: {exc}; rollback incomplete: "
                + "; ".join(rollback_errors)
                + preserved_text
            ) from exc
        preserve_backups = False
        if not isinstance(exc, Exception):
            raise
        if isinstance(exc, SchematicError):
            raise
        if isinstance(exc, OSError):
            raise SchematicError(f"cannot write schematic output: {exc}") from exc
        raise SchematicError(f"cannot render schematic output: {exc}") from exc
    finally:
        for temporary, _ in staged:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as cleanup_exc:
                print(
                    f"schematic: warning: cannot remove temporary file "
                    f"{temporary}: {cleanup_exc}",
                    file=sys.stderr,
                )
        if not preserve_backups:
            for operation in operations:
                backup = operation["backup"]
                if backup is not None:
                    try:
                        backup.unlink(missing_ok=True)
                    except OSError as cleanup_exc:
                        print(
                            f"schematic: warning: cannot remove backup file "
                            f"{backup}: {cleanup_exc}",
                            file=sys.stderr,
                        )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Generate an A4-landscape publication schematic from the MD RATDB geometry. "
            "SVG and PDF remain vector artwork."
        )
    )
    parser.add_argument("geometry", type=Path, help="input MD.geo file")
    parser.add_argument(
        "-o",
        "--output-prefix",
        type=Path,
        help=(
            "output path without extension "
            "(default: results/simulation/schematics/<input>_schematic)"
        ),
    )
    parser.add_argument(
        "--ratdb-dir",
        type=Path,
        help="directory containing referenced PMTINFO/PMT tables (default: input directory)",
    )
    parser.add_argument("--format", choices=("svg", "pdf", "both"), default="both")
    parser.add_argument("--theme", choices=("color", "grayscale"), default="color")
    parser.add_argument(
        "--brick-seams",
        choices=("schematic", "none"),
        default="schematic",
        help="renderer-only 200 x 100 mm face-joint decoration; never changes geometry",
    )
    parser.add_argument("--long-axis", choices=("x", "y", "z"), default="x")
    parser.add_argument("--vertical-axis", choices=("x", "y", "z"), default="z")
    parser.add_argument("--title", default="MD detector and passive shielding")
    parser.add_argument("--dump-model", type=Path, help="also write resolved geometry as JSON")
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="parse and validate without producing artwork",
    )
    parser.add_argument("--force", action="store_true", help="replace existing outputs")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        model = build_detector_model(args.geometry, args.ratdb_dir)
        for warning in model.warnings:
            print(f"schematic: warning: {warning}", file=sys.stderr)
        summary = model_summary(model)
        dump_path = args.dump_model.resolve() if args.dump_model else None
        formats: tuple[str, ...] = ()
        output_paths: list[Path] = []
        scene: Scene | None = None
        if not args.validate_only:
            output_prefix = args.output_prefix
            if output_prefix is None:
                output_prefix = (
                    Path.cwd()
                    / "results"
                    / "simulation"
                    / "schematics"
                    / f"{args.geometry.stem}_schematic"
                )
            output_prefix = output_prefix.resolve()
            if output_prefix.suffix.lower() in {".svg", ".pdf"}:
                raise SchematicError("--output-prefix must not include .svg or .pdf")
            formats = ("svg", "pdf") if args.format == "both" else (args.format,)
            output_paths = [
                Path(f"{output_prefix}.{extension}") for extension in formats
            ]

        destinations = ([dump_path] if dump_path else []) + output_paths
        _preflight_destinations(destinations, model, args.force)

        if not args.validate_only:
            scene = build_scene(
                model,
                title=args.title,
                theme=args.theme,
                brick_seams=args.brick_seams,
                long_axis=args.long_axis,
                vertical_axis=args.vertical_axis,
            )
            if "pdf" in formats:
                _load_cairo()

        try:
            for destination in destinations:
                destination.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise SchematicError(f"cannot create output directory: {exc}") from exc

        payloads: list[tuple[str, Path, Any]] = []
        if dump_path:
            payloads.append(
                ("text", dump_path, json.dumps(summary, indent=2, sort_keys=True) + "\n")
            )
        if scene is not None:
            for extension, path in zip(formats, output_paths):
                if extension == "svg":
                    payloads.append(("text", path, render_svg(scene)))
                else:
                    payloads.append(("pdf", path, scene))
        _write_outputs(payloads)

        if args.validate_only:
            print(
                f"Validated {len(model.volumes)} GEO volumes, "
                f"{len(model.coupling_instances)} coupling instances, and "
                f"{len(model.pmt_instances)} PMTs from {model.source}"
            )
            return 0
        for path in output_paths:
            print(path)
        return 0
    except SchematicError as exc:
        print(f"schematic: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
