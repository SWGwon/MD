#!/usr/bin/env python3
"""Compile and run the ROOT-only data/MC systematic-grid analyzer.

The wrapper deliberately uses only the Python standard library.  It accepts the
JSON manifest produced by an MC scan and normalizes common field-name variants
to the analyzer's small TSV interchange format.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
SOURCE = SCRIPT_DIR / "analyze_data_mc_systematics.cpp"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Cs-calibrate and Co-validate every MC optical-systematics point"
    )
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument(
        "--grid-manifest",
        "--scan-manifest",
        "--scan-summary",
        dest="grid_manifest",
        type=Path,
        help="generic grid JSON, optical-scan run_manifest.json, or summary.json",
    )
    inputs.add_argument("--grid-tsv", type=Path, help="normalized grid TSV")
    parser.add_argument(
        "--cs-data",
        type=Path,
        default=REPO_ROOT / "data/final_module/optical_gel/Cs137_1hr_prod.root",
    )
    parser.add_argument(
        "--co-data",
        type=Path,
        default=REPO_ROOT / "data/final_module/optical_gel/Co60_1hr_prod.root",
    )
    parser.add_argument(
        "--background",
        type=Path,
        default=REPO_ROOT / "data/final_module/optical_gel/background_1hr_prod.root",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=REPO_ROOT / "results/data_mc/systematics/latest"
    )
    parser.add_argument("--bin-width", type=float, default=2.0)
    parser.add_argument("--fit-qlo", type=float, default=0.20)
    parser.add_argument("--fit-qhi", type=float, default=0.98)
    parser.add_argument("--npe-per-charge", type=float, default=0.003047797883)
    parser.add_argument("--cs-xmax", type=float, default=800.0)
    parser.add_argument("--co-xmax", type=float, default=1500.0)
    parser.add_argument(
        "--absolute-ratio-tolerance",
        type=float,
        default=0.20,
        help="pilot |s-1| band used before frozen-Co ranking (default: 0.20)",
    )
    parser.add_argument("--keep-normalized-grid", action="store_true")
    return parser.parse_args()


def first(mapping: dict, names: tuple[str, ...]):
    for name in names:
        if name in mapping and mapping[name] not in (None, ""):
            return mapping[name]
    return None


def source_path(row: dict, source: str):
    if source == "cs":
        aliases = ("cs137_root", "cs_root", "Cs137_root", "Cs137", "cs137")
    else:
        aliases = ("co60_root", "co_root", "Co60_root", "Co60", "co60")
    found = first(row, aliases)
    for container_name in ("roots", "root_files", "outputs", "files"):
        container = row.get(container_name)
        if found is None and isinstance(container, dict):
            found = first(container, aliases)
    if isinstance(found, dict):
        found = first(found, ("root", "path", "output"))
    return found


def resolved_path(value, base: Path) -> str:
    candidate = Path(str(value))
    if not candidate.is_absolute():
        candidate = base / candidate
    return str(candidate.resolve())


def flatten_metadata(prefix: str, payload, destination: dict[str, str]) -> None:
    if not isinstance(payload, dict):
        return
    for key, value in payload.items():
        name = f"{prefix}_{key}"
        if isinstance(value, (dict, list)):
            destination[name] = json.dumps(
                value, sort_keys=True, separators=(",", ":")
            )
        elif value is None:
            destination[name] = ""
        else:
            destination[name] = str(value)


def normalize_scan_run_manifest(document: dict, path: Path) -> list[dict[str, str]]:
    """Group the scan runner's one-source run records into point pairs."""
    grouped: dict[str, dict] = {}
    accepted_status = {"complete", "skipped_complete"}
    for run in document["runs"]:
        if not isinstance(run, dict):
            continue
        point = run.get("point")
        source = run.get("source")
        output = run.get("output")
        status = run.get("status")
        if point is None or source not in {"Cs137", "Co60"} or output is None:
            continue
        if status not in accepted_status:
            continue
        output_path = Path(resolved_path(output, path.parent))
        # A stale "complete" record must never silently enter an analysis.
        if not output_path.is_file() or output_path.stat().st_size == 0:
            continue
        point_group = grouped.setdefault(str(point), {"runs": {}})
        if source in point_group["runs"]:
            raise ValueError(f"Duplicate completed {point}/{source} run")
        point_group["runs"][source] = run

    rows: list[dict[str, str]] = []
    for point, group in grouped.items():
        runs = group["runs"]
        if set(runs) != {"Cs137", "Co60"}:
            continue
        cs = runs["Cs137"]
        co = runs["Co60"]
        row = {
            "model_id": point,
            "description": f"optical scan point {point}",
            "cs137_root": resolved_path(cs["output"], path.parent),
            "co60_root": resolved_path(co["output"], path.parent),
            "run_events_per_source": str(cs.get("events", "")),
            "run_cs_seed": str(cs.get("seed", "")),
            "run_co_seed": str(co.get("seed", "")),
        }
        parameters_file = cs.get("parameters_file") or co.get("parameters_file")
        if parameters_file:
            parameters_path = Path(resolved_path(parameters_file, path.parent))
            if parameters_path.is_file():
                with parameters_path.open(encoding="utf-8") as stream:
                    parameters_document = json.load(stream)
                flatten_metadata("param", parameters_document.get("parameters"), row)
                flatten_metadata("derived", parameters_document.get("derived"), row)
        rows.append(row)
    if not rows:
        complete_sources = sum(
            isinstance(run, dict) and run.get("status") in accepted_status
            for run in document["runs"]
        )
        raise ValueError(
            "Scan run_manifest has no complete Cs137/Co60 point pair "
            f"({complete_sources} completed source records found)"
        )
    return rows


def normalize_scan_summary(document: dict, path: Path) -> list[dict[str, str]]:
    """Recover point ROOT pairs from optical_scan.py's summary.json."""
    rows: list[dict[str, str]] = []
    metric_names = {
        "point",
        "cs_mc_p90_pe",
        "co_mc_p90_pe",
        "cs_data_over_mc_scale",
        "co_predicted_p90_nominal_npe",
        "co_data_p90_nominal_npe",
        "co_fractional_residual",
        "cs_selected_fraction",
        "co_selected_fraction",
        "cs_pmt1_over_pmt0_mean",
        "co_pmt1_over_pmt0_mean",
    }
    for raw in document["rows"]:
        if not isinstance(raw, dict) or not raw.get("point"):
            continue
        point = str(raw["point"])
        cs_root = source_path(raw, "cs") or path.parent / point / "Cs137.root"
        co_root = source_path(raw, "co") or path.parent / point / "Co60.root"
        cs_path = Path(resolved_path(cs_root, path.parent))
        co_path = Path(resolved_path(co_root, path.parent))
        if not cs_path.is_file() or not co_path.is_file():
            raise ValueError(f"Summary point {point} is missing its Cs137/Co60 ROOT pair")
        row = {
            "model_id": point,
            "description": f"optical scan summary point {point}",
            "cs137_root": str(cs_path),
            "co60_root": str(co_path),
        }
        for key, value in raw.items():
            prefix = "summary" if key in metric_names else "param"
            flatten_metadata(prefix, {key: value}, row)
        rows.append(row)
    if not rows:
        raise ValueError("Scan summary contains no analyzable point rows")
    return rows


def normalize_manifest(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    path = path.resolve()
    with path.open(encoding="utf-8") as stream:
        document = json.load(stream)
    if (
        isinstance(document, dict)
        and isinstance(document.get("runs"), list)
        and any(isinstance(run, dict) and "source" in run for run in document["runs"])
    ):
        rows = normalize_scan_run_manifest(document, path)
        metadata_keys = sorted(
            {key for row in rows for key in row if key not in {
                "model_id", "description", "cs137_root", "co60_root"
            }}
        )
        return rows, metadata_keys
    if isinstance(document, dict) and isinstance(document.get("rows"), list):
        rows = normalize_scan_summary(document, path)
        metadata_keys = sorted(
            {key for row in rows for key in row if key not in {
                "model_id", "description", "cs137_root", "co60_root"
            }}
        )
        return rows, metadata_keys
    if isinstance(document, list):
        variants = document
    elif isinstance(document, dict):
        variants = first(document, ("models", "variants", "grid", "points"))
        if variants is None and source_path(document, "cs") and source_path(document, "co"):
            variants = [document]
    else:
        variants = None
    if not isinstance(variants, list) or not variants:
        raise ValueError(
            "Manifest must contain a non-empty models/variants/grid/points/runs list"
        )

    rows: list[dict[str, str]] = []
    metadata_keys: set[str] = set()
    for index, raw in enumerate(variants):
        if not isinstance(raw, dict):
            raise ValueError(f"Manifest variant {index} is not an object")
        model_id = first(raw, ("model_id", "variant_id", "id", "name", "key"))
        cs_root = source_path(raw, "cs")
        co_root = source_path(raw, "co")
        if model_id is None or cs_root is None or co_root is None:
            raise ValueError(
                f"Variant {index} needs an id plus Cs137 and Co60 ROOT paths"
            )
        description = first(raw, ("description", "label", "title")) or str(model_id)
        params = first(raw, ("params", "parameters", "settings", "optical_parameters"))
        if params is None:
            params = {}
        if not isinstance(params, dict):
            params = {"parameters": params}
        row = {
            "model_id": str(model_id),
            "description": str(description),
            "cs137_root": resolved_path(cs_root, path.parent),
            "co60_root": resolved_path(co_root, path.parent),
        }
        for key, value in params.items():
            metadata_key = f"param_{key}"
            metadata_keys.add(metadata_key)
            if isinstance(value, (dict, list)):
                row[metadata_key] = json.dumps(value, sort_keys=True, separators=(",", ":"))
            elif value is None:
                row[metadata_key] = ""
            else:
                row[metadata_key] = str(value)
        rows.append(row)
    return rows, sorted(metadata_keys)


def write_grid(path: Path, rows: list[dict[str, str]], metadata: list[str]) -> None:
    fields = ["model_id", "description", "cs137_root", "co60_root", *metadata]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fields})


def build_binary() -> Path:
    stat = SOURCE.stat()
    cache = Path(tempfile.gettempdir()) / (
        f"md_data_mc_systematics_{os.getuid()}_{stat.st_mtime_ns}_{stat.st_size}"
    )
    if cache.exists():
        return cache
    cflags = shlex.split(
        subprocess.check_output(["root-config", "--cflags"], text=True).strip()
    )
    libs = shlex.split(
        subprocess.check_output(["root-config", "--libs"], text=True).strip()
    )
    command = [
        "g++",
        "-std=c++17",
        "-O2",
        "-Wall",
        "-Wextra",
        "-Wpedantic",
        *cflags,
        str(SOURCE),
        *libs,
        "-o",
        str(cache),
    ]
    subprocess.run(command, check=True)
    return cache


def main() -> int:
    args = parse_args()
    args.output_dir = args.output_dir.resolve()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.grid_manifest:
        rows, metadata = normalize_manifest(args.grid_manifest)
        normalized = args.output_dir / "normalized_grid.tsv"
        write_grid(normalized, rows, metadata)
        grid = normalized
    else:
        grid = args.grid_tsv.resolve()

    binary = build_binary()
    command = [
        str(binary),
        "--grid",
        str(grid),
        "--cs-data",
        str(args.cs_data.resolve()),
        "--co-data",
        str(args.co_data.resolve()),
        "--background",
        str(args.background.resolve()),
        "--output",
        str(args.output_dir),
        "--bin-width",
        str(args.bin_width),
        "--fit-qlo",
        str(args.fit_qlo),
        "--fit-qhi",
        str(args.fit_qhi),
        "--npe-per-charge",
        str(args.npe_per_charge),
        "--cs-xmax",
        str(args.cs_xmax),
        "--co-xmax",
        str(args.co_xmax),
        "--absolute-ratio-tolerance",
        str(args.absolute_ratio_tolerance),
    ]
    subprocess.run(command, check=True)
    if args.grid_manifest and not args.keep_normalized_grid:
        # Keep it by default in the results for provenance; this flag remains for CLI
        # compatibility and intentionally has no destructive behavior.
        pass
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
