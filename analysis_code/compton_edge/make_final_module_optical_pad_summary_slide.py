#!/usr/bin/env python3
"""Create a one-slide Korean summary for the final-module optical-pad data."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from make_optical_gel_summary_slide import write_minimal_pptx


WIDTH, HEIGHT = 1920, 1080
FONT_REGULAR = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

COLORS = {
    "bg": "#F4F7FB",
    "ink": "#16202D",
    "muted": "#5A6677",
    "line": "#D9E2EC",
    "white": "#FFFFFF",
    "navy": "#12345B",
    "blue": "#1769E0",
    "blue_light": "#EAF2FF",
    "green": "#167A53",
    "green_light": "#E8F6F0",
    "amber": "#9A5C00",
    "amber_light": "#FFF3D8",
    "red": "#B42318",
    "red_light": "#FDECEA",
    "ch0": "#D95F02",
    "ch1": "#2B6CB0",
}


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REGULAR, size=size)


def text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    value: str,
    size: int,
    color: str = COLORS["ink"],
    bold: bool = False,
    anchor: str | None = None,
) -> None:
    draw.text(xy, value, font=font(size, bold), fill=color, anchor=anchor)


def card(
    base: Image.Image,
    box: tuple[int, int, int, int],
    fill: str = COLORS["white"],
    outline: str = COLORS["line"],
    shadow: bool = True,
) -> None:
    x0, y0, x1, y1 = box
    if shadow:
        layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
        layer_draw = ImageDraw.Draw(layer)
        layer_draw.rounded_rectangle(
            (x0 + 5, y0 + 8, x1 + 5, y1 + 8),
            radius=22,
            fill=(22, 32, 45, 28),
        )
        base.alpha_composite(layer.filter(ImageFilter.GaussianBlur(10)))
    ImageDraw.Draw(base).rounded_rectangle(
        box, radius=22, fill=fill, outline=outline, width=2
    )


def read_key_values(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        parts = raw.split(maxsplit=1)
        if len(parts) == 2:
            values[parts[0]] = parts[1]
    return values


def read_metrics(path: Path) -> tuple[dict[tuple[str, str], dict[str, float]], dict[str, dict[str, float]]]:
    metrics: dict[tuple[str, str], dict[str, float]] = {}
    ratios: dict[str, dict[str, float]] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        parts = raw.split()
        if not parts:
            continue
        if parts[0] == "metric" and len(parts) >= 4:
            source, scope = parts[1], parts[2]
            metrics[(source, scope)] = {
                key: float(value)
                for key, value in (token.split("=", 1) for token in parts[3:])
            }
        elif parts[0] == "channel_ratio" and len(parts) >= 3:
            source = parts[1]
            ratios[source] = {
                key: float(value)
                for key, value in (token.split("=", 1) for token in parts[2:])
            }
    return metrics, ratios


def fit_image(path: Path, target: tuple[int, int]) -> Image.Image:
    image = Image.open(path).convert("RGB")
    target_w, target_h = target
    scale = min(target_w / image.width, target_h / image.height)
    image = image.resize(
        (round(image.width * scale), round(image.height * scale)),
        Image.Resampling.LANCZOS,
    )
    canvas = Image.new("RGB", target, "white")
    canvas.paste(image, ((target_w - image.width) // 2, (target_h - image.height) // 2))
    return canvas


def compton_edge_kev(gamma_kev: float) -> float:
    electron_mass_kev = 511.0
    return gamma_kev * (1.0 - 1.0 / (1.0 + 2.0 * gamma_kev / electron_mass_kev))


def create_slide(results: Path) -> Image.Image:
    co_fit = read_key_values(results / "Co60_empirical_edge_zoom_compton_edge_fit.txt")
    cs_fit = read_key_values(results / "Cs137_empirical_edge_zoom_compton_edge_fit.txt")
    co_scan = read_key_values(results / "Co60_empirical_edge_compton_edge_scan.txt")
    cs_scan = read_key_values(results / "Cs137_empirical_edge_compton_edge_scan.txt")
    metrics, channel_ratios = read_metrics(results / "final_module_optical_pad_metrics.txt")

    co_edge = float(co_fit["edge"])
    cs_edge = float(cs_fit["edge"])
    co_rms = float(co_scan["edge_rms"])
    cs_rms = float(cs_scan["edge_rms"])
    edge_ratio = co_edge / cs_edge

    cs_edge_kev = compton_edge_kev(661.657)
    co_low_edge_kev = compton_edge_kev(1173.228)
    co_high_edge_kev = compton_edge_kev(1332.492)
    expected_low_ratio = co_low_edge_kev / cs_edge_kev
    co_scale = co_edge / co_low_edge_kev
    cs_scale = cs_edge / cs_edge_kev
    ratio_difference = 100.0 * (edge_ratio / expected_low_ratio - 1.0)
    channel_ratio_difference = 100.0 * (
        channel_ratios["Cs137"]["ch1_over_ch0_p90"]
        / channel_ratios["Co60"]["ch1_over_ch0_p90"]
        - 1.0
    )

    base = Image.new("RGBA", (WIDTH, HEIGHT), COLORS["bg"])
    draw = ImageDraw.Draw(base)

    text(draw, (62, 43), "신규 final module (optical pad) Compton-edge 분석", 48, bold=True)
    text(
        draw,
        (64, 105),
        "Co-60 · Cs-137 각 1 h  |  background TTT 경과시간 정규화 차감  |  CH0+CH1  |  gain=1.0e7 가정 nominal NPE",
        21,
        COLORS["muted"],
    )

    draw.rounded_rectangle((60, 148, 1860, 238), radius=22, fill=COLORS["navy"])
    text(
        draw,
        (90, 193),
        "두 선원 모두 edge 형태의 하강부 확인",
        27,
        COLORS["white"],
        True,
        "lm",
    )
    text(
        draw,
        (805, 193),
        f"측정비는 Co 낮은 에너지 CE 기대비보다 {abs(ratio_difference):.1f}% 낮음",
        26,
        "#BDE8D6",
        True,
        "lm",
    )
    draw.rounded_rectangle((1530, 166, 1828, 220), radius=15, fill="#284F7D")
    text(draw, (1679, 193), "Cs fit는 잠정값", 20, "#FFE4A8", True, "mm")

    plot_boxes = [(60, 268, 700, 730), (720, 268, 1360, 730)]
    for box in plot_boxes:
        card(base, box)
    co_plot = fit_image(results / "Co60_edge_focus.png", (608, 380))
    cs_plot = fit_image(results / "Cs137_edge_focus.png", (608, 380))
    base.paste(co_plot, (76, 286))
    base.paste(cs_plot, (736, 286))
    draw = ImageDraw.Draw(base)
    text(
        draw,
        (380, 696),
        f"fit 65–140 NPE · χ²/ndf {float(co_fit['chi2_ndf']):.2f} · pull RMS {float(co_fit['pull_rms']):.2f}",
        17,
        COLORS["muted"],
        anchor="mm",
    )
    text(
        draw,
        (1040, 696),
        f"fit 34–70 NPE · χ²/ndf {float(cs_fit['chi2_ndf']):.2f} · pull RMS {float(cs_fit['pull_rms']):.2f}",
        17,
        COLORS["red"],
        anchor="mm",
    )

    kpi_box = (1380, 268, 1860, 730)
    card(base, kpi_box)
    draw = ImageDraw.Draw(base)
    text(draw, (1410, 306), "선원 간 energy-scale 점검", 27, bold=True)
    text(draw, (1410, 355), "측정 edge 비", 19, COLORS["muted"])
    text(draw, (1830, 361), f"≈ {edge_ratio:.2f}", 34, COLORS["blue"], True, "rm")
    draw.line((1410, 389, 1830, 389), fill=COLORS["line"], width=2)

    text(draw, (1410, 422), "Expected ratio", 19, COLORS["muted"])
    text(draw, (1830, 422), f"{expected_low_ratio:.3f}", 26, COLORS["ink"], True, "rm")
    text(draw, (1410, 452), "Co 1173-keV CE / Cs CE", 16, COLORS["muted"])

    draw.rounded_rectangle((1405, 485, 1835, 586), radius=16, fill=COLORS["green_light"])
    text(draw, (1428, 515), "Nominal NPE/keV", 19, COLORS["green"], True)
    text(draw, (1428, 550), f"Co lower CE   {co_scale:.4f}", 21, COLORS["ink"])
    text(draw, (1810, 550), f"Cs   {cs_scale:.4f}", 21, COLORS["ink"], anchor="ra")

    text(draw, (1410, 620), "Co-60 이중선 CE", 19, COLORS["muted"], True)
    text(
        draw,
        (1410, 650),
        f"{co_low_edge_kev:.0f} / {co_high_edge_kev:.0f} keV가 분리되지 않음",
        18,
    )
    text(draw, (1410, 681), "단일 erfc 값은 낮은 에너지 edge가 지배한 경험값", 16, COLORS["amber"], True)

    channel_box = (60, 758, 1010, 1009)
    conclusion_box = (1030, 758, 1860, 1009)
    card(base, channel_box, shadow=False)
    card(base, conclusion_box, fill=COLORS["blue_light"], outline="#B8CFF0", shadow=False)
    draw = ImageDraw.Draw(base)

    text(draw, (88, 798), "채널 균형 보조 진단 — P90", 27, bold=True)
    headers = [("Source", 115), ("Total", 365), ("CH0", 525), ("CH1", 680), ("CH1/CH0", 872)]
    for label, x in headers:
        text(draw, (x, 842), label, 18, COLORS["muted"], True, "mm")
    draw.line((88, 862, 980, 862), fill=COLORS["line"], width=2)
    rows = [("Co-60", "Co60", 900), ("Cs-137", "Cs137", 950)]
    for label, source, y in rows:
        text(draw, (115, y), label, 21, bold=True, anchor="mm")
        text(draw, (365, y), f"{metrics[(source, 'total')]['p90']:.1f}", 21, anchor="mm")
        text(draw, (525, y), f"{metrics[(source, 'ch0')]['p90']:.1f}", 21, COLORS["ch0"], True, "mm")
        text(draw, (680, y), f"{metrics[(source, 'ch1')]['p90']:.1f}", 21, COLORS["ch1"], True, "mm")
        text(draw, (872, y), f"{channel_ratios[source]['ch1_over_ch0_p90']:.3f}", 21, bold=True, anchor="mm")
    text(
        draw,
        (88, 990),
        f"CH1/CH0의 선원 간 차이 {abs(channel_ratio_difference):.1f}% → 같은 조립에서 cross-source consistency",
        17,
        COLORS["green"],
        True,
    )

    text(draw, (1060, 798), "결론 및 해석 범위", 27, COLORS["navy"], True)
    draw.rounded_rectangle((1060, 830, 1830, 881), radius=14, fill="#D6E6FB")
    text(
        draw,
        (1445, 856),
        "경험적 하강부: Co ≈72–73 · Cs ≈37–40 NPE (model-dependent)",
        22,
        COLORS["navy"],
        True,
        "mm",
    )
    text(draw, (1065, 919), "• Co fit은 국소 erfc로 양호; Cs는 큰 통계량에서 shape residual이 유의", 18)
    text(draw, (1065, 952), "• 현재 단일 조립의 detector-level nominal charge response이며 절대 photon 투과율은 아님", 18)
    text(draw, (1065, 985), "• 절대 calibration에는 SPE gain 확인과 독립 재조립 반복 측정이 필요", 18, COLORS["amber"], True)

    draw.line((60, 1033, 1860, 1033), fill=COLORS["line"], width=2)
    text(
        draw,
        (62, 1058),
        "Fit-range sensitivity는 전체 불확도가 아님 · P90에서만 음의 BG차감 bin을 0 처리 · source rate 경고 제외",
        15,
        COLORS["muted"],
        anchor="lm",
    )
    text(draw, (1858, 1058), dt.date.today().isoformat(), 16, COLORS["muted"], anchor="rm")
    return base.convert("RGB")


def main() -> None:
    if len(sys.argv) > 2:
        raise SystemExit("Usage: make_final_module_optical_pad_summary_slide.py [RESULTS_DIR]")
    results = (
        Path(sys.argv[1]).resolve()
        if len(sys.argv) == 2
        else Path(__file__).resolve().parents[2] / "results/compton_edge/final_module_optical_pad_20260813"
    )
    required = [
        "Co60_edge_focus.png",
        "Cs137_edge_focus.png",
        "Co60_empirical_edge_zoom_compton_edge_fit.txt",
        "Cs137_empirical_edge_zoom_compton_edge_fit.txt",
        "Co60_empirical_edge_compton_edge_scan.txt",
        "Cs137_empirical_edge_compton_edge_scan.txt",
        "final_module_optical_pad_metrics.txt",
    ]
    missing = [results / name for name in required if not (results / name).exists()]
    if missing:
        raise SystemExit("Missing required result files:\n" + "\n".join(map(str, missing)))

    slide = create_slide(results)
    stem = results / "final_module_optical_pad_compton_edge_summary_slide"
    png_path = stem.with_suffix(".png")
    pdf_path = stem.with_suffix(".pdf")
    pptx_path = stem.with_suffix(".pptx")
    slide.save(png_path, format="PNG", optimize=True)
    slide.save(pdf_path, format="PDF", resolution=144.0)
    write_minimal_pptx(png_path, pptx_path)
    print(png_path)
    print(pdf_path)
    print(pptx_path)


if __name__ == "__main__":
    main()
