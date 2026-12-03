#!/usr/bin/env python3
"""Smoke-test phase-2 heatmaps, ridge overlays, and short-label pairs."""

from __future__ import annotations

import csv
from pathlib import Path
import shlex
import subprocess
import sys


TEST_DIR = Path(__file__).resolve().parent
ANALYSIS_DIR = TEST_DIR.parent
REPO_ROOT = ANALYSIS_DIR.parent.parent
PILOT = REPO_ROOT / "results/data_mc/systematics/pilot_4000evt_j16"


def write_tsv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} OUTPUT_DIR", file=sys.stderr)
        return 2
    output = Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    grid_rows = []
    for r_index, reflectivity in enumerate((0.56, 0.58, 0.60, 0.62, 0.64, 0.66, 0.68)):
        for a_index, attenuation in enumerate((0.25, 0.5, 1.0, 2.0)):
            grid_rows.append(
                {
                    "model_id": f"r{reflectivity}_a{attenuation}",
                    "reflectivity": reflectivity,
                    "attenuation_scale": attenuation,
                    "response_factor": 1.25 - 0.35 * r_index / 6.0 + 0.04 * a_index,
                    "co_js": 0.002 + 0.0005 * r_index + 0.0003 * a_index,
                    "co_quantile_rms_percent": 8.0 + r_index + 0.5 * a_index,
                    "co_p90_residual_percent": -5.0 + r_index - 0.5 * a_index,
                    "marker": {
                        (0, 3): "B",
                        (2, 2): "N",
                        (3, 3): "S",
                        (6, 0): "H",
                    }.get((r_index, a_index), ""),
                }
            )
    grid = output / "grid.tsv"
    write_tsv(grid, grid_rows)
    diagnostics = PILOT / "diagnostics.root"
    comparisons = [
        {
            "role": "balanced",
            "label": "Balanced candidate: R=0.56, attenuation x2",
            "output_stem": "balanced_candidate_overlay",
            "model_id": "flat_r060",
            "diagnostics_root": diagnostics,
            "model_directory": "model_flat_r060",
            "response_factor": 0.938,
            "co_js": 0.0105,
            "co_quantile_rms_percent": 13.8,
            "co_p90_residual_percent": -6.6,
        },
        {
            "role": "baseline",
            "label": "Renderer baseline",
            "output_stem": "current_provisional_baseline_overlay",
            "model_id": "baseline",
            "diagnostics_root": diagnostics,
            "model_directory": "model_baseline",
            "response_factor": 0.254,
            "co_js": 0.0036,
            "co_quantile_rms_percent": 14.6,
            "co_p90_residual_percent": -7.4,
        },
        {
            "role": "control",
            "label": "Renderer control",
            "output_stem": "pilot_bare_stainless_control_overlay",
            "model_id": "bare_stainless",
            "diagnostics_root": diagnostics,
            "model_directory": "model_bare_stainless",
            "response_factor": 1.000,
            "co_js": 0.0101,
            "co_quantile_rms_percent": 12.2,
            "co_p90_residual_percent": -4.8,
        },
    ]
    ridge = [
        comparisons[0],
        {
            **comparisons[0],
            "role": "nominal",
            "label": "Nominal-material anchor: R=0.60, attenuation x1",
            "output_stem": "nominal_material_anchor_overlay",
        },
        {
            **comparisons[0],
            "role": "shape",
            "label": "Shape-ranked point: R=0.62, attenuation x2",
            "output_stem": "shape_ranked_candidate_overlay",
        },
        {
            **comparisons[0],
            "role": "short_high_r",
            "label": "Short-L/high-R endpoint: R=0.68, attenuation x0.25",
            "output_stem": "short_l_high_r_endpoint_overlay",
        },
    ]
    comparisons_path = output / "comparisons.tsv"
    ridge_path = output / "ridge.tsv"
    write_tsv(comparisons_path, comparisons)
    write_tsv(ridge_path, ridge)
    binary = output / "make_phase2_figures"
    cflags = shlex.split(
        subprocess.check_output(["root-config", "--cflags"], text=True).strip()
    )
    libs = shlex.split(
        subprocess.check_output(["root-config", "--libs"], text=True).strip()
    )
    subprocess.run(
        [
            "g++",
            "-std=c++17",
            "-O2",
            *cflags,
            str(ANALYSIS_DIR / "make_phase2_figures.cpp"),
            *libs,
            "-o",
            str(binary),
        ],
        check=True,
    )
    subprocess.run(
        [
            str(binary),
            str(grid),
            str(comparisons_path),
            str(ridge_path),
            str(output),
            "29.76",
            "66.37",
            "45.42",
            "170.18",
            "renderer_test",
        ],
        check=True,
        cwd=REPO_ROOT,
    )
    expected = [
        "phase2_heatmaps.png",
        "phase2_heatmaps.pdf",
        "balanced_control_overlays.png",
        "balanced_control_overlays.pdf",
        "ridge_candidate_overlays.png",
        "ridge_candidate_overlays.pdf",
        "balanced_candidate_overlay.png",
        "shape_ranked_candidate_overlay.pdf",
    ]
    for name in expected:
        path = output / name
        assert path.is_file() and path.stat().st_size > 4000, path
    print(f"PASS: phase-2 renderer wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
