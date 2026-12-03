#!/usr/bin/env python3
"""Reproduce the final-module Cs-137 center/+-40 cm data/MC diagnosis.

The ROOT analyzer owns event I/O, TTT background subtraction, quantiles, and
figures.  This wrapper compiles it, writes the Korean interpretation and the
working calibration preset, and content-locks every input/output.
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
from datetime import datetime, timezone


HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SOURCE = HERE / "analyze_cs137_offsets.cpp"
DEFAULT_DATA = REPO / "data/final_module/optical_gel"
BASE_SCAN = (
    REPO
    / "results/simulation/data_mc_optical_scan/20260819_spatial_dry_6000evt"
)
CAL_SCAN = (
    REPO
    / "results/simulation/data_mc_optical_scan/20260819_cs137_offset_calibrated_10000evt"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze final-module Cs137 center/+-40 cm data against spatial MC"
    )
    parser.add_argument("--data-minus", type=Path, default=DEFAULT_DATA / "Cs137_-40cm_1hr_prod.root")
    parser.add_argument("--data-center", type=Path, default=DEFAULT_DATA / "Cs137_1hr_prod.root")
    parser.add_argument("--data-plus", type=Path, default=DEFAULT_DATA / "Cs137_+40cm_1hr_prod.root")
    parser.add_argument("--background", type=Path, default=DEFAULT_DATA / "background_1hr_prod.root")
    parser.add_argument(
        "--mc-minus", type=Path,
        default=BASE_SCAN / "source_x_m400_rwet060_rdry060_l1/Cs137.root",
    )
    parser.add_argument(
        "--mc-center", type=Path,
        default=BASE_SCAN / "source_x_0_rwet060_rdry060_l1/Cs137.root",
    )
    parser.add_argument(
        "--mc-plus", type=Path,
        default=BASE_SCAN / "source_x_p400_rwet060_rdry060_l1/Cs137.root",
    )
    parser.add_argument(
        "--mc-plus50", type=Path,
        default=REPO / (
            "results/simulation/data_mc_optical_scan/"
            "20260819_final_candidate_xp50_20000evt/"
            "source_x_p50_rwet060_rdry060_l1/Cs137.root"
        ),
    )
    parser.add_argument(
        "--mc-calibrated-minus", type=Path,
        default=CAL_SCAN / "source_x_m400_r060_pmtcal/Cs137.root",
    )
    parser.add_argument(
        "--mc-calibrated-center", type=Path,
        default=CAL_SCAN / "source_x_0_r060_pmtcal/Cs137.root",
    )
    parser.add_argument(
        "--mc-calibrated-plus", type=Path,
        default=CAL_SCAN / "source_x_p400_r060_pmtcal/Cs137.root",
    )
    parser.add_argument(
        "--mc-current-center", type=Path,
        default=REPO / (
            "results/simulation/data_mc_optical_gel/"
            "20260819_current_geometry_20000evt/Cs137_underfill_2L_mc.root"
        ),
    )
    parser.add_argument("--calibrated-summary", type=Path, default=CAL_SCAN / "summary.json")
    parser.add_argument("--calibrated-run-manifest", type=Path, default=CAL_SCAN / "run_manifest.json")
    parser.add_argument(
        "--calibrated-design", type=Path,
        default=REPO / "simulation/studies/data_mc_optical_scan/runs/cs137_offset_calibrated/design.json",
    )
    parser.add_argument(
        "--calibrated-co-center", type=Path,
        default=CAL_SCAN / "source_x_0_r060_pmtcal/Co60.root",
    )
    parser.add_argument(
        "--nominal-r060-summary", type=Path,
        default=REPO / (
            "results/simulation/data_mc_optical_scan/"
            "20260819_final_candidates_20000evt/summary.json"
        ),
    )
    parser.add_argument(
        "--current-comparison-metrics", type=Path,
        default=REPO / (
            "results/data_mc/optical_gel/"
            "20260819_current_geometry_20000evt/metrics.json"
        ),
    )
    parser.add_argument(
        "--output-dir", type=Path,
        default=REPO / "results/data_mc/systematics/cs137_offsets_final_module_20260819",
    )
    parser.add_argument("--npe-per-charge", type=float, default=0.003047797883)
    parser.add_argument("--bin-width", type=float, default=0.5)
    parser.add_argument("--xmax", type=float, default=600.0)
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checked_file(path: Path) -> Path:
    result = path.expanduser().resolve()
    if not result.is_file() or result.stat().st_size == 0:
        raise FileNotFoundError(f"missing or empty input: {result}")
    return result


def tool_output(command: list[str]) -> str:
    try:
        return subprocess.run(command, text=True, capture_output=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unavailable"


def compile_analyzer(binary: Path) -> dict[str, str]:
    root_config = shutil.which("root-config")
    compiler = shutil.which(os.environ.get("CXX", "g++"))
    if not root_config or not compiler:
        raise RuntimeError("root-config/g++ not found; run `source simulation/env.sh` first")
    cflags = subprocess.check_output([root_config, "--cflags"], text=True).split()
    libs = subprocess.check_output([root_config, "--libs"], text=True).split()
    command = [
        compiler, "-std=c++17", "-O2", "-Wall", "-Wextra", "-pedantic",
        *cflags, str(SOURCE), "-o", str(binary), *libs,
    ]
    subprocess.run(command, cwd=REPO, check=True)
    return {
        "compiler": tool_output([compiler, "--version"]).splitlines()[0],
        "root": tool_output([root_config, "--version"]),
        "compile_command": " ".join(command),
    }


def channel(point: dict, index: int) -> dict:
    return point["channels"][index]


def format_triplet(values: list[float], digits: int = 2) -> str:
    return "/".join(f"{value:.{digits}f}" for value in values)


def calibrated_summary_rows(summary_path: Path) -> tuple[dict[int, dict], dict]:
    document = json.loads(summary_path.read_text(encoding="utf-8"))
    rows = {int(round(float(row["source_x_mm"]))): row for row in document["rows"]}
    if set(rows) != {-400, 0, 400}:
        raise ValueError(f"expected calibrated x=-400/0/+400 rows in {summary_path}")
    rows[0]["cs_data_p90_nominal_npe"] = float(document["data_anchors"]["Cs137_p90"])
    return rows, rows[0]


def optical_closure_diagnostic(nominal_summary: Path, current_metrics: Path) -> dict:
    nominal = json.loads(nominal_summary.read_text(encoding="utf-8"))
    matches = [row for row in nominal["rows"] if row["point"] == "nominal_anchor_r060_l1"]
    if len(matches) != 1:
        raise ValueError("nominal R=0.60 high-stat row missing or duplicated")
    row = matches[0]
    current = json.loads(current_metrics.read_text(encoding="utf-8"))["sources"]
    current_r = 0.89797
    effective_r = 0.60
    cs_data = float(current["Cs137"]["data"]["total_quantiles_nominal_npe"]["p90"])
    cs_current = float(
        current["Cs137"]["mc_underfill_2L_primary"]["total_quantiles_pe"]["p90"]
    )
    co_data = float(current["Co60"]["data"]["total_quantiles_nominal_npe"]["p90"])
    co_current = float(
        current["Co60"]["mc_underfill_2L_primary"]["total_quantiles_pe"]["p90"]
    )
    return {
        "current_effective_reflectivity_at_420nm": current_r,
        "updated_flat_effective_reflectivity": effective_r,
        "cs137_current_mc_q90": cs_current,
        "cs137_r060_mc_q90": float(row["cs_mc_p90_pe"]),
        "cs137_data_q90": cs_data,
        "co60_current_mc_q90": co_current,
        "co60_r060_mc_q90": float(row["co_mc_p90_pe"]),
        "co60_data_q90": co_data,
        "cs137_empirical_effective_reflection_count": (
            math.log(cs_data / cs_current) / math.log(effective_r / current_r)
        ),
        "three_reflection_survival_ratio": (effective_r / current_r) ** 3,
        "observed_cs137_data_over_current_mc": cs_data / cs_current,
    }


def verify_fresh_run(run_manifest_path: Path, design_path: Path) -> dict:
    """Cross-check every fresh ROOT against run, validation and RAT manifests."""
    document = json.loads(run_manifest_path.read_text(encoding="utf-8"))
    design = design_path.resolve()
    if Path(document["design"]).resolve() != design:
        raise ValueError("fresh run manifest points at a different design")
    if document.get("design_sha256") != sha256(design):
        raise ValueError("fresh run design SHA mismatch")
    records: list[dict] = []
    seeds: list[int] = []
    for run in document.get("runs", []):
        if run.get("status") not in {"complete", "skipped_complete"}:
            raise ValueError(f"fresh run incomplete: {run}")
        if int(run.get("events", -1)) != 10000:
            raise ValueError(f"fresh run event request mismatch: {run}")
        output = checked_file(Path(run["output"]))
        validation_path = checked_file(output.with_suffix(".validation.json"))
        rat_manifest_path = checked_file(output.with_suffix(".manifest.json"))
        validation = json.loads(validation_path.read_text(encoding="utf-8"))
        rat_manifest = json.loads(rat_manifest_path.read_text(encoding="utf-8"))
        if not validation.get("ok"):
            raise ValueError(f"fresh validation failed: {validation_path}")
        for key in ("output_entries", "processed_ds_events", "expected_ds_events"):
            if int(validation.get(key, -1)) != 10000:
                raise ValueError(f"{key} mismatch in {validation_path}")
        embedded_validation = rat_manifest.get("validation", {})
        if not embedded_validation.get("ok") or int(embedded_validation.get("output_entries", -1)) != 10000:
            raise ValueError(f"RAT manifest embedded validation failed: {rat_manifest_path}")
        if int(rat_manifest.get("request", {}).get("events", -1)) != 10000:
            raise ValueError(f"RAT manifest request mismatch: {rat_manifest_path}")
        actual_root_sha = sha256(output)
        asset = rat_manifest.get("assets", {}).get("output", {})
        if asset.get("sha256") != actual_root_sha:
            raise ValueError(f"ROOT SHA mismatch in {rat_manifest_path}")
        asset_path = Path(asset.get("path", ""))
        if not asset_path.is_absolute():
            asset_path = REPO / asset_path
        if asset_path.resolve() != output:
            raise ValueError(f"ROOT path mismatch in {rat_manifest_path}")
        worker_events = sum(int(worker.get("events", 0)) for worker in rat_manifest.get("workers", []))
        if worker_events != 10000:
            raise ValueError(f"worker event sum mismatch in {rat_manifest_path}")
        seeds.extend(int(worker["seed"]) for worker in rat_manifest.get("workers", []))
        records.append(
            {
                "point": run["point"],
                "source": run["source"],
                "events": 10000,
                "validation_ok": True,
                "output_entries": 10000,
                "root": file_record(output),
                "validation": file_record(validation_path),
                "rat_manifest": file_record(rat_manifest_path),
                "rat_asset_root_sha_crosscheck": True,
            }
        )
    if len(records) != 6:
        raise ValueError(f"expected six fresh source runs, got {len(records)}")
    if len(seeds) != 96 or len(set(seeds)) != len(seeds):
        raise ValueError("fresh worker seeds are missing or non-unique")
    return {
        "all_checks_passed": True,
        "source_runs": len(records),
        "events_per_source_run": 10000,
        "worker_seeds": len(seeds),
        "worker_seeds_unique": True,
        "design": file_record(design),
        "run_manifest": file_record(run_manifest_path),
        "runs": records,
    }


def write_preset(
    path: Path, metrics: dict, summary_rows: dict[int, dict], co_row: dict,
    closure: dict,
) -> None:
    diagnostic = metrics["endpoint_symmetry_diagnostics"]
    data_totals = [
        metrics["data"]["points"][0]["channels"][0]["q90"],
        summary_rows[0]["cs_data_p90_nominal_npe"],
        metrics["data"]["points"][2]["channels"][0]["q90"],
    ]
    document = {
        "schema_version": 1,
        "status": "data-constrained effective working preset; not a material-property measurement",
        "geometry": "exact_2L_underfill_with_RTV27905_and_current_H6527_assembly",
        "parameters": {
            "ptfe_wet_flat_effective_reflectivity": 0.60,
            "ptfe_dry_flat_effective_reflectivity": 0.60,
            "gdls_attenuation_scale": 1.0,
            "pmt_efficiency_corr_by_mc_id": [1.261, 0.946],
            "source_position_policy": "use the measured physical coordinate; do not insert a global +50 mm surrogate",
        },
        "data_diagnostics": {
            "endpoint_derived_ch1_over_ch0_relative_response": diagnostic[
                "endpoint_derived_ch1_over_ch0_fixed_relative_response"
            ],
            "center_ch1_over_ch0": diagnostic["measured_center_ch1_over_ch0_q90"],
            "symmetry_inferred_center_residual_x_mm": diagnostic[
                "symmetry_inferred_center_residual_x_mm_direct_mapping"
            ],
            "effective_reflection_count_from_original_discrepancy": closure[
                "cs137_empirical_effective_reflection_count"
            ],
        },
        "validation": {
            "cs137_mc_minus_center_plus_q90_type7": [
                summary_rows[x]["cs_mc_p90_pe"] for x in (-400, 0, 400)
            ],
            "cs137_mc_minus_data_fractional_residual": [
                summary_rows[x]["cs_mc_p90_pe"] / data_totals[i] - 1.0
                for i, x in enumerate((-400, 0, 400))
            ],
            "cs137_max_abs_fractional_residual": max(
                abs(summary_rows[x]["cs_mc_p90_pe"] / data_totals[i] - 1.0)
                for i, x in enumerate((-400, 0, 400))
            ),
            "co60_center_mc_q90": co_row["co_mc_p90_pe"],
            "co60_center_data_q90": co_row["co_data_p90_nominal_npe"],
            "co60_center_fractional_residual": co_row["co_absolute_fractional_residual"],
        },
        "limitations": [
            "0.60 is an effective boundary parameter absorbing coverage, seams, wet/dry behavior and other missing losses; it is not intrinsic PTFE reflectivity.",
            "The split between PTFE response, GdLS attenuation/light yield, PMT PDE/collection and nominal charge-to-NPE calibration is not uniquely identifiable from these runs.",
            "Filename sign and DAQ-channel to physical-PMT mapping are not embedded in the ROOT files; the direct mapping is a geometry/gradient inference.",
            "The PMT efficiency corrections are calibration nuisances, not independent PMT PDE measurements.",
        ],
    }
    path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_results(
    path: Path, metrics: dict, summary_rows: dict[int, dict], co_row: dict,
    closure: dict, fresh_qa: dict, calibrated_summary_sha: str,
) -> None:
    data = metrics["data"]["points"]
    calibrated = metrics["calibrated_mc_r060_l1_pmt_efficiency"]["points"]
    absolute = metrics["absolute_response"]
    symmetry = metrics["endpoint_symmetry_diagnostics"]
    current_factor = absolute["original_center_mc_over_data_q90"]
    k = symmetry["endpoint_derived_ch1_over_ch0_fixed_relative_response"]
    center_ratio = symmetry["measured_center_ch1_over_ch0_q90"]
    residual_x = symmetry["symmetry_inferred_center_residual_x_mm_direct_mapping"]
    endpoint_shape_data = symmetry["data_sqrt_endpoint_product_over_center_total_q90"]
    endpoint_shape_mc = symmetry["effective_mc_sqrt_endpoint_product_over_center_total_q90"]
    shape_difference = 100.0 * symmetry["spatial_shape_fractional_difference"]
    plus50_prediction = symmetry[
        "xplus50_predicted_ch1_over_ch0_after_endpoint_relative_response"
    ]
    remaining = symmetry[
        "original_overprediction_remaining_after_that_one_end_correction"
    ]
    type7_totals = [float(summary_rows[x]["cs_mc_p90_pe"]) for x in (-400, 0, 400)]
    validation_data_totals = [
        channel(data[0], 0)["q90"],
        float(summary_rows[0]["cs_data_p90_nominal_npe"]),
        channel(data[2], 0)["q90"],
    ]
    max_residual = 100.0 * max(
        abs(type7_totals[i] / validation_data_totals[i] - 1.0) for i in range(3)
    )
    current_p90 = closure["cs137_current_mc_q90"]
    center_data_p90 = closure["cs137_data_q90"]
    lines = [
        "# Cs-137 center/±40 cm data로 갱신한 최종 Data/MC 결론",
        "",
        "## 최종 결론",
        "",
        f"기존 MC가 데이터보다 **`{current_factor:.2f}`배** 밝았던 "
        "주원인은 소스 위치, trigger 또는 한쪽 PMT가 아니라, **MC의 유효 광자 생존·수집 확률을 너무 "
        "높게 둔 것**입니다. 구체적으로는 연속적이고 거의 완전 반사하는 provisional PTFE 경계와 "
        "그 밖의 누락된 표면/흡수/collection 손실을 합친 optical model의 과대평가입니다.",
        "",
        f"원래 중앙 MC/data P90은 `{current_p90:.0f}/{center_data_p90:.2f}={current_factor:.2f}`입니다. "
        "반면 wet=dry effective R=0.60, GdLS attenuation×1에 endpoint로 정한 PMT correction "
        "`[1.261, 0.946]`를 적용한 fresh seed-disjoint 10k/source closure MC는 세 위치에서 데이터와 최대 "
        f"`{max_residual:.2f}%` 안에 들어옵니다. 따라서 이 값들을 production용 **working calibration**으로 "
        "채택하고, 기존 R≈0.898 provisional 표면은 물성의 정답으로 사용하지 않는 것이 현재 해법입니다.",
        "",
        "중요하게도 R=0.60은 실제 PTFE 고유 반사율 측정값이 아닙니다. coating coverage·이음새·젖은/마른 "
        "경계·GdLS 흡수/광수율·PMT PDE/collection 등 빠진 손실을 한데 흡수한 유효 파라미터입니다.",
        "",
        "가장 직관적인 수치 확인은 같은 geometry의 중앙 고통계 MC입니다. effective R을 "
        f"`{closure['current_effective_reflectivity_at_420nm']:.5f}`에서 "
        f"`{closure['updated_flat_effective_reflectivity']:.2f}`로 바꾸면 Cs/Co P90이 "
        f"`{closure['cs137_current_mc_q90']:.0f}/{closure['co60_current_mc_q90']:.0f}`에서 "
        f"`{closure['cs137_r060_mc_q90']:.0f}/{closure['co60_r060_mc_q90']:.0f}`로 내려가고, 데이터 "
        f"`{closure['cs137_data_q90']:.2f}/{closure['co60_data_q90']:.2f}`와 맞습니다. Cs로 역산하면",
        "",
        f"`n_eff = ln({closure['cs137_data_q90']:.2f}/{closure['cs137_current_mc_q90']:.0f}) / "
        f"ln(0.60/0.89797) = {closure['cs137_empirical_effective_reflection_count']:.2f}`",
        "",
        f"즉 검출된 광자가 평균적으로 약 3번의 유효 표면 생존을 거친다고 보면 "
        f"`(0.60/0.898)^3={closure['three_reflection_survival_ratio']:.3f}`이고, 실제 "
        f"`Data/current-MC={closure['observed_cs137_data_over_current_mc']:.3f}`입니다. 작은 표면 "
        "과대평가가 여러 번 곱해져 정확히 약 3배 차이를 만든다는 뜻입니다.",
        "",
        "## 새 ±40 cm 데이터가 기존 모호성을 푼 방법",
        "",
        f"세 위치 total P90의 endpoint 대칭 조합은 데이터에서 "
        f"`sqrt(P90(-40)·P90(+40))/P90(0)={endpoint_shape_data:.3f}`, R=0.60 MC에서 "
        f"`{endpoint_shape_mc:.3f}`입니다. 차이는 `{shape_difference:+.2f}%`뿐입니다. 전체 gain이나 한쪽 "
        "PMT 효율은 이 기하평균에서 1차적으로 상쇄되므로, R=0.60 optical transport의 위치 의존성이 "
        "실제 검출기와 맞는다는 강한 검증입니다.",
        "",
        f"양 endpoint의 CH1/CH0를 곱해 제곱근을 취하면 고정 상대응답 `k≈{k:.3f}`가 나오고, 중앙의 "
        f"실측비는 `{center_ratio:.3f}`입니다. 둘의 차이를 MC 공간 기울기로 환산한 중앙 잔여 위치는 "
        f"direct filename/geometry convention에서 약 `{residual_x:.1f} mm`이며, binning과 PMT-ID "
        "convention을 감안해도 크기는 대략 4–6 mm입니다. 기존에 채널비만 보고 세운 +43~50 mm source-offset "
        "가설은 endpoint로 PMT 상대응답을 분리한 뒤에는 유지되지 않습니다.",
        "",
        f"실제로 +50 mm MC transport에 endpoint k를 적용하면 중앙 CH1/CH0를 `{plus50_prediction:.3f}`로 "
        f"예측하지만 데이터는 `{center_ratio:.3f}`입니다. 즉 +50 mm를 PMT 불균형의 대용물로 넣는 방법은 "
        "새 위치 스캔과 동시에 맞지 않습니다.",
        "",
        "## Fresh calibrated MC validation",
        "",
        "| nominal x | Data total P90 | calibrated MC | MC−Data | Data CH0/CH1 | MC PMT0/PMT1 |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for index, x in enumerate((-400, 0, 400)):
        data_total = validation_data_totals[index]
        mc_total = type7_totals[index]
        data_channels = [channel(data[index], c)["q90"] for c in (1, 2)]
        mc_channels = [channel(calibrated[index], c)["q90"] for c in (1, 2)]
        residual = 100.0 * (mc_total / data_total - 1.0)
        lines.append(
            f"| {x:+d} mm | {data_total:.2f} | {mc_total:.1f} | {residual:+.2f}% | "
            f"{format_triplet(data_channels) } | {format_triplet(mc_channels, 1)} |"
        )
    lines.extend(
        [
            "",
            "직접 channel↔PMT 표에서 일부 endpoint channel은 약 10–20% 차이가 남습니다. 이는 P90의 정수 "
            "discreteness, PMT별 charge/PDE, source/capsule placement 및 direct mapping 불확실성을 포함합니다. "
            "그럼에도 total P90 세 위치를 한 설정으로 4.3% 이내 재현했다는 결론은 변하지 않습니다.",
            "",
            "## 3배 차이의 원인별 한계",
            "",
            "| 후보 원인 | 새 데이터가 주는 상한/검증 | 결론 |",
            "|---|---:|---|",
            "| 15 mV trigger | 기존 waveform sensitivity 후보 전체에서 P90 변화 ≤1% | 3.29배 설명 불가 |",
            f"| source center 오차 | endpoint 대칭으로 abs(x)≈4–6 mm | +43~50 mm 가설 배제; 3.29배 설명 불가 |",
            f"| 두 PMT 상대응답 | endpoint k={k:.3f}; 한쪽만 낮다고 보아도 total 감소 최대 "
            f"{100.0*symmetry['max_total_loss_from_one_end_relative_response_assuming_other_end_unity']:.1f}% | "
            f"적용 후에도 원래 MC는 약 {remaining:.2f}배 밝음 |",
            "| fill/headspace | 기존 full/2 L 비교가 공통 광량 차이를 일부 바꾸지만 3배를 만들지 못함 | 주원인 아님 |",
            f"| optical survival/collection | R=0.60+PMT correction으로 세 위치 residual ≤{max_residual:.2f}% | 지배적 원인 |",
            "",
            "HV는 gain 1e7 target이지만 run별 SPE charge calibration이 ROOT에 들어 있지는 않으므로 absolute NPE "
            "scale의 작은 systematic은 남습니다. 그러나 3.29배를 전부 electronics로 돌리려면 실제 charge↔PE "
            "환산이 같은 크기로 틀려야 하며, 사용자가 확인한 gain/trigger 조건과 위치별 일관된 optical-MC "
            "검증을 함께 고려하면 현재 근거로는 지지되지 않습니다.",
            "",
            "## 적용할 해결 preset",
            "",
            "- wet PTFE effective R = 0.60",
            "- dry/headspace PTFE effective R = 0.60",
            "- GdLS wavelength-dependent attenuation = 현재 곡선 ×1",
            "- PMT `efficiency_corr` (MC ID0/ID1) = `[1.261, 0.946]`",
            "- source x = 실제 측정 위치; 중앙 데이터를 맞추려고 +50 mm를 임의 삽입하지 않음",
            "",
            f"이 preset의 중앙 Co-60은 `{co_row['co_mc_p90_pe']:.0f}` PE 대 데이터 "
            f"`{co_row['co_data_p90_nominal_npe']:.2f}` NPE로 `{100.0*co_row['co_absolute_fractional_residual']:+.1f}%`입니다. "
            "이는 이미 알려진 Cs→Co transfer/shape tension으로, Cs endpoint calibration을 다시 비틀어 숨기지 않고 "
            "source capsule·저에너지 trigger/electronics·isotope spectrum systematic으로 유지합니다.",
            "",
            "## 해석 제한",
            "",
            "ROOT 파일에는 filename의 ± 부호가 실제 detector +x와 같은지, CH0/CH1이 MC PMT ID0/1 중 어느 "
            "것인지 하드웨어 메타데이터가 없습니다. 본문의 direct mapping은 filename과 geometry의 공간 기울기가 "
            "일치한다는 inference이며, 부호를 뒤집고 채널을 맞바꾸는 동치 가설도 `metrics.json`에 전부 남겼습니다.",
            "",
            "이 결과만으로 실제 PTFE 제품의 intrinsic reflectivity와 GdLS attenuation, light yield, PMT PDE를 "
            "각각 따로 측정할 수는 없습니다. 최종적으로 확정된 것은 미시적 물성 하나가 아니라, 현재 검출기에 "
            "필요한 **유효 optical-response calibration**입니다.",
            "",
            "## 재현성 검증",
            "",
            f"Fresh calibrated RAT run 6개가 각각 10,000 entries인지, 96개 worker seed가 전부 유일한지, "
            "각 ROOT의 실제 SHA-256이 RAT manifest의 output SHA와 일치하는지 다시 검사했으며 모두 통과했습니다.",
            "",
            f"- design SHA-256: `{fresh_qa['design']['sha256']}`",
            f"- run manifest SHA-256: `{fresh_qa['run_manifest']['sha256']}`",
            f"- summary SHA-256: `{calibrated_summary_sha}`",
            "- 모든 데이터/ROOT/validation/RAT manifest/code/figure 해시는 `PROVENANCE.json`에 기록됩니다.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def file_record(path: Path) -> dict:
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)}


def main() -> int:
    args = parse_args()
    output = args.output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    input_names = [
        "data_minus", "data_center", "data_plus", "background", "mc_minus", "mc_center",
        "mc_plus", "mc_plus50", "mc_calibrated_minus", "mc_calibrated_center",
        "mc_calibrated_plus", "mc_current_center", "calibrated_summary",
        "calibrated_run_manifest", "calibrated_design", "calibrated_co_center",
        "nominal_r060_summary", "current_comparison_metrics",
    ]
    inputs = {name: checked_file(getattr(args, name)) for name in input_names}
    source = checked_file(SOURCE)
    with tempfile.TemporaryDirectory(prefix="md_cs137_offset_") as temporary:
        binary = Path(temporary) / "analyze_cs137_offsets"
        toolchain = compile_analyzer(binary)
        command = [
            str(binary),
            "--data-minus", str(inputs["data_minus"]),
            "--data-center", str(inputs["data_center"]),
            "--data-plus", str(inputs["data_plus"]),
            "--background", str(inputs["background"]),
            "--mc-minus", str(inputs["mc_minus"]),
            "--mc-center", str(inputs["mc_center"]),
            "--mc-plus", str(inputs["mc_plus"]),
            "--mc-plus50", str(inputs["mc_plus50"]),
            "--mc-calibrated-minus", str(inputs["mc_calibrated_minus"]),
            "--mc-calibrated-center", str(inputs["mc_calibrated_center"]),
            "--mc-calibrated-plus", str(inputs["mc_calibrated_plus"]),
            "--mc-current-center", str(inputs["mc_current_center"]),
            "--output", str(output),
            "--npe-per-charge", repr(args.npe_per_charge),
            "--bin-width", repr(args.bin_width),
            "--xmax", repr(args.xmax),
        ]
        subprocess.run(command, cwd=REPO, check=True)

    metrics_path = output / "metrics.json"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    summary_rows, co_row = calibrated_summary_rows(inputs["calibrated_summary"])
    closure = optical_closure_diagnostic(
        inputs["nominal_r060_summary"], inputs["current_comparison_metrics"]
    )
    metrics["fresh_calibrated_scan_summary_type7"] = {
        "definition": (
            "type-7 empirical quantile from scan summary; retained alongside the analyzer's "
            "integer-CDF quantile so the 127.6 vs 128 PE estimator difference is explicit"
        ),
        "by_x": [
            {
                "x_mm": x,
                "cs137_mc_q90": summary_rows[x]["cs_mc_p90_pe"],
                "co60_mc_q90": summary_rows[x]["co_mc_p90_pe"],
                "cs137_root_sha256": summary_rows[x]["cs_root_sha256"],
                "co60_root_sha256": summary_rows[x]["co_root_sha256"],
            }
            for x in (-400, 0, 400)
        ],
    }
    metrics["optical_closure_diagnostic"] = closure
    metrics_path.write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    fresh_run_qa = verify_fresh_run(
        inputs["calibrated_run_manifest"], inputs["calibrated_design"]
    )
    preset_path = output / "recommended_effective_preset.json"
    results_path = output / "RESULTS.md"
    write_preset(preset_path, metrics, summary_rows, co_row, closure)
    write_results(
        results_path, metrics, summary_rows, co_row, closure, fresh_run_qa,
        sha256(inputs["calibrated_summary"]),
    )

    required_outputs = [
        metrics_path,
        output / "metrics.tsv",
        output / "offset_response_summary.png",
        output / "offset_response_summary.pdf",
        output / "offset_spectra_comparison.png",
        output / "offset_spectra_comparison.pdf",
        preset_path,
        results_path,
    ]
    for path in required_outputs:
        checked_file(path)
    if not (output / "offset_response_summary.pdf").read_bytes().startswith(b"%PDF"):
        raise RuntimeError("response PDF signature invalid")

    provenance = {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "analysis": "final-module Cs137 center/+-40cm TTT-BG-subtracted data vs spatial MC",
        "invocation": [str(Path(sys.argv[0]).resolve()), *sys.argv[1:]],
        "toolchain": toolchain,
        "git_head": tool_output(["git", "-C", str(REPO), "rev-parse", "HEAD"]),
        "source": file_record(source),
        "wrapper": file_record(Path(__file__).resolve()),
        "inputs": {name: file_record(path) for name, path in inputs.items()},
        "fresh_rat_run_qa": fresh_run_qa,
        "outputs": [file_record(path) for path in required_outputs],
        "mapping_policy": (
            "All four filename-sign/channel-ID hypotheses retained; direct mapping used only for display "
            "because its spatial gradient agrees, not as embedded hardware metadata."
        ),
    }
    provenance_path = output / "PROVENANCE.json"
    provenance_path.write_text(
        json.dumps(provenance, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (output / "PROVENANCE.sha256").write_text(
        f"{sha256(provenance_path)}  {provenance_path.name}\n", encoding="utf-8"
    )
    print(f"Wrote final Cs137 offset diagnosis to {output}")
    print(f"Provenance SHA-256: {sha256(provenance_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
