#!/usr/bin/env python3
"""Run a completed phase-2 grid analysis and make compact publication outputs.

The completion guard runs before the analyzer: a partial 56-source manifest can
never be turned into a ranked heatmap by this entrypoint.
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
FIGURE_SOURCE = SCRIPT_DIR / "make_phase2_figures.cpp"
ANALYZER_SOURCE = SCRIPT_DIR / "analyze_data_mc_systematics.cpp"
DEFAULT_PILOT = REPO_ROOT / "results/data_mc/systematics/pilot_4000evt_j16"


# These four points are deliberately reported as representatives of the
# response/transport degeneracy ridge, not as four independent measurements.
# Keeping the roles explicit prevents a small 6k-event shape fluctuation from
# silently turning the report into a unique-parameter claim.
ANCHOR_SPECS = (
    {
        "role": "balanced",
        "marker": "B",
        "label": "Balanced candidate: R=0.56, attenuation x2",
        "stem": "balanced_candidate_overlay",
        "reflectivity": 0.56,
        "attenuation": 2.0,
    },
    {
        "role": "nominal",
        "marker": "N",
        "label": "Nominal-material anchor: R=0.60, attenuation x1",
        "stem": "nominal_material_anchor_overlay",
        "reflectivity": 0.60,
        "attenuation": 1.0,
    },
    {
        "role": "shape",
        "marker": "S",
        "label": "Shape-ranked point: R=0.62, attenuation x2",
        "stem": "shape_ranked_candidate_overlay",
        "reflectivity": 0.62,
        "attenuation": 2.0,
    },
    {
        "role": "short_high_r",
        "marker": "H",
        "label": "Short-L/high-R endpoint: R=0.68, attenuation x0.25",
        "stem": "short_l_high_r_endpoint_overlay",
        "reflectivity": 0.68,
        "attenuation": 0.25,
    },
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze a complete optical phase-2 grid and create compact reports"
    )
    parser.add_argument("--run-manifest", type=Path, required=True)
    parser.add_argument("--analysis-dir", type=Path, required=True)
    parser.add_argument("--pilot-analysis-dir", type=Path, default=DEFAULT_PILOT)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--absolute-ratio-tolerance", type=float, default=0.20)
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="require existing analysis metrics instead of invoking run_systematics.py",
    )
    parser.add_argument("--force-analysis", action="store_true")
    return parser.parse_args()


def load_json(path: Path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def write_json(path: Path, payload) -> None:
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def completion_guard(manifest_path: Path) -> tuple[dict, dict, list[dict]]:
    manifest_path = manifest_path.resolve()
    manifest = load_json(manifest_path)
    runs = manifest.get("runs")
    if not isinstance(runs, list):
        raise ValueError("run_manifest.json has no runs list")
    design_path = Path(manifest["design"]).resolve()
    design = load_json(design_path)
    points = design.get("points")
    if not isinstance(points, list) or not points:
        raise ValueError("scan design has no points")
    expected = 2 * len(points)
    if len(runs) != expected:
        raise ValueError(f"manifest has {len(runs)} source runs; expected {expected}")
    if expected != 56:
        raise ValueError(
            f"this phase-2 reporter expects the declared 28-point/56-source grid, got {expected}"
        )
    accepted = {"complete", "skipped_complete"}
    incomplete = [
        f"{run.get('point')}/{run.get('source')}={run.get('status')}"
        for run in runs
        if run.get("status") not in accepted
    ]
    if incomplete:
        preview = ", ".join(incomplete[:6])
        raise ValueError(
            f"phase-2 is incomplete ({len(incomplete)}/{expected} source runs): {preview}"
        )
    seen: set[tuple[str, str]] = set()
    for run in runs:
        key = (str(run.get("point")), str(run.get("source")))
        if key in seen:
            raise ValueError(f"duplicate run record: {key}")
        seen.add(key)
        output = Path(run["output"]).resolve()
        if not output.is_file() or output.stat().st_size == 0:
            raise ValueError(f"completed run output is missing: {output}")
    return manifest, design, runs


def run_analysis(args: argparse.Namespace, metrics_path: Path) -> None:
    if metrics_path.is_file() and not args.force_analysis:
        return
    if args.report_only:
        raise ValueError(f"report-only requested but metrics are missing: {metrics_path}")
    command = [
        str(RUNNER),
        "--scan-manifest",
        str(args.run_manifest.resolve()),
        "--output-dir",
        str(args.analysis_dir.resolve()),
        "--absolute-ratio-tolerance",
        str(args.absolute_ratio_tolerance),
    ]
    subprocess.run(command, cwd=REPO_ROOT, check=True)


def metadata_float(model: dict, name: str) -> float:
    value = model.get("metadata", {}).get(name)
    if value in (None, ""):
        raise ValueError(f"model {model.get('model_id')} lacks metadata {name}")
    return float(value)


def response_fields(model: dict) -> tuple[float, float, float, float, float, float, float]:
    calibration = model["cs_calibration"]
    validation = model["co_frozen_validation"]
    raw_ratio = float(calibration["raw_p90_response_ratio_data_over_mc"])
    raw_low, raw_high = map(float, calibration["raw_p90_response_ratio_low95_high95"])
    return (
        float(calibration["effective_pe_response_factor"]),
        raw_ratio,
        raw_low,
        raw_high,
        float(validation["shape"]["jensen_shannon_divergence_nats"]),
        float(validation["quantile_transfer_rms"]),
        float(validation["p90_fractional_residual_prediction_minus_data_over_data"]),
    )


def validate_analysis(metrics: dict, design: dict) -> list[dict]:
    models = metrics.get("models")
    if not isinstance(models, list):
        raise ValueError("analysis metrics has no models list")
    design_ids = {point["id"] for point in design["points"]}
    model_ids = {model["model_id"] for model in models}
    if model_ids != design_ids:
        missing = sorted(design_ids - model_ids)
        extra = sorted(model_ids - design_ids)
        raise ValueError(f"analysis/design mismatch; missing={missing}, extra={extra}")
    coordinates: set[tuple[float, float]] = set()
    for model in models:
        reflectivity = metadata_float(model, "param_ptfe_wet_flat_reflectivity")
        dry = metadata_float(model, "param_ptfe_dry_flat_reflectivity")
        attenuation = metadata_float(model, "param_gdls_attenuation_scale")
        if not math.isclose(reflectivity, dry, abs_tol=1e-12):
            raise ValueError(f"wet/dry reflectivity differs at {model['model_id']}")
        key = (reflectivity, attenuation)
        if key in coordinates:
            raise ValueError(f"duplicate phase-2 coordinate: {key}")
        coordinates.add(key)
        response_fields(model)
    reflectivities = {coordinate[0] for coordinate in coordinates}
    attenuations = {coordinate[1] for coordinate in coordinates}
    if len(reflectivities) != 7 or len(attenuations) != 4 or len(coordinates) != 28:
        raise ValueError(
            "phase-2 metrics is not the expected rectangular 7x4 R/attenuation grid"
        )
    return models


def physically_plausible(model: dict, tolerance: float) -> bool:
    response, raw_ratio, _, _, _, _, _ = response_fields(model)
    return abs(response - 1.0) <= tolerance and abs(raw_ratio - 1.0) <= tolerance


def choose_shape_ranked(models: list[dict], tolerance: float) -> tuple[dict, bool]:
    passing = [model for model in models if physically_plausible(model, tolerance)]
    if passing:
        passing.sort(
            key=lambda model: (
                response_fields(model)[5],  # Co quantile RMS
                response_fields(model)[4],  # Co JS
                abs(response_fields(model)[6]),
                abs(math.log(response_fields(model)[0])),
            )
        )
        return passing[0], True
    fallback = min(
        models,
        key=lambda model: (
            max(
                abs(response_fields(model)[0] - 1.0),
                abs(response_fields(model)[1] - 1.0),
            ),
            response_fields(model)[5],
        ),
    )
    return fallback, False


def model_at(models: list[dict], reflectivity: float, attenuation: float) -> dict:
    matches = [
        model
        for model in models
        if math.isclose(
            metadata_float(model, "param_ptfe_wet_flat_reflectivity"),
            reflectivity,
            abs_tol=1e-12,
        )
        and math.isclose(
            metadata_float(model, "param_gdls_attenuation_scale"),
            attenuation,
            abs_tol=1e-12,
        )
    ]
    if len(matches) != 1:
        raise ValueError(
            f"expected one phase-2 point at R={reflectivity}, attenuation={attenuation}; "
            f"found {len(matches)}"
        )
    return matches[0]


def representative_anchors(models: list[dict], tolerance: float) -> tuple[dict[str, dict], bool]:
    anchors = {
        spec["role"]: model_at(models, spec["reflectivity"], spec["attenuation"])
        for spec in ANCHOR_SPECS
    }
    shape_ranked, shape_passed = choose_shape_ranked(models, tolerance)
    if shape_ranked["model_id"] != anchors["shape"]["model_id"]:
        raise ValueError(
            "declared shape anchor no longer matches the deterministic phase-2 rank-1 point: "
            f"declared={anchors['shape']['model_id']}, ranked={shape_ranked['model_id']}"
        )
    return anchors, shape_passed


def model_by_id(metrics: dict, model_id: str) -> dict:
    for model in metrics.get("models", []):
        if model.get("model_id") == model_id:
            return model
    raise ValueError(f"pilot metrics is missing model {model_id}")


def safe_name(value: str) -> str:
    normalized = "".join(character if character.isalnum() or character in "_-" else "_"
                         for character in value)
    return normalized or "model"


def write_tsv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def prepare_figure_inputs(
    output: Path,
    models: list[dict],
    anchors: dict[str, dict],
    analysis_dir: Path,
    pilot_dir: Path,
    pilot_metrics: dict,
) -> tuple[Path, Path, Path, list[dict]]:
    markers = {
        anchors[spec["role"]]["model_id"]: spec["marker"] for spec in ANCHOR_SPECS
    }
    grid_rows: list[dict] = []
    for model in models:
        response, _, _, _, co_js, co_rms, co_p90 = response_fields(model)
        grid_rows.append(
            {
                "model_id": model["model_id"],
                "reflectivity": metadata_float(model, "param_ptfe_wet_flat_reflectivity"),
                "attenuation_scale": metadata_float(model, "param_gdls_attenuation_scale"),
                "response_factor": response,
                "co_js": co_js,
                "co_quantile_rms_percent": 100.0 * co_rms,
                "co_p90_residual_percent": 100.0 * co_p90,
                "marker": markers.get(model["model_id"], ""),
            }
        )
    grid_path = output / "phase2_heatmap_values.tsv"
    write_tsv(grid_path, list(grid_rows[0]), grid_rows)

    comparisons = [
        (
            "balanced",
            "Balanced PTFE candidate: R=0.56, attenuation x2",
            "balanced_candidate_overlay",
            anchors["balanced"],
            analysis_dir,
        ),
        (
            "baseline",
            "Current provisional baseline",
            "current_provisional_baseline_overlay",
            model_by_id(pilot_metrics, "baseline"),
            pilot_dir,
        ),
        (
            "control",
            "Pilot bare-stainless control",
            "pilot_bare_stainless_control_overlay",
            model_by_id(pilot_metrics, "bare_stainless"),
            pilot_dir,
        ),
    ]

    def overlay_row(role: str, label: str, stem: str, model: dict, directory: Path) -> dict:
        response, _, _, _, co_js, co_rms, co_p90 = response_fields(model)
        return {
            "role": role,
            "label": label,
            "output_stem": stem,
            "model_id": model["model_id"],
            "diagnostics_root": str((directory / "diagnostics.root").resolve()),
            "model_directory": "model_" + safe_name(model["model_id"]),
            "response_factor": response,
            "co_js": co_js,
            "co_quantile_rms_percent": 100.0 * co_rms,
            "co_p90_residual_percent": 100.0 * co_p90,
        }

    comparison_rows = [overlay_row(*comparison) for comparison in comparisons]
    comparison_path = output / "balanced_control_overlay_inputs.tsv"
    write_tsv(comparison_path, list(comparison_rows[0]), comparison_rows)

    ridge_rows = [
        overlay_row(
            spec["role"],
            spec["label"],
            spec["stem"],
            anchors[spec["role"]],
            analysis_dir,
        )
        for spec in ANCHOR_SPECS
    ]
    ridge_path = output / "ridge_overlay_inputs.tsv"
    write_tsv(ridge_path, list(ridge_rows[0]), ridge_rows)
    return grid_path, comparison_path, ridge_path, comparison_rows + ridge_rows


def build_figure_binary() -> Path:
    stat = FIGURE_SOURCE.stat()
    binary = Path(tempfile.gettempdir()) / (
        f"md_phase2_figures_{os.getuid()}_{stat.st_mtime_ns}_{stat.st_size}"
    )
    if binary.exists():
        return binary
    cflags = shlex.split(subprocess.check_output(["root-config", "--cflags"], text=True).strip())
    libs = shlex.split(subprocess.check_output(["root-config", "--libs"], text=True).strip())
    subprocess.run(
        [
            "g++",
            "-std=c++17",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Wpedantic",
            *cflags,
            str(FIGURE_SOURCE),
            *libs,
            "-o",
            str(binary),
        ],
        check=True,
    )
    return binary


def top_rows(models: list[dict], count: int = 10) -> list[dict]:
    return sorted(models, key=lambda model: int(model["rank"]))[:count]


def korean_results(
    path: Path,
    anchors: dict[str, dict],
    shape_passed: bool,
    models: list[dict],
    pilot_metrics: dict,
    data_metrics: dict,
    tolerance: float,
    run_manifest: Path,
) -> None:
    balanced = anchors["balanced"]
    shape = anchors["shape"]
    response, raw_ratio, raw_low, raw_high, co_js, co_rms, co_p90 = response_fields(balanced)
    shape_response = response_fields(shape)
    lines = [
        "# Phase-2 PTFE × Gd-LS optical scan",
        "",
        "## 결론: 하나로 정해지는 최적점은 없습니다",
        "",
        "28점 결과는 반사율과 감쇠길이가 서로 보상되는 ridge를 보입니다. "
        "6k event/source 통계에서 아래 네 점을 서로 다른 판단 기준을 대표하는 "
        "후속 검증 후보로 유지합니다. 작은 rank 차이만으로 하나를 확정하지 않습니다.",
        "",
        f"- **B, balanced:** R=0.56, attenuation×2 — `s={response:.3f}`, "
        f"raw Cs ratio `{raw_ratio:.3f}` [{raw_low:.3f}, {raw_high:.3f}], "
        f"Co q-RMS `{100.0 * co_rms:.1f}%`, P90 `{100.0 * co_p90:+.1f}%`",
        "- **N, nominal-material anchor:** R=0.60, attenuation×1 — 현재 명목 "
        "Gd-LS 감쇠 스펙트럼을 유지한 기준점",
        f"- **S, shape-ranked:** R=0.62, attenuation×2 — `s={shape_response[0]:.3f}`, "
        f"Co q-RMS `{100.0 * shape_response[5]:.1f}%`; 6k screening rank 1이지만 "
        "절대응답 보정이 더 큽니다",
        "- **H, short-L/high-R:** R=0.68, attenuation×0.25 — ridge의 "
        "짧은 감쇠길이/높은 반사율 쪽 대표점",
        "",
        "이 네 점은 PTFE 반사율이나 Gd-LS 감쇠길이를 독립적으로 측정한 값이 아닙니다. "
        "광수율, PMT PDE/collection efficiency, 실제 PTFE 피복률, gel 손실과 서로 "
        "퇴화(degeneracy)가 남아 있습니다.",
        "",
        f"절대응답 gate는 shape-fit `s`와 raw Cs P90 data/MC가 모두 "
        f"`1±{100.0 * tolerance:.0f}%` 안에 드는 조건입니다. 그 안에서 Co의 "
        "q50/q75/q90 전이 RMS를 먼저, JS와 KS를 다음으로 비교했습니다. P90은 "
        "별도 진단값으로 함께 표시했습니다.",
        "",
        "## 네 대표점 비교",
        "",
        "| Mark | 역할 | R | Att. scale | L420 [m] | s | Raw Cs ratio [95%] | Co q-RMS | Co P90 | Co JS |",
        "|:---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    role_korean = {
        "balanced": "absolute/Co 균형",
        "nominal": "명목 재질 anchor",
        "shape": "Co shape-ranked",
        "short_high_r": "short-L/high-R endpoint",
    }
    for spec in ANCHOR_SPECS:
        model = anchors[spec["role"]]
        s, ratio, low, high, js, rms, p90 = response_fields(model)
        lines.append(
            f"| {spec['marker']} | {role_korean[spec['role']]} | "
            f"{metadata_float(model, 'param_ptfe_wet_flat_reflectivity'):.2f} | "
            f"{metadata_float(model, 'param_gdls_attenuation_scale'):g} | "
            f"{metadata_float(model, 'derived_gdls_abs_length_at_420nm') / 1000.0:.3f} | "
            f"{s:.3f} | {ratio:.3f} [{low:.3f}, {high:.3f}] | "
            f"{100.0 * rms:.1f}% | {100.0 * p90:+.1f}% | {js:.4f} |"
        )
    cs_data_p90 = data_metrics["Cs137"]["p90_total_ch0_ch1"]
    co_data_p90 = data_metrics["Co60"]["p90_total_ch0_ch1"]
    lines.extend(
        [
            "",
            "## 채널 비대칭 진단",
            "",
            f"측정 P90의 CH1/CH0는 Cs에서 `{cs_data_p90[2] / cs_data_p90[1]:.3f}`, "
            f"Co에서 `{co_data_p90[2] / co_data_p90[1]:.3f}`로 비슷합니다. 각 채널을 "
            "Cs로 따로 보정하면 아래처럼 CH1 쪽에 더 작은 응답계수가 필요합니다. "
            "이는 고정된 채널/PMT 효율 차이를 시사하지만, 물리 PMT mapping이 기록되지 "
            "않아 optical-grid 순위에는 넣지 않았습니다.",
            "",
            "| Mark | Cs fitted s(CH0) | Cs fitted s(CH1) | s1/s0 | Co P90 residual CH0 | CH1 |",
            "|:---:|---:|---:|---:|---:|---:|",
        ]
    )
    for spec in ANCHOR_SPECS:
        channel = anchors[spec["role"]]["channel_diagnostic"]
        s0, s1 = map(float, channel["cs_fitted_response_factor_ch0_ch1"])
        r0, r1 = map(float, channel["co_p90_fractional_residual_ch0_ch1"])
        lines.append(
            f"| {spec['marker']} | {s0:.3f} | {s1:.3f} | {s1 / s0:.3f} | "
            f"{100.0 * r0:+.1f}% | {100.0 * r1:+.1f}% |"
        )
    lines.extend(
        [
        "",
        "## 6k screening 순위",
        "",
        "| Rank | R | Att. scale | L420 [m] | s | Raw Cs ratio [95%] | Co q-RMS | Co P90 | Co JS | Abs pass |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|",
        ]
    )
    for model in top_rows(models):
        s, ratio, low, high, js, rms, p90 = response_fields(model)
        lines.append(
            f"| {model['rank']} | "
            f"{metadata_float(model, 'param_ptfe_wet_flat_reflectivity'):.2f} | "
            f"{metadata_float(model, 'param_gdls_attenuation_scale'):g} | "
            f"{metadata_float(model, 'derived_gdls_abs_length_at_420nm') / 1000.0:.3f} | "
            f"{s:.3f} | {ratio:.3f} [{low:.3f}, {high:.3f}] | "
            f"{100.0 * rms:.1f}% | {100.0 * p90:+.1f}% | {js:.4f} | "
            f"{'yes' if model['cs_calibration']['absolute_response_pass'] else 'no'} |"
        )
    baseline = model_by_id(pilot_metrics, "baseline")
    control = model_by_id(pilot_metrics, "bare_stainless")
    lines.extend(
        [
            "",
            "## 비교 기준",
            "",
            f"현재 provisional baseline은 `s={response_fields(baseline)[0]:.3f}`로 "
            "여전히 지나치게 밝습니다. Bare-stainless pilot은 "
            f"`s={response_fields(control)[0]:.3f}`인 수치 control이며, 실제 PTFE가 "
            "있는 검출기의 최종 물리 모델로 채택한 것이 아닙니다.",
            "",
            "- `phase2_heatmaps.pdf/png`: s, Co JS, quantile RMS, P90의 2D 지도; B/N/S/H가 네 대표점",
            "- `ridge_candidate_overlays.pdf/png`: 네 대표점의 Cs/Co를 같은 형식으로 비교",
            "- `balanced_control_overlays.pdf/png`: balanced 후보, 기존 baseline, bare control 비교",
            "- 개별 `*_overlay.pdf/png`: 긴 model ID 대신 짧은 물리 label을 사용한 vector overlay",
            "- `REPORT_PROVENANCE.json`: run manifest, ROOT, 분석 코드와 산출물 hash",
            "",
            "## 남은 한계",
            "",
            "- 6k event/source screening이므로 네 대표점은 더 많은 event와 독립 seed로 재확인해야 합니다.",
            "- 15 mV trigger는 q20 이하를 제외하는 방식으로만 회피했으며 실제 H6527 파형모델을 검증한 것은 아닙니다.",
            "- CH0/CH1 비대칭은 ranking에 넣지 않았습니다. Source-x와 PMT별 PDE grid가 별도로 필요합니다.",
            f"- 원본 scan 기록: `{run_manifest.resolve()}`",
            f"- S 점의 절대응답 gate 통과 여부: `{'yes' if shape_passed else 'no'}`",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def verify_run_hashes(runs: list[dict]) -> list[dict]:
    records = []
    for run in runs:
        output = Path(run["output"]).resolve()
        actual = sha256(output)
        expected = run.get("output_sha256")
        if expected is not None and actual != expected:
            raise ValueError(f"ROOT hash mismatch: {output}")
        records.append(
            {
                "point": run["point"],
                "source": run["source"],
                "path": str(output),
                "size_bytes": output.stat().st_size,
                "sha256": actual,
                "output_sha256_recorded_in_run_manifest": expected,
            }
        )
    return records


def main() -> int:
    args = parse_args()
    args.run_manifest = args.run_manifest.resolve()
    args.analysis_dir = args.analysis_dir.resolve()
    args.pilot_analysis_dir = args.pilot_analysis_dir.resolve()
    args.output_dir = (
        args.output_dir.resolve() if args.output_dir else args.analysis_dir / "phase2_report"
    )
    if not 0.0 < args.absolute_ratio_tolerance < 1.0:
        raise ValueError("absolute-ratio-tolerance must be between zero and one")

    # This guard intentionally precedes run_analysis.
    manifest, design, runs = completion_guard(args.run_manifest)
    args.analysis_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = args.analysis_dir / "metrics.json"
    run_analysis(args, metrics_path)
    diagnostics_path = args.analysis_dir / "diagnostics.root"
    if not diagnostics_path.is_file():
        raise ValueError(f"analysis diagnostics are missing: {diagnostics_path}")

    metrics = load_json(metrics_path)
    models = validate_analysis(metrics, design)
    pilot_metrics_path = args.pilot_analysis_dir / "metrics.json"
    pilot_diagnostics_path = args.pilot_analysis_dir / "diagnostics.root"
    if not pilot_metrics_path.is_file() or not pilot_diagnostics_path.is_file():
        raise ValueError("pilot analysis metrics/diagnostics are missing")
    pilot_metrics = load_json(pilot_metrics_path)
    anchors, shape_passed = representative_anchors(models, args.absolute_ratio_tolerance)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    # Remove misleading single-primary artifacts from an older report revision.
    for stale_name in (
        "primary_candidate_overlay.png",
        "primary_candidate_overlay.pdf",
        "primary_model_overlays.png",
        "primary_model_overlays.pdf",
        "primary_overlay_inputs.tsv",
    ):
        stale = args.output_dir / stale_name
        if stale.is_file():
            stale.unlink()
    grid_path, comparison_path, ridge_path, overlay_rows = prepare_figure_inputs(
        args.output_dir,
        models,
        anchors,
        args.analysis_dir,
        args.pilot_analysis_dir,
        pilot_metrics,
    )
    data_metrics = metrics["data"]
    cs_low, cs_high = data_metrics["Cs137"]["fit_window_nominal_npe"]
    co_low, co_high = data_metrics["Co60"]["fit_window_nominal_npe"]
    binary = build_figure_binary()
    subprocess.run(
        [
            str(binary),
            str(grid_path),
            str(comparison_path),
            str(ridge_path),
            str(args.output_dir),
            str(cs_low),
            str(cs_high),
            str(co_low),
            str(co_high),
            anchors["shape"]["model_id"],
        ],
        check=True,
    )
    korean_results(
        args.output_dir / "RESULTS.md",
        anchors,
        shape_passed,
        models,
        pilot_metrics,
        data_metrics,
        args.absolute_ratio_tolerance,
        args.run_manifest,
    )

    shutil.copy2(args.run_manifest, args.output_dir / "input_run_manifest.json")
    design_path = Path(manifest["design"]).resolve()
    shutil.copy2(design_path, args.output_dir / "input_design.json")
    root_records = verify_run_hashes(runs)
    input_paths = [
        args.run_manifest,
        design_path,
        metrics_path,
        diagnostics_path,
        pilot_metrics_path,
        pilot_diagnostics_path,
        ANALYZER_SOURCE,
        RUNNER,
        FIGURE_SOURCE,
        Path(__file__).resolve(),
        Path(metrics["data"]["Cs137"]["source_path"]).resolve(),
        Path(metrics["data"]["Co60"]["source_path"]).resolve(),
        Path(metrics["data"]["Cs137"]["background_path"]).resolve(),
    ]
    artifact_paths = sorted(
        path
        for path in args.output_dir.iterdir()
        if path.is_file() and path.name != "REPORT_PROVENANCE.json"
    )
    provenance = {
        "schema_version": 1,
        "selection": {
            "unique_best_claimed": False,
            "shape_ranked_model_id": anchors["shape"]["model_id"],
            "shape_ranked_absolute_response_passed": shape_passed,
            "representative_anchors": {
                spec["role"]: {
                    "marker": spec["marker"],
                    "model_id": anchors[spec["role"]]["model_id"],
                    "reflectivity": spec["reflectivity"],
                    "attenuation_scale": spec["attenuation"],
                }
                for spec in ANCHOR_SPECS
            },
            "absolute_ratio_tolerance": args.absolute_ratio_tolerance,
            "rule": (
                "require fitted s and raw Cs P90 data/MC within tolerance; "
                "the tabulated screening rank then minimizes frozen-Co q50/q75/q90 "
                "residual RMS, JS, and KS, but the report retains four ridge representatives "
                "and does not claim a unique optical solution"
            ),
        },
        "grid": {
            "points": len(models),
            "source_runs": len(runs),
            "run_manifest": str(args.run_manifest),
            "design": str(design_path),
        },
        "input_hashes": [
            {"path": str(path), "size_bytes": path.stat().st_size, "sha256": sha256(path)}
            for path in input_paths
        ],
        "verified_root_outputs": root_records,
        "overlay_inputs": overlay_rows,
        "artifact_hashes": [
            {"path": str(path), "size_bytes": path.stat().st_size, "sha256": sha256(path)}
            for path in artifact_paths
        ],
    }
    write_json(args.output_dir / "REPORT_PROVENANCE.json", provenance)
    print("Unique best: none (four representative ridge points retained)")
    print(f"Balanced candidate: {anchors['balanced']['model_id']}")
    print(f"Shape-ranked point: {anchors['shape']['model_id']} (absolute pass={shape_passed})")
    print(f"Report: {args.output_dir}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
