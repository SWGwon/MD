#!/usr/bin/env python3
"""Analyze source-position/dry-surface scans and the high-stat x=+50 check."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

from make_candidate_report import (
    ANALYZER,
    DATA_INPUTS,
    RENDERER,
    REPO_ROOT,
    RUNNER,
    build_renderer,
    completed_manifest,
    existing_metrics_match,
    load_json,
    merge_rows,
    sha256,
    verify_roots,
    write_grid,
    write_json,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Report source-position, wet/dry PTFE, and x=+50 high-stat checks"
    )
    parser.add_argument("--spatial-manifest", type=Path, action="append", required=True)
    parser.add_argument("--xp50-manifest", type=Path, required=True)
    parser.add_argument("--spatial-analysis-dir", type=Path, required=True)
    parser.add_argument("--xp50-analysis-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--force-analysis", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    return parser.parse_args()


def analyze_grid(grid: Path, analysis_dir: Path, expected: set[str], args: argparse.Namespace) -> dict:
    analysis_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = analysis_dir / "metrics.json"
    must_run = args.force_analysis or not existing_metrics_match(metrics_path, expected)
    if must_run:
        if args.report_only:
            raise ValueError(f"missing/stale metrics in report-only mode: {metrics_path}")
        subprocess.run(
            [
                str(RUNNER), "--grid-tsv", str(grid), "--output-dir", str(analysis_dir),
                "--absolute-ratio-tolerance", "0.10",
            ],
            cwd=REPO_ROOT,
            check=True,
        )
    diagnostics = analysis_dir / "diagnostics.root"
    if not metrics_path.is_file() or not diagnostics.is_file():
        raise ValueError(f"analyzer outputs missing from {analysis_dir}")
    return load_json(metrics_path)


def metadata(model: dict, name: str) -> float:
    value = model.get("metadata", {}).get(name)
    if value in (None, ""):
        raise ValueError(f"{model.get('model_id')} lacks {name}")
    return float(value)


def record(model: dict, sample: str) -> dict:
    calibration = model["cs_calibration"]
    validation = model["co_frozen_validation"]
    channel = model["channel_diagnostic"]
    cs_data, cs_mc = map(float, calibration["raw_data_mc_p90"])
    co_data, co_mc = map(float, validation["raw_data_mc_p90"])
    q50, q75, q90 = map(float, validation["fractional_residuals_q50_q75_q90"])
    mc_cs_ratio, mc_co_ratio = map(float, channel["raw_mc_p90_pmt1_over_pmt0_cs_co"])
    data_cs_ratio, data_co_ratio = map(float, channel["measured_p90_ch1_over_ch0_cs_co"])
    wet = metadata(model, "param_ptfe_wet_flat_reflectivity")
    dry = metadata(model, "param_ptfe_dry_flat_reflectivity")
    attenuation = metadata(model, "param_gdls_attenuation_scale")
    source_x = metadata(model, "param_source_x_mm")
    events = int(round(metadata(model, "run_events_per_source")))
    tied_nominal = (
        math.isclose(wet, 0.60, abs_tol=1e-9)
        and math.isclose(dry, 0.60, abs_tol=1e-9)
        and math.isclose(attenuation, 1.0, abs_tol=1e-9)
    )
    dry_scan = (
        math.isclose(wet, 0.60, abs_tol=1e-9)
        and math.isclose(source_x, 0.0, abs_tol=1e-9)
        and math.isclose(attenuation, 1.0, abs_tol=1e-9)
    )
    return {
        "model_id": model["model_id"],
        "sample": sample,
        "events": events,
        "source_series": int(tied_nominal),
        "dry_series": int(dry_scan),
        "source_x_mm": source_x,
        "wet_reflectivity": wet,
        "dry_reflectivity": dry,
        "attenuation_scale": attenuation,
        "response_factor": float(calibration["effective_pe_response_factor"]),
        "raw_cs_data_over_mc": cs_data / cs_mc,
        "raw_co_data_over_mc": co_data / co_mc,
        "raw_cs_mc_p90": cs_mc,
        "raw_co_mc_p90": co_mc,
        "mc_cs_pmt1_over_pmt0": mc_cs_ratio,
        "mc_co_pmt1_over_pmt0": mc_co_ratio,
        "data_cs_ch1_over_ch0": data_cs_ratio,
        "data_co_ch1_over_ch0": data_co_ratio,
        "co_q50_residual_percent": 100.0 * q50,
        "co_q75_residual_percent": 100.0 * q75,
        "co_q90_residual_percent": 100.0 * q90,
        "co_quantile_rms_percent": 100.0 * float(validation["quantile_transfer_rms"]),
        "co_js": float(validation["shape"]["jensen_shannon_divergence_nats"]),
    }


def write_tsv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


def model_set(metrics: dict) -> set[str]:
    return {model["model_id"] for model in metrics["models"]}


def find_row(rows: list[dict], *, x: float | None = None, dry: float | None = None,
             min_events: int = 0) -> dict:
    matches = []
    for row in rows:
        if row["events"] < min_events:
            continue
        if x is not None and not math.isclose(row["source_x_mm"], x, abs_tol=1e-9):
            continue
        if dry is not None and not math.isclose(row["dry_reflectivity"], dry, abs_tol=1e-9):
            continue
        if x is not None and not row["source_series"]:
            continue
        if dry is not None and not row["dry_series"]:
            continue
        matches.append(row)
    if len(matches) != 1:
        raise ValueError(f"expected one spatial row x={x}, dry={dry}, min_events={min_events}; got {len(matches)}")
    return matches[0]


def effective_x(target: float, centered: float, plus50: float) -> float:
    if target <= 0 or centered <= 0 or plus50 <= 0 or math.isclose(plus50, centered):
        return float("nan")
    return 50.0 * math.log(target / centered) / math.log(plus50 / centered)


def korean_results(path: Path, rows: list[dict]) -> dict:
    center = find_row(rows, x=0.0)
    plus50_20k = find_row(rows, x=50.0, min_events=15000)
    dry30 = find_row(rows, dry=0.30)
    dry60 = find_row(rows, dry=0.60)
    dry90 = find_row(rows, dry=0.90)
    minus400 = find_row(rows, x=-400.0)
    plus400 = find_row(rows, x=400.0)
    x_cs = effective_x(
        center["data_cs_ch1_over_ch0"], center["mc_cs_pmt1_over_pmt0"],
        plus50_20k["mc_cs_pmt1_over_pmt0"],
    )
    x_co = effective_x(
        center["data_co_ch1_over_ch0"], center["mc_co_pmt1_over_pmt0"],
        plus50_20k["mc_co_pmt1_over_pmt0"],
    )
    shape_cs_p90 = plus50_20k["raw_cs_mc_p90"] * plus50_20k["raw_cs_data_over_mc"]
    shape_co_p90 = plus50_20k["raw_co_mc_p90"] * plus50_20k["raw_co_data_over_mc"]
    # The production scan summary reports broad, 0.5-NPE-binned histogram
    # quantiles.  The systematics shape analyzer uses its own unbinned/
    # background-subtracted quantile convention.  Keep both named instead of
    # silently replacing one estimator by the other.
    raw_scan_cs_p90 = 51.06196
    raw_scan_co_p90 = 115.98966
    lines = [
        "# Source-position and wet/dry PTFE follow-up",
        "",
        "## 결론: optical calibration과 source-coordinate nuisance를 분리해야 합니다",
        "",
        "현재 정보만으로는 아래 두 가설 중 하나를 고를 수 없습니다.",
        "",
        "1. **가설 A — source가 정확히 중앙:** tied wet/dry R=0.60 MC의 PMT1/PMT0는 "
        f"Cs/Co 모두 약 `{center['mc_cs_pmt1_over_pmt0']:.3f}/"
        f"{center['mc_co_pmt1_over_pmt0']:.3f}`인데 측정은 "
        f"`{center['data_cs_ch1_over_ch0']:.3f}/{center['data_co_ch1_over_ch0']:.3f}`입니다. "
        "따라서 PMT별 PDE/collection 또는 channel gain에 약 20--25% 상대차가 필요합니다. "
        "Dry PTFE 반사율을 따로 조정하면 total response는 바뀌지만 이 대칭 채널비 자체는 "
        "설명하지 못합니다.",
        "2. **가설 B — PMT 효율은 같고 source가 조금 이동:** equal R=0.60에서 x=+50 mm "
        f"20k MC의 PMT1/PMT0는 `{plus50_20k['mc_cs_pmt1_over_pmt0']:.3f}/"
        f"{plus50_20k['mc_co_pmt1_over_pmt0']:.3f}`이고 raw total P90은 "
        f"Cs/Co `{plus50_20k['raw_cs_mc_p90']:.0f}/{plus50_20k['raw_co_mc_p90']:.0f}`입니다. "
        f"측정 P90 `{plus50_20k['raw_cs_mc_p90']*plus50_20k['raw_cs_data_over_mc']:.1f}/"
        f"{plus50_20k['raw_co_mc_p90']*plus50_20k['raw_co_data_over_mc']:.1f}`와 함께 잘 접근합니다. "
        f"로그 채널비 선형보간의 유효 위치는 Cs 약 `+{x_cs:.0f} mm`, Co 약 `+{x_co:.0f} mm`입니다.",
        "",
        "실제 source placement와 CH0/CH1↔물리 PMT mapping 메타데이터가 없으므로 가설 A/B를 "
        "선택하지 않습니다. source x를 PTFE 반사율이나 PMT PDE에 흡수시키면 detector optical "
        "parameter를 잘못 추정하게 됩니다.",
        "",
        "### P90 estimator 주의",
        "",
        f"Shape analyzer의 측정 anchor는 Cs/Co `{shape_cs_p90:.3f}/{shape_co_p90:.3f}` NPE이고, "
        f"production raw-scan summary의 0.5-NPE binned anchor는 "
        f"`{raw_scan_cs_p90:.3f}/{raw_scan_co_p90:.3f}` NPE입니다. 차이는 최대 0.5 NPE "
        "이내의 estimator/binning 차이이며, 서로 다른 숫자를 하나로 덮어쓰지 않습니다.",
        "",
        "## Source-x scan (wet=dry R=0.60, attenuation×1)",
        "",
        "| x [mm] | Events/src | PMT1/0 Cs | Co | Raw P90 Cs | Co | Data/MC Cs | Co | Co q-RMS |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    source_rows = sorted(
        (row for row in rows if row["source_series"] and row["events"] < 15000),
        key=lambda row: row["source_x_mm"],
    )
    for row in source_rows:
        lines.append(
            f"| {row['source_x_mm']:+.0f} | {row['events']} | "
            f"{row['mc_cs_pmt1_over_pmt0']:.3f} | {row['mc_co_pmt1_over_pmt0']:.3f} | "
            f"{row['raw_cs_mc_p90']:.0f} | {row['raw_co_mc_p90']:.0f} | "
            f"{row['raw_cs_data_over_mc']:.3f} | {row['raw_co_data_over_mc']:.3f} | "
            f"{row['co_quantile_rms_percent']:.1f}% |"
        )
    lines.extend(
        [
            f"| +50 | {plus50_20k['events']} | {plus50_20k['mc_cs_pmt1_over_pmt0']:.3f} | "
            f"{plus50_20k['mc_co_pmt1_over_pmt0']:.3f} | {plus50_20k['raw_cs_mc_p90']:.0f} | "
            f"{plus50_20k['raw_co_mc_p90']:.0f} | {plus50_20k['raw_cs_data_over_mc']:.3f} | "
            f"{plus50_20k['raw_co_data_over_mc']:.3f} | {plus50_20k['co_quantile_rms_percent']:.1f}% |",
            "",
            f"Coarse endpoints의 PMT1/PMT0는 x=-400 mm에서 "
            f"`{minus400['mc_cs_pmt1_over_pmt0']:.2f}/{minus400['mc_co_pmt1_over_pmt0']:.2f}`, "
            f"x=+400 mm에서 `{plus400['mc_cs_pmt1_over_pmt0']:.3f}/"
            f"{plus400['mc_co_pmt1_over_pmt0']:.3f}`입니다. 위치 반전 시 채널비가 거의 "
            "역수로 바뀌므로 source-position 효과가 강하게 식별됩니다.",
            "",
            "## Dry PTFE scan (x=0, wet R=0.60, attenuation×1)",
            "",
            "| Dry R | Raw MC P90 Cs | Co | MC/data Cs | Co | s | Co q50/q75/q90 [%] |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in (dry30, dry60, dry90):
        lines.append(
            f"| {row['dry_reflectivity']:.2f} | {row['raw_cs_mc_p90']:.0f} | "
            f"{row['raw_co_mc_p90']:.0f} | {1/row['raw_cs_data_over_mc']:.3f} | "
            f"{1/row['raw_co_data_over_mc']:.3f} | {row['response_factor']:.3f} | "
            f"{row['co_q50_residual_percent']:+.1f}/{row['co_q75_residual_percent']:+.1f}/"
            f"{row['co_q90_residual_percent']:+.1f} |"
        )
    lines.extend(
        [
            "",
            "Dry R=0.90은 raw total P90를 잘 맞추지만, 이는 **wet/dry 경계가 다른 effective "
            "surface model의 working calibration**일 뿐 PTFE 제품 반사율 측정값이 아닙니다. "
            "Cs shape-fit `s`와 frozen-Co q50 residual까지 함께 보면 여전히 모델 불완전성이 남습니다.",
            "",
            "## 그림",
            "",
            "- `spatial_dry_response_summary.pdf/png`: source-x 채널비/total response와 dry-R response/Co transfer",
            "- `spatial_metrics.tsv`: 그림과 표의 exact numeric input",
            "- `REPORT_PROVENANCE.json`: 모든 input ROOT/manifest/code/artifact hash",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")
    return {
        "unique_hypothesis_selected": False,
        "hypothesis_a": "centered source plus relative PMT/channel efficiency asymmetry",
        "hypothesis_b": "equal PMT response plus effective source x near +43--50 mm",
        "effective_source_x_mm_cs": x_cs,
        "effective_source_x_mm_co": x_co,
        "measured_shape_analyzer_p90_cs_co": [shape_cs_p90, shape_co_p90],
        "measured_raw_scan_binned_p90_cs_co": [raw_scan_cs_p90, raw_scan_co_p90],
        "p90_estimator_difference_documented": True,
    }


def main() -> int:
    args = parse_args()
    args.spatial_manifest = [path.resolve() for path in args.spatial_manifest]
    args.xp50_manifest = args.xp50_manifest.resolve()
    args.spatial_analysis_dir = args.spatial_analysis_dir.resolve()
    args.xp50_analysis_dir = args.xp50_analysis_dir.resolve()
    args.output_dir = (
        args.output_dir.resolve()
        if args.output_dir
        else args.spatial_analysis_dir / "spatial_report"
    )

    spatial_manifests = []
    for path in args.spatial_manifest:
        document, design, runs = completed_manifest(path)
        spatial_manifests.append((path, document, design, runs))
    xp_document, xp_design, xp_runs = completed_manifest(args.xp50_manifest)
    xp_manifest = (args.xp50_manifest, xp_document, xp_design, xp_runs)

    spatial_rows = merge_rows(spatial_manifests)
    args.spatial_analysis_dir.mkdir(parents=True, exist_ok=True)
    spatial_grid = args.spatial_analysis_dir / "combined_spatial_grid.tsv"
    write_grid(spatial_grid, spatial_rows)
    spatial_metrics = analyze_grid(
        spatial_grid, args.spatial_analysis_dir,
        {row["model_id"] for row in spatial_rows}, args,
    )

    xp_rows = merge_rows([xp_manifest])
    args.xp50_analysis_dir.mkdir(parents=True, exist_ok=True)
    xp_grid = args.xp50_analysis_dir / "xp50_grid.tsv"
    write_grid(xp_grid, xp_rows)
    xp_metrics = analyze_grid(
        xp_grid, args.xp50_analysis_dir, {row["model_id"] for row in xp_rows}, args
    )

    records = [record(model, "spatial_6k") for model in spatial_metrics["models"]]
    records.extend(record(model, "xp50_20k") for model in xp_metrics["models"])
    args.output_dir.mkdir(parents=True, exist_ok=True)
    records_path = args.output_dir / "spatial_metrics.tsv"
    write_tsv(records_path, records)
    subprocess.run(
        [str(build_renderer()), "--spatial-report", str(records_path),
         str(args.output_dir), "spatial_dry"],
        check=True,
    )
    conclusion = korean_results(args.output_dir / "RESULTS.md", records)

    all_manifests = [*spatial_manifests, xp_manifest]
    all_runs = []
    for index, (manifest_path, document, _, runs) in enumerate(all_manifests, 1):
        shutil.copy2(manifest_path, args.output_dir / f"input_run_manifest_{index}.json")
        shutil.copy2(Path(document["design"]).resolve(),
                     args.output_dir / f"input_design_{index}.json")
        all_runs.extend(runs)
    input_paths = [
        *(path for path, _, _, _ in all_manifests),
        *(Path(document["design"]).resolve() for _, document, _, _ in all_manifests),
        spatial_grid, xp_grid,
        args.spatial_analysis_dir / "metrics.json",
        args.spatial_analysis_dir / "diagnostics.root",
        args.xp50_analysis_dir / "metrics.json",
        args.xp50_analysis_dir / "diagnostics.root",
        *DATA_INPUTS,
        Path(__file__).resolve(), RUNNER, ANALYZER, RENDERER,
    ]
    artifacts = sorted(
        path for path in args.output_dir.iterdir()
        if path.is_file() and path.name != "REPORT_PROVENANCE.json"
    )
    provenance = {
        "schema_version": 1,
        "conclusion": conclusion,
        "spatial_model_ids": sorted(model_set(spatial_metrics)),
        "xp50_model_ids": sorted(model_set(xp_metrics)),
        "input_hashes": [
            dict(path=str(path), size_bytes=path.stat().st_size, sha256=sha256(path))
            for path in input_paths
        ],
        "verified_root_outputs": verify_roots(all_runs),
        "artifact_hashes": [
            dict(path=str(path), size_bytes=path.stat().st_size, sha256=sha256(path))
            for path in artifacts
        ],
    }
    write_json(args.output_dir / "REPORT_PROVENANCE.json", provenance)
    print(f"Spatial rows: {len(records)}")
    print("Unique source/PMT hypothesis: none")
    print(f"Report: {args.output_dir}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
