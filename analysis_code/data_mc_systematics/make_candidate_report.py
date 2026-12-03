#!/usr/bin/env python3
"""Merge completed high-stat candidate scans and make a no-overclaim report.

The same entrypoint accepts the initial four candidates and later supplemental
manifests.  Existing metrics are reused only when their model-id set exactly
matches the merged completed manifests, so adding a supplemental point cannot
silently leave a stale four-point report behind.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
RUNNER = SCRIPT_DIR / "run_systematics.py"
ANALYZER = SCRIPT_DIR / "analyze_data_mc_systematics.cpp"
RENDERER = SCRIPT_DIR / "make_phase2_figures.cpp"
DATA_INPUTS = (
    REPO_ROOT / "data/final_module/optical_gel/Cs137_1hr_prod.root",
    REPO_ROOT / "data/final_module/optical_gel/Co60_1hr_prod.root",
    REPO_ROOT / "data/final_module/optical_gel/background_1hr_prod.root",
)


CANDIDATE_SPECS = (
    dict(role="balanced", marker="B", wet=0.56, dry=0.56, attenuation=2.0,
         label="Balanced ridge point: R=0.56, attenuation x2",
         stem="candidate_b_balanced_overlay"),
    dict(role="nominal", marker="N", wet=0.60, dry=0.60, attenuation=1.0,
         label="Nominal-material anchor: R=0.60, attenuation x1",
         stem="candidate_n_nominal_overlay"),
    dict(role="shape", marker="S", wet=0.62, dry=0.62, attenuation=2.0,
         label="Phase-2 shape-ranked point: R=0.62, attenuation x2",
         stem="candidate_s_shape_overlay"),
    dict(role="short_high_r", marker="H", wet=0.68, dry=0.68, attenuation=0.25,
         label="Short-L/high-R point: R=0.68, attenuation x0.25",
         stem="candidate_h_short_l_high_r_overlay"),
    dict(role="raw_r060_l2", marker="R", wet=0.60, dry=0.60, attenuation=2.0,
         label="Raw-P90 ridge anchor: R=0.60, attenuation x2",
         stem="candidate_r_raw_r060_l2_overlay"),
    dict(role="raw_r062_l1", marker="T", wet=0.62, dry=0.62, attenuation=1.0,
         label="Raw-P90 ridge anchor: R=0.62, attenuation x1",
         stem="candidate_t_raw_r062_l1_overlay"),
    dict(role="dry_high", marker="D", wet=0.60, dry=0.90, attenuation=1.0,
         label="Split-surface point: wet R=0.60, dry R=0.90, attenuation x1",
         stem="candidate_d_dry_high_overlay"),
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze one or more completed high-stat candidate manifests"
    )
    parser.add_argument("--run-manifest", type=Path, action="append", required=True)
    parser.add_argument("--analysis-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--absolute-ratio-tolerance", type=float, default=0.10)
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--force-analysis", action="store_true")
    return parser.parse_args()


def load_json(path: Path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def write_json(path: Path, payload) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def flatten(prefix: str, payload: dict, row: dict[str, str]) -> None:
    for key, value in payload.items():
        name = f"{prefix}_{key}"
        if isinstance(value, (dict, list)):
            row[name] = json.dumps(value, sort_keys=True, separators=(",", ":"))
        elif value is None:
            row[name] = ""
        else:
            row[name] = str(value)


def completed_manifest(path: Path) -> tuple[dict, dict, list[dict]]:
    path = path.resolve()
    document = load_json(path)
    runs = document.get("runs")
    if not isinstance(runs, list) or not runs:
        raise ValueError(f"manifest has no runs: {path}")
    design_path = Path(document["design"]).resolve()
    design = load_json(design_path)
    points = design.get("points")
    if not isinstance(points, list) or not points:
        raise ValueError(f"design has no points: {design_path}")
    if len(runs) != 2 * len(points):
        raise ValueError(
            f"{path} has {len(runs)} source rows for {len(points)} points; expected {2*len(points)}"
        )
    accepted = {"complete", "skipped_complete"}
    incomplete = [
        f"{run.get('point')}/{run.get('source')}={run.get('status')}"
        for run in runs
        if run.get("status") not in accepted
    ]
    if incomplete:
        raise ValueError(f"candidate scan incomplete ({len(incomplete)}): {', '.join(incomplete[:5])}")
    for run in runs:
        output = Path(run["output"]).resolve()
        if not output.is_file() or output.stat().st_size == 0:
            raise ValueError(f"completed output missing: {output}")
    return document, design, runs


def merge_rows(manifests: list[tuple[Path, dict, dict, list[dict]]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for manifest_path, _, _, runs in manifests:
        grouped: dict[str, dict[str, dict]] = {}
        for run in runs:
            grouped.setdefault(str(run["point"]), {})[str(run["source"])] = run
        for point, pair in grouped.items():
            if set(pair) != {"Cs137", "Co60"}:
                raise ValueError(f"incomplete source pair after guard: {point}")
            if point in seen:
                raise ValueError(f"duplicate candidate model id across manifests: {point}")
            seen.add(point)
            cs, co = pair["Cs137"], pair["Co60"]
            row = {
                "model_id": point,
                "description": f"high-stat candidate {point}",
                "cs137_root": str(Path(cs["output"]).resolve()),
                "co60_root": str(Path(co["output"]).resolve()),
                "run_manifest": str(manifest_path),
                "run_events_per_source": str(cs.get("events", "")),
                "run_cs_seed": str(cs.get("seed", "")),
                "run_co_seed": str(co.get("seed", "")),
            }
            parameters_path = Path(cs.get("parameters_file") or co["parameters_file"]).resolve()
            parameters = load_json(parameters_path)
            flatten("param", parameters.get("parameters", {}), row)
            flatten("derived", parameters.get("derived", {}), row)
            rows.append(row)
    return rows


def write_grid(path: Path, rows: list[dict[str, str]]) -> None:
    fixed = ["model_id", "description", "cs137_root", "co60_root"]
    metadata = sorted({key for row in rows for key in row if key not in fixed})
    fields = fixed + metadata
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def existing_metrics_match(path: Path, expected: set[str]) -> bool:
    if not path.is_file():
        return False
    try:
        metrics = load_json(path)
        actual = {model["model_id"] for model in metrics["models"]}
    except (KeyError, TypeError, json.JSONDecodeError):
        return False
    return actual == expected


def run_analysis(args: argparse.Namespace, grid: Path, expected: set[str]) -> None:
    metrics = args.analysis_dir / "metrics.json"
    must_run = args.force_analysis or not existing_metrics_match(metrics, expected)
    if not must_run:
        return
    if args.report_only:
        raise ValueError("candidate metrics are missing or stale in --report-only mode")
    subprocess.run(
        [
            str(RUNNER),
            "--grid-tsv", str(grid),
            "--output-dir", str(args.analysis_dir),
            "--absolute-ratio-tolerance", str(args.absolute_ratio_tolerance),
        ],
        cwd=REPO_ROOT,
        check=True,
    )


def meta(model: dict, field: str) -> float:
    value = model.get("metadata", {}).get(field)
    if value in (None, ""):
        raise ValueError(f"{model.get('model_id')} lacks {field}")
    return float(value)


def spec_for(model: dict, unknown_index: int) -> dict:
    wet = meta(model, "param_ptfe_wet_flat_reflectivity")
    dry = meta(model, "param_ptfe_dry_flat_reflectivity")
    attenuation = meta(model, "param_gdls_attenuation_scale")
    source_x = meta(model, "param_source_x_mm")
    if not math.isclose(source_x, 0.0, abs_tol=1e-9):
        raise ValueError(f"high-stat candidate is not centered: {model['model_id']} x={source_x}")
    for spec in CANDIDATE_SPECS:
        if all(
            math.isclose(actual, expected, abs_tol=1e-9)
            for actual, expected in (
                (wet, spec["wet"]),
                (dry, spec["dry"]),
                (attenuation, spec["attenuation"]),
            )
        ):
            return spec
    return {
        "role": f"unclassified_{unknown_index}",
        "marker": f"U{unknown_index}",
        "label": f"Unclassified: wet R={wet:g}, dry R={dry:g}, attenuation x{attenuation:g}",
        "stem": f"candidate_u{unknown_index}_overlay",
        "wet": wet,
        "dry": dry,
        "attenuation": attenuation,
    }


def safe_name(value: str) -> str:
    return "".join(character if character.isalnum() or character in "_-" else "_"
                   for character in value)


def candidate_records(metrics: dict, diagnostics: Path) -> list[dict]:
    classified = []
    for index, model in enumerate(metrics["models"], 1):
        classified.append((spec_for(model, index), model))
    order = {spec["role"]: index for index, spec in enumerate(CANDIDATE_SPECS)}
    classified.sort(key=lambda item: (order.get(item[0]["role"], 1000), item[0]["marker"]))
    records = []
    for spec, model in classified:
        calibration = model["cs_calibration"]
        validation = model["co_frozen_validation"]
        channel = model["channel_diagnostic"]
        low, high = calibration["raw_p90_response_ratio_low95_high95"]
        q50, q75, q90 = validation["fractional_residuals_q50_q75_q90"]
        s0, s1 = channel["cs_fitted_response_factor_ch0_ch1"]
        ch0, ch1 = channel["co_p90_fractional_residual_ch0_ch1"]
        response = float(calibration["effective_pe_response_factor"])
        raw = float(calibration["raw_p90_response_ratio_data_over_mc"])
        records.append(
            {
                "role": spec["role"],
                "marker": spec["marker"],
                "label": spec["label"],
                "output_stem": spec["stem"],
                "model_id": model["model_id"],
                "diagnostics_root": str(diagnostics),
                "model_directory": "model_" + safe_name(model["model_id"]),
                "reflectivity_wet": meta(model, "param_ptfe_wet_flat_reflectivity"),
                "reflectivity_dry": meta(model, "param_ptfe_dry_flat_reflectivity"),
                "attenuation_scale": meta(model, "param_gdls_attenuation_scale"),
                "abs_length_420_mm": meta(model, "derived_gdls_abs_length_at_420nm"),
                "response_factor": response,
                "raw_p90_ratio": raw,
                "raw_p90_low95": float(low),
                "raw_p90_high95": float(high),
                "joint_absolute_max_deviation": max(abs(response - 1.0), abs(raw - 1.0)),
                "absolute_pass": int(bool(calibration["absolute_response_pass"])),
                "co_js": float(validation["shape"]["jensen_shannon_divergence_nats"]),
                "co_ks": float(validation["shape"]["ks_cdf_distance"]),
                "co_quantile_rms_percent": 100.0 * float(validation["quantile_transfer_rms"]),
                "co_p90_residual_percent": 100.0 * float(validation["p90_fractional_residual_prediction_minus_data_over_data"]),
                "co_q50_residual_percent": 100.0 * float(q50),
                "co_q75_residual_percent": 100.0 * float(q75),
                "co_q90_residual_percent": 100.0 * float(q90),
                "cs_s_ch0": float(s0),
                "cs_s_ch1": float(s1),
                "co_p90_residual_ch0_percent": 100.0 * float(ch0),
                "co_p90_residual_ch1_percent": 100.0 * float(ch1),
                "screening_rank": int(model["rank"]),
            }
        )
    return records


def write_tsv(path: Path, records: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(records[0]), delimiter="\t", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(records)


def build_renderer() -> Path:
    stat = RENDERER.stat()
    binary = Path(tempfile.gettempdir()) / (
        f"md_candidate_figures_{os.getuid()}_{stat.st_mtime_ns}_{stat.st_size}"
    )
    if binary.is_file():
        return binary
    cflags = shlex.split(subprocess.check_output(["root-config", "--cflags"], text=True))
    libraries = shlex.split(subprocess.check_output(["root-config", "--libs"], text=True))
    subprocess.run(
        ["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Wpedantic",
         *cflags, str(RENDERER), *libraries, "-o", str(binary)],
        check=True,
    )
    return binary


def render(records_path: Path, metrics: dict, output: Path) -> None:
    cs_low, cs_high = metrics["data"]["Cs137"]["fit_window_nominal_npe"]
    co_low, co_high = metrics["data"]["Co60"]["fit_window_nominal_npe"]
    subprocess.run(
        [
            str(build_renderer()), "--candidate-report", str(records_path), str(output),
            str(cs_low), str(cs_high), str(co_low), str(co_high), "highstat_candidates",
        ],
        check=True,
    )


def korean_results(path: Path, records: list[dict], tolerance: float) -> dict:
    def tied_minimum(key):
        values = [float(key(row)) for row in records]
        minimum = min(values)
        return [
            row for row, value in zip(records, values)
            if math.isclose(value, minimum, rel_tol=0.0, abs_tol=1e-12)
        ]

    raw_winners = tied_minimum(lambda row: abs(row["raw_p90_ratio"] - 1.0))
    shape_winner = min(records, key=lambda row: abs(row["response_factor"] - 1.0))
    joint_winner = min(records, key=lambda row: row["joint_absolute_max_deviation"])
    passing = [row for row in records if row["absolute_pass"]]
    transfer_winner = min(passing, key=lambda row: row["co_quantile_rms_percent"]) if passing else None
    lines = [
        "# High-stat optical candidates",
        "",
        "## 결론: raw, shape, Co 전이가 서로 다른 후보를 선호합니다",
        "",
        "따라서 이 결과에도 유일한 optical parameter 해는 없습니다. `raw P90` 한 개만 "
        "맞추거나, Cs shape 보정 `s` 한 개만 1에 가깝게 만드는 방식으로 후보를 확정하지 않습니다.",
        "",
        f"- Raw Cs P90 단독 최접점: **{'/'.join(row['marker'] for row in raw_winners)} 동률** "
        f"(`{raw_winners[0]['raw_p90_ratio']:.3f}`; 현재 integer-P90 해상도에서 구분 불가)",
        f"- Cs shape-fit `s` 단독 최접점: **{shape_winner['marker']}** "
        f"(`{shape_winner['response_factor']:.3f}`)",
        f"- `max(|s-1|, |raw-1|)` joint absolute 최접점: **{joint_winner['marker']}** "
        f"(`{100.0 * joint_winner['joint_absolute_max_deviation']:.1f}%`)",
    ]
    if transfer_winner:
        lines.append(
            f"- ±{100*tolerance:.0f}% joint gate 안 Co q50/q75/q90 RMS 최저점: "
            f"**{transfer_winner['marker']}** (`{transfer_winner['co_quantile_rms_percent']:.1f}%`)"
        )
    else:
        lines.append(f"- ±{100*tolerance:.0f}% joint gate 통과점: 없음")
    lines.extend(
        [
            "",
            "## 정량 비교",
            "",
            "| Mark | wet/dry R | Att. | s | Raw Cs [95%] | Joint dev. | Gate | Co q50/q75/q90 [%] | q-RMS | Co P90 | JS |",
            "|:---:|:---:|---:|---:|---:|---:|:---:|---:|---:|---:|---:|",
        ]
    )
    for row in records:
        lines.append(
            f"| {row['marker']} | {row['reflectivity_wet']:.2f}/{row['reflectivity_dry']:.2f} | "
            f"{row['attenuation_scale']:g} | {row['response_factor']:.3f} | "
            f"{row['raw_p90_ratio']:.3f} [{row['raw_p90_low95']:.3f}, {row['raw_p90_high95']:.3f}] | "
            f"{100.0 * row['joint_absolute_max_deviation']:.1f}% | "
            f"{'yes' if row['absolute_pass'] else 'no'} | "
            f"{row['co_q50_residual_percent']:+.1f}/{row['co_q75_residual_percent']:+.1f}/"
            f"{row['co_q90_residual_percent']:+.1f} | {row['co_quantile_rms_percent']:.1f}% | "
            f"{row['co_p90_residual_percent']:+.1f}% | {row['co_js']:.4f} |"
        )
    lines.extend(
        [
            "",
            "모든 후보가 Co q50을 음의 방향으로 예측하는지는 특히 중요합니다. 그런 경우 "
            "P90가 가까워도 전체 Co shape를 재현한 것이 아니며, source geometry/interaction "
            "model 또는 비선형 response의 추가 오차를 뜻합니다.",
            "",
            "## 채널 진단",
            "",
            "| Mark | Cs s(CH0/CH1) | s1/s0 | Co P90 residual CH0/CH1 |",
            "|:---:|---:|---:|---:|",
        ]
    )
    for row in records:
        lines.append(
            f"| {row['marker']} | {row['cs_s_ch0']:.3f}/{row['cs_s_ch1']:.3f} | "
            f"{row['cs_s_ch1']/row['cs_s_ch0']:.3f} | "
            f"{row['co_p90_residual_ch0_percent']:+.1f}%/{row['co_p90_residual_ch1_percent']:+.1f}% |"
        )
    lines.extend(
        [
            "",
            "채널별 `s` 차이는 optical total-response 후보 선택과 분리해야 합니다. 물리 PMT "
            "mapping과 source 위치를 함께 모르면 전역 PTFE/감쇠길이에 흡수시키기 쉽습니다.",
            "",
            "## 그림",
            "",
            "- `highstat_response_transfer_summary.pdf/png`: raw Cs P90와 shape-fit s, frozen-Co quantile residual",
            "- `highstat_candidate_overlays.pdf/png`: 모든 후보의 Cs calibration과 Co blind validation",
            "- `candidate_*_overlay.pdf/png`: short label을 사용한 개별 vector overlay",
            "- `REPORT_PROVENANCE.json`: 입력 ROOT/manifest/분석코드/산출물 SHA-256",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")
    return {
        "unique_best_claimed": False,
        "raw_p90_winners_tied": [row["model_id"] for row in raw_winners],
        "shape_s_winner": shape_winner["model_id"],
        "joint_absolute_winner": joint_winner["model_id"],
        "co_transfer_winner_inside_gate": transfer_winner["model_id"] if transfer_winner else None,
    }


def verify_roots(runs: list[dict]) -> list[dict]:
    result = []
    for run in runs:
        path = Path(run["output"]).resolve()
        actual = sha256(path)
        expected = run.get("output_sha256")
        if expected and expected != actual:
            raise ValueError(f"ROOT checksum mismatch: {path}")
        result.append(
            dict(point=run["point"], source=run["source"], path=str(path),
                 size_bytes=path.stat().st_size, sha256=actual,
                 output_sha256_recorded_in_run_manifest=expected)
        )
    return result


def main() -> int:
    args = parse_args()
    if not 0.0 < args.absolute_ratio_tolerance < 1.0:
        raise ValueError("absolute-ratio-tolerance must be between zero and one")
    args.run_manifest = [path.resolve() for path in args.run_manifest]
    args.analysis_dir = args.analysis_dir.resolve()
    args.output_dir = (
        args.output_dir.resolve() if args.output_dir else args.analysis_dir / "candidate_report"
    )
    manifests = []
    for path in args.run_manifest:
        document, design, runs = completed_manifest(path)
        manifests.append((path, document, design, runs))
    rows = merge_rows(manifests)
    args.analysis_dir.mkdir(parents=True, exist_ok=True)
    grid = args.analysis_dir / "combined_candidate_grid.tsv"
    write_grid(grid, rows)
    run_analysis(args, grid, {row["model_id"] for row in rows})
    metrics_path = args.analysis_dir / "metrics.json"
    diagnostics = args.analysis_dir / "diagnostics.root"
    if not metrics_path.is_file() or not diagnostics.is_file():
        raise ValueError("candidate analyzer outputs are missing")
    metrics = load_json(metrics_path)
    records = candidate_records(metrics, diagnostics.resolve())

    args.output_dir.mkdir(parents=True, exist_ok=True)
    records_path = args.output_dir / "candidate_metrics.tsv"
    write_tsv(records_path, records)
    render(records_path, metrics, args.output_dir)
    selection = korean_results(
        args.output_dir / "RESULTS.md", records, args.absolute_ratio_tolerance
    )

    copied_inputs = []
    all_runs = []
    for index, (manifest_path, document, _, runs) in enumerate(manifests, 1):
        manifest_copy = args.output_dir / f"input_run_manifest_{index}.json"
        design_path = Path(document["design"]).resolve()
        design_copy = args.output_dir / f"input_design_{index}.json"
        shutil.copy2(manifest_path, manifest_copy)
        shutil.copy2(design_path, design_copy)
        copied_inputs.extend((manifest_copy, design_copy))
        all_runs.extend(runs)
    root_records = verify_roots(all_runs)
    input_paths = [
        *args.run_manifest,
        *(Path(document["design"]).resolve() for _, document, _, _ in manifests),
        grid,
        metrics_path,
        diagnostics,
        *DATA_INPUTS,
        RUNNER,
        ANALYZER,
        RENDERER,
        Path(__file__).resolve(),
    ]
    artifacts = sorted(
        path for path in args.output_dir.iterdir()
        if path.is_file() and path.name != "REPORT_PROVENANCE.json"
    )
    provenance = {
        "schema_version": 1,
        "selection": selection,
        "absolute_ratio_tolerance": args.absolute_ratio_tolerance,
        "model_ids": [record["model_id"] for record in records],
        "input_hashes": [
            dict(path=str(path), size_bytes=path.stat().st_size, sha256=sha256(path))
            for path in input_paths
        ],
        "verified_root_outputs": root_records,
        "artifact_hashes": [
            dict(path=str(path), size_bytes=path.stat().st_size, sha256=sha256(path))
            for path in artifacts
        ],
    }
    write_json(args.output_dir / "REPORT_PROVENANCE.json", provenance)
    print(f"Candidates: {len(records)}")
    print(f"Raw-only winners (tie): {selection['raw_p90_winners_tied']}")
    print(f"Joint absolute winner: {selection['joint_absolute_winner']}")
    print(f"Report: {args.output_dir}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
