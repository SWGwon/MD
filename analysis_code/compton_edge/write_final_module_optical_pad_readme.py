#!/usr/bin/env python3
"""Write a provenance/interpretation README from final-module result summaries."""

from __future__ import annotations

import sys
from pathlib import Path


def key_values(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        parts = raw.split(maxsplit=1)
        if len(parts) == 2:
            result[parts[0]] = parts[1]
    return result


def metrics(path: Path) -> tuple[dict[tuple[str, str], dict[str, float]], dict[str, float]]:
    values: dict[tuple[str, str], dict[str, float]] = {}
    ratios: dict[str, float] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        parts = raw.split()
        if not parts:
            continue
        if parts[0] == "metric":
            values[(parts[1], parts[2])] = {
                key: float(value)
                for key, value in (token.split("=", 1) for token in parts[3:])
            }
        elif parts[0] == "channel_ratio":
            ratios[parts[1]] = float(parts[2].split("=", 1)[1])
    return values, ratios


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: write_final_module_optical_pad_readme.py RESULTS_DIR")
    results = Path(sys.argv[1]).resolve()
    co = key_values(results / "Co60_empirical_edge_zoom_compton_edge_fit.txt")
    cs = key_values(results / "Cs137_empirical_edge_zoom_compton_edge_fit.txt")
    co_scan = key_values(results / "Co60_empirical_edge_compton_edge_scan.txt")
    cs_scan = key_values(results / "Cs137_empirical_edge_compton_edge_scan.txt")
    m, r = metrics(results / "final_module_optical_pad_metrics.txt")
    co_edge, cs_edge = float(co["edge"]), float(cs["edge"])
    measured_ratio = co_edge / cs_edge
    expected_ratio = 963.4191672480697 / 477.3337450938062
    difference = 100.0 * (measured_ratio / expected_ratio - 1.0)

    content = f"""# 신규 final module optical-pad 분석

## 데이터와 처리

- 입력: `/home/sgwon/MD/data/final_module/optical_pad`
- Co-60, Cs-137, background 각각 약 3599.94 s
- 활성 채널: CH0, CH1
- background 정규화: `SyncTime_TTT`의 run 경과시간 비. DAQ dead-time을 별도로 보정한 live-time은 아님
- 전하 변환: PMT gain `1.0e7`을 가정한 nominal NPE
- P90 범위: Co-60 `0–1500 NPE`/750 bins, Cs-137 `0–800 NPE`/800 bins

## 경험적 하강부 분석

| Source | Local fit range [NPE] | Central edge [NPE] | Range sensitivity [NPE] | χ²/ndf | Pull RMS |
|---|---:|---:|---:|---:|---:|
| Co-60 | 65–140 | {co_edge:.2f} | {float(co_scan['edge_rms']):.2f} | {float(co['chi2_ndf']):.2f} | {float(co['pull_rms']):.2f} |
| Cs-137 | 34–70 | {cs_edge:.2f} | {float(cs_scan['edge_rms']):.2f} | {float(cs['chi2_ndf']):.2f} | {float(cs['pull_rms']):.2f} |

- 안전한 보고 범위: `Co ≈72–73 NPE`, `Cs ≈37–40 NPE (model-dependent)`
- central edge 비: `Co/Cs ≈{measured_ratio:.2f}`
- 이는 Co-60 1173-keV γ의 낮은 Compton edge를 대응시킨 기대비 `{expected_ratio:.3f}`보다 `{abs(difference):.1f}%` 낮다.
- 위 Co edge 귀속은 검증된 calibration이 아니라 사후적인 consistency check다. Co-60의 963/1118-keV CE가 분리되지 않는다.
- scan RMS에는 경계 또는 적합도가 낮은 scan도 들어가므로 전체 불확도로 해석하지 않는다.
- Cs-137 central fit은 `χ²/ndf={float(cs['chi2_ndf']):.2f}`로 모델 residual이 유의하며 검증된 CE 불확도는 아직 없다.

## P90 채널 보조 진단

| Source | Total | CH0 | CH1 | CH1/CH0 |
|---|---:|---:|---:|---:|
| Co-60 | {m[('Co60','total')]['p90']:.1f} | {m[('Co60','ch0')]['p90']:.1f} | {m[('Co60','ch1')]['p90']:.1f} | {r['Co60']:.3f} |
| Cs-137 | {m[('Cs137','total')]['p90']:.1f} | {m[('Cs137','ch0')]['p90']:.1f} | {m[('Cs137','ch1')]['p90']:.1f} | {r['Cs137']:.3f} |

두 선원의 유사한 채널비는 현재 한 조립에서의 cross-source consistency다. 재조립 재현성을 뜻하지 않는다. P90 계산에서 background 차감 후 음수가 된 bin만 0으로 잘랐다. 이 결과는 현재 단일 조립 상태의 detector-level nominal charge response이며 절대 photon 투과율은 아니다.

## 주요 산출물

- `final_module_optical_pad_compton_edge_summary_slide.pptx`: 한 장짜리 요약 슬라이드
- `final_module_optical_pad_compton_edge_summary_slide.png`: 슬라이드 미리보기
- `final_module_optical_pad_compton_edge_summary_slide.pdf`: PDF 버전
- `Co60_edge_focus.png`, `Cs137_edge_focus.png`: edge 집중 그림
- `final_module_optical_pad_metrics.txt`: P90 및 채널비
"""
    (results / "README.md").write_text(content, encoding="utf-8")
    print(results / "README.md")


if __name__ == "__main__":
    main()
