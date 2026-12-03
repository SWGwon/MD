#!/usr/bin/env python3
"""Write the numerical comparison summary and Korean README for the final module."""

from __future__ import annotations

import sys
from pathlib import Path

from make_final_module_no_vs_pad_summary_slide import read_key_values, read_metrics


SOURCES = ("Co60", "Cs137")
CONDITIONS = ("no_coupling", "optical_pad")
SCAN_XMAX = {
    "Co60": (("132p5", 132.5), ("140", 140.0), ("147p5", 147.5)),
    "Cs137": (("66p4", 66.4), ("70", 70.0), ("73p6", 73.6)),
}


def signed(value: float, digits: int = 2) -> str:
    return f"{value:+.{digits}f}%"


def main() -> None:
    if len(sys.argv) not in (2, 3):
        raise SystemExit(
            "Usage: write_final_module_no_vs_pad_readme.py RESULTS_DIR [DATA_ROOT]"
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
    metrics, changes, ratios = read_metrics(results / "final_module_no_vs_pad_metrics.txt")

    edge_rows: dict[str, dict[str, float | list[tuple[float, float]]]] = {}
    comparison_lines = [
        "method paired_identical_erfc_linear_fit_windows",
        "gain_assumption 1.0e7",
    ]
    for source in SOURCES:
        no_edge = float(fits[(source, "no_coupling")]["edge"])
        pad_edge = float(fits[(source, "optical_pad")]["edge"])
        central_percent = 100.0 * (pad_edge / no_edge - 1.0)
        scan: list[tuple[float, float]] = []
        for tag, xmax in SCAN_XMAX[source]:
            no_fit = read_key_values(
                results
                / f"{source}_no_coupling_edge_xmax_{tag}_compton_edge_fit.txt"
            )
            pad_fit = read_key_values(
                results / f"{source}_optical_pad_edge_xmax_{tag}_compton_edge_fit.txt"
            )
            percent = 100.0 * (float(pad_fit["edge"]) / float(no_fit["edge"]) - 1.0)
            scan.append((xmax, percent))
            comparison_lines.append(
                f"paired_xmax_scan {source} xmax={xmax:g} percent={percent:.6f}"
            )
        edge_rows[source] = {
            "no": no_edge,
            "pad": pad_edge,
            "percent": central_percent,
            "scan": scan,
        }
        comparison_lines.append(
            f"central {source} no={no_edge:.6f} pad={pad_edge:.6f} "
            f"pad_over_no={pad_edge/no_edge:.6f} percent={central_percent:.6f} "
            f"scan_percent_min={min(value for _, value in scan):.6f} "
            f"scan_percent_max={max(value for _, value in scan):.6f}"
        )
    (results / "final_module_no_vs_pad_edge_comparison.txt").write_text(
        "\n".join(comparison_lines) + "\n", encoding="utf-8"
    )

    lines = [
        "# Final module: no coupling vs optical pad",
        "",
        "## 결론",
        "",
        "Optical pad 조건의 경험적 Compton-edge 위치는 무커플링보다 Co-60에서 "
        f"{signed(float(edge_rows['Co60']['percent']))}, Cs-137에서 "
        f"{signed(float(edge_rows['Cs137']['percent']))} 높게 관찰됐다. Total P90도 "
        f"각각 {signed(changes[('Co60', 'total')]['percent'])}, "
        f"{signed(changes[('Cs137', 'total')]['percent'])}로 같은 방향이다. 다만 "
        "채널별 증가는 CH0에 집중되고 CH1은 거의 변하지 않았다.",
        "",
        "이는 공통 gain을 가정한 현재 조립체의 nominal charge-response 차이이다. "
        "서로 다른 날짜의 재조립 측정이며 run별 SPE gain이 보정되지 않았으므로, "
        "pad 고유 투과율이나 절대 photon 수 증가율로 단정할 수 없다.",
        "",
        "## Effective edge (local linear + erfc)",
        "",
        "| Source | No coupling [NPE] | Optical pad [NPE] | Pad / No | 비고 |",
        "|---|---:|---:|---:|---|",
    ]
    for source, label in (("Co60", "Co-60"), ("Cs137", "Cs-137")):
        row = edge_rows[source]
        scan_values = [value for _, value in row["scan"]]  # type: ignore[index]
        note = (
            f"고정 xmin, xmax scan {min(scan_values):+.1f}–{max(scan_values):+.1f}%"
        )
        if source == "Cs137":
            note += "; model-dependent, χ²/ndf≈5.3"
        lines.append(
            f"| {label} | {float(row['no']):.3f} | {float(row['pad']):.3f} | "
            f"{float(row['pad'])/float(row['no']):.4f} ({signed(float(row['percent']))}) | {note} |"
        )

    lines += [
        "",
        "동일 source에서는 두 조건에 같은 histogram binning과 같은 fit window를 사용했다. "
        "Co-60은 0–220 NPE / 110 bins와 65–140 NPE fit, Cs-137은 0–100 NPE / "
        "100 bins와 34–70 NPE fit이다. Fit-window scan 범위는 전체 systematic uncertainty가 아니다.",
        "",
        "## P90 보조 진단",
        "",
        "BG 차감 후 음수 bin을 0으로 처리한 histogram에서 계산했다. Co-60은 0–1500 "
        "NPE / 750 bins, Cs-137은 0–800 NPE / 800 bins이다.",
        "",
        "| Source | Scope | No coupling | Optical pad | 변화 |",
        "|---|---|---:|---:|---:|",
    ]
    for source, label in (("Co60", "Co-60"), ("Cs137", "Cs-137")):
        for scope, scope_label in (("total", "Total"), ("ch0", "CH0"), ("ch1", "CH1")):
            no_value = metrics[("no_coupling", source, scope)]["p90"]
            pad_value = metrics[("optical_pad", source, scope)]["p90"]
            lines.append(
                f"| {label} | {scope_label} | {no_value:.3f} | {pad_value:.3f} | "
                f"{signed(changes[(source, scope)]['percent'])} |"
            )
        lines.append(
            f"| {label} | CH1/CH0 | {ratios[('no_coupling', source)]:.3f} | "
            f"{ratios[('optical_pad', source)]:.3f} | — |"
        )

    lines += [
        "",
        "## 처리 조건과 해석 한계",
        "",
        f"- 입력: `{data_root / 'no_coupling'}` 및 `{data_root / 'optical_pad'}`",
        "- 각 조건의 자체 1 h background를 `SyncTime_TTT` 최초–최종 경과시간으로 정규화해 차감했다. "
        "이는 dead-time-corrected live time이 아니다.",
        "- CH0+CH1을 합산했고 PMT gain=1.0e7을 공통 가정한 nominal NPE를 사용했다.",
        "- ROOT 파일에는 HV, threshold, source 위치 메타데이터가 없으므로 해당 설정이 동일했다는 "
        "실험 기록을 전제로 한다.",
        "- Count rate는 성능 지표로 사용하지 않았다.",
        "- 정밀한 pad 인과 효과에는 A–B–A 재조립 반복과 각 run의 SPE gain 보정이 필요하다.",
        "",
        "## 산출물",
        "",
        "- `final_module_no_coupling_vs_optical_pad_summary_slide.{png,pdf,pptx}`",
        "- `Co60_no_vs_pad_overlay.{png,pdf}` 및 `Cs137_no_vs_pad_overlay.{png,pdf}`",
        "- `final_module_no_vs_pad_metrics.txt`",
        "- `final_module_no_vs_pad_edge_comparison.txt`",
        "",
    ]
    (results / "README.md").write_text("\n".join(lines), encoding="utf-8")
    print(results / "README.md")


if __name__ == "__main__":
    main()
