#!/usr/bin/env python3
"""Validate two independent equal-stat Cs grids and compare raw MC templates."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
SOURCE = HERE / "compare_mc_seed_closure.cpp"
FIT_WRAPPER = HERE / "run_template_fit.py"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_fit_wrapper():
    spec = importlib.util.spec_from_file_location("template_fit_wrapper", FIT_WRAPPER)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load template-fit provenance validator")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compile_comparator(binary: Path) -> list[str]:
    compiler = shutil.which(os.environ.get("CXX", "g++"))
    root_config = shutil.which("root-config")
    if not compiler or not root_config:
        raise RuntimeError("g++/root-config missing; source simulation/env.sh first")
    flags = subprocess.check_output([root_config, "--cflags"], text=True).split()
    libraries = subprocess.check_output([root_config, "--libs"], text=True).split()
    command = [
        compiler,
        "-std=c++17",
        "-O2",
        "-Wall",
        "-Wextra",
        "-pedantic",
        *flags,
        str(SOURCE),
        "-o",
        str(binary),
        *libraries,
    ]
    subprocess.run(command, check=True)
    return command


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed1-manifest", action="append", type=Path, required=True)
    parser.add_argument("--seed2-manifest", action="append", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    arguments = parser.parse_args()

    output = arguments.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    validator = load_fit_wrapper()
    seed1_manifests = [validator.checked_file(path) for path in arguments.seed1_manifest]
    seed2_manifests = [validator.checked_file(path) for path in arguments.seed2_manifest]
    seed1_grid = output / "seed1_grid.tsv"
    seed2_grid = output / "seed2_grid.tsv"
    seed1_rows, seed1_metadata = validator.normalize_grid(seed1_manifests, seed1_grid)
    seed2_rows, seed2_metadata = validator.normalize_grid(seed2_manifests, seed2_grid)

    selected = {0.53, 0.54, 0.55}
    for label, rows in (("seed1", seed1_rows), ("seed2", seed2_rows)):
        selected_rows = [row for row in rows if float(row["reflectivity"]) in selected]
        if len(selected_rows) != 9 or any(int(row["events"]) != 300000 for row in selected_rows):
            raise ValueError(f"{label} does not contain exactly nine 300k selected nodes")

    with tempfile.TemporaryDirectory(prefix="md_mc_seed_closure_") as directory:
        binary = Path(directory) / "compare_mc_seed_closure"
        compile_command = compile_comparator(binary)
        command = [
            str(binary),
            "--seed1-grid",
            str(seed1_grid),
            "--seed2-grid",
            str(seed2_grid),
            "--output-dir",
            str(output),
        ]
        subprocess.run(command, check=True)

    provenance = {
        "schema_version": 1,
        "analysis_mode": "data_blind_equal_stat_raw_mc_seed_closure",
        "data_files_opened": False,
        "co60_files_opened": False,
        "selected_reflectivities": sorted(selected),
        "selected_positions_mm": [-400, 0, 400],
        "events_per_node_per_seed": 300000,
        "seed1_manifests": [
            {"path": str(path), "sha256": sha256(path)} for path in seed1_manifests
        ],
        "seed2_manifests": [
            {"path": str(path), "sha256": sha256(path)} for path in seed2_manifests
        ],
        "seed1_grid_metadata": seed1_metadata,
        "seed2_grid_metadata": seed2_metadata,
        "source": {"path": str(SOURCE), "sha256": sha256(SOURCE)},
        "compile_command": compile_command,
        "run_command": command,
        "outputs": {
            name: sha256(output / name)
            for name in ("seed_closure.json", "seed_closure.tsv")
        },
    }
    destination = output / "PROVENANCE.json"
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
