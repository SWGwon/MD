#!/usr/bin/env python3
"""Write numerical and Korean summaries for no-coupling vs optical-gel data."""

from __future__ import annotations

import sys
from pathlib import Path

from make_final_module_no_vs_pad_summary_slide import read_key_values, read_metrics


SOURCES = ("Co60", "Cs137")
CONDITIONS = ("no_coupling", "optical_gel")
SCAN_XMAX = {
    "Co60": (("132p5", 132.5), ("140", 140.0), ("147p5", 147.5)),
    "Cs137": (("66p4", 66.4), ("70", 70.0), ("73p6", 73.6)),
}


def signed(value: float, digits: int = 2) -> str:
    return f"{value:+.{digits}f}%"


def main() -> None:
    if len(sys.argv) not in (2, 3):
        raise SystemExit(
            "Usage: write_final_module_no_vs_gel_readme.py RESULTS_DIR [DATA_ROOT]"
        )
    results = Path(sys.argv[1]).resolve()
    data_root = (
        Path(sys.argv[2]).resolve()
        if len(sys.argv) == 3
        else Path("/home/sgwon/MD/data/final_module")
    )
    fits = {
        (source, condition): read_key_values(
            results / f"{source}_{condition}_edge_compton_edge_fit.txt"
        )
        for source in SOURCES
        for condition in CONDITIONS
    }
    metrics, changes, ratios = read_metrics(results / "final_module_no_vs_gel_metrics.txt")

    edge_rows: dict[str, dict[str, object]] = {}
    comparison_lines = [
        "method paired_identical_erfc_linear_fit_windows",
        "interpretation empirical_model_dependent_edge_marker",
        "gain_assumption 1.0e7",
    ]
    for source in SOURCES:
        no_fit = fits[(source, "no_coupling")]
        gel_fit = fits[(source, "optical_gel")]
        no_edge = float(no_fit["edge"])
        gel_edge = float(gel_fit["edge"])
        central_percent = 100.0 * (gel_edge / no_edge - 1.0)
        scan: list[tuple[float, float]] = []
        for tag, xmax in SCAN_XMAX[source]:
            no_scan = read_key_values(
                results / f"{source}_no_coupling_edge_xmax_{tag}_compton_edge_fit.txt"
            )
            gel_scan = read_key_values(
                results / f"{source}_optical_gel_edge_xmax_{tag}_compton_edge_fit.txt"
            )
            percent = 100.0 * (float(gel_scan["edge"]) / float(no_scan["edge"]) - 1.0)
            scan.append((xmax, percent))
            comparison_lines.append(
                f"paired_xmax_scan {source} xmax={xmax:g} percent={percent:.6f}"
            )
        edge_rows[source] = {
            "no": no_edge,
            "gel": gel_edge,
            "percent": central_percent,
            "scan": scan,
            "no_chi2": float(no_fit["chi2_ndf"]),
            "gel_chi2": float(gel_fit["chi2_ndf"]),
            "no_warning": no_fit["warnings"],
            "gel_warning": gel_fit["warnings"],
        }
        comparison_lines.append(
            f"central {source} no={no_edge:.6f} gel={gel_edge:.6f} "
            f"gel_over_no={gel_edge/no_edge:.6f} percent={central_percent:.6f} "
            f"scan_percent_min={min(value for _, value in scan):.6f} "
            f"scan_percent_max={max(value for _, value in scan):.6f} "
            f"no_chi2_ndf={float(no_fit['chi2_ndf']):.6f} "
            f"gel_chi2_ndf={float(gel_fit['chi2_ndf']):.6f}"
        )
    (results / "final_module_no_vs_gel_edge_comparison.txt").write_text(
        "\n".join(comparison_lines) + "\n", encoding="utf-8"
    )

    lines = [
        "# Final module: no coupling vs optical gel",
        "",
        "## 결론",
        "",
        "Optical gel 조건의 동일 규칙 empirical edge marker는 무커플링보다 Co-60에서 "
        f"{signed(float(edge_rows['Co60']['percent']))}, Cs-137에서 "
        f"{signed(float(edge_rows['Cs137']['percent']))} 높았다. Total P90도 각각 "
        f"{signed(changes[('Co60', 'total')]['percent'])}, "
        f"{signed(changes[('Cs137', 'total')]['percent'])} 증가해 spectrum의 뚜렷한 우측 이동을 독립적으로 지지한다.",
        "",
        "Co-60의 채널 P90 증가는 CH0/CH1 모두 약 28.4%, Cs-137은 각각 18.2%/17.0%로 "
        "양 채널이 비슷하게 증가했다. CH1/CH0도 거의 유지되어 채널 접촉 비대칭 징후는 없다.",
        "",
        "다만 Gel spectrum의 단순 erfc fit은 잔차가 매우 크고 Co/Cs의 증가폭도 다르다. "
        "따라서 이 결과는 공통 gain을 가정한 현재 조립체의 nominal collected-charge response 비교이며, "
        "gel 고유 투과율이나 절대 photon 수 증가율 또는 하나의 대표 배수로 해석할 수 없다.",
        "",
        "## Empirical edge marker (local linear + erfc)",
        "",
        "| Source | No coupling [NPE] | Optical gel [NPE] | Gel / No | Fit 진단 |",
        "|---|---:|---:|---:|---|",
    ]
    for source, label in (("Co60", "Co-60"), ("Cs137", "Cs-137")):
        row = edge_rows[source]
        scan_values = [value for _, value in row["scan"]]  # type: ignore[index]
        lines.append(
            f"| {label} | {float(row['no']):.3f} | {float(row['gel']):.3f} | "
            f"{float(row['gel'])/float(row['no']):.4f} ({signed(float(row['percent']))}) | "
            f"xmax scan {min(scan_values):+.1f}–{max(scan_values):+.1f}%; "
            f"χ²/ndf No {float(row['no_chi2']):.2f}, Gel {float(row['gel_chi2']):.2f} |"
        )

    lines += [
        "",
        "동일 source의 두 조건에 같은 histogram binning과 fit window를 사용했다. Co-60은 "
        "0–220 NPE / 110 bins와 65–140 NPE fit, Cs-137은 0–100 NPE / 100 bins와 "
        "34–70 NPE fit이다. 큰 χ² 때문에 fit parameter의 통계오차는 물리 불확도로 사용하지 않았고, "
        "fit-window scan 역시 전체 systematic uncertainty가 아니다.",
        "",
        "## P90 보조 진단",
        "",
        "BG 차감 후 음수 bin을 0으로 처리한 histogram에서 계산했다. Co-60은 0–1500 NPE / "
        "750 bins, Cs-137은 0–800 NPE / 800 bins이다.",
        "",
        "| Source | Scope | No coupling | Optical gel | 변화 |",
        "|---|---|---:|---:|---:|",
    ]
    for source, label in (("Co60", "Co-60"), ("Cs137", "Cs-137")):
        for scope, scope_label in (("total", "Total"), ("ch0", "CH0"), ("ch1", "CH1")):
            no_value = metrics[("no_coupling", source, scope)]["p90"]
            gel_value = metrics[("optical_gel", source, scope)]["p90"]
            lines.append(
                f"| {label} | {scope_label} | {no_value:.3f} | {gel_value:.3f} | "
                f"{signed(changes[(source, scope)]['percent'])} |"
            )
        lines.append(
            f"| {label} | CH1/CH0 | {ratios[('no_coupling', source)]:.3f} | "
            f"{ratios[('optical_gel', source)]:.3f} | — |"
        )

    lines += [
        "",
        "## 처리 조건과 해석 한계",
        "",
        f"- 입력: `{data_root / 'no_coupling'}` 및 `{data_root / 'optical_gel'}`",
        "- 각 조건의 자체 1 h background를 `SyncTime_TTT` 최초–최종 경과시간으로 정규화해 차감했다. "
        "이는 dead-time-corrected live time이 아니다.",
        "- CH0+CH1 합산, PMT gain=1.0e7 공통 가정의 nominal NPE를 사용했다.",
        "- ROOT 파일에는 HV, threshold, PMT mapping, source 위치, 온도, SPE gain 메타데이터가 없다. "
        "해당 조건이 동일했다는 실험 기록을 전제로 한다.",
        "- No-coupling과 Gel은 서로 다른 날짜의 재조립 run이며 count rate는 성능 지표로 사용하지 않았다.",
        "- 정밀한 gel 인과 효과에는 A–B–A 재조립 반복과 각 run의 SPE gain 보정이 필요하다.",
        "",
        "## 산출물",
        "",
        "- `final_module_no_coupling_vs_optical_gel_summary_slide.{png,pdf,pptx}`",
        "- `Co60_no_vs_gel_overlay.{png,pdf}` 및 `Cs137_no_vs_gel_overlay.{png,pdf}`",
        "- `final_module_no_vs_gel_metrics.txt`",
        "- `final_module_no_vs_gel_edge_comparison.txt`",
        "",
    ]
    (results / "README.md").write_text("\n".join(lines), encoding="utf-8")
    print(results / "README.md")


if __name__ == "__main__":
    main()
