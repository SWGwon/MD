#!/usr/bin/env python3
"""Build a one-slide Korean summary of no-coupling/gel/pad measurements."""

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
    "ink": "#18212F",
    "muted": "#596577",
    "line": "#DCE3EC",
    "white": "#FFFFFF",
    "no": "#555D69",
    "no_light": "#EEF0F3",
    "gel": "#1769E0",
    "gel_dark": "#0D3F91",
    "gel_light": "#EAF2FF",
    "pad": "#D97706",
    "pad_light": "#FFF2DE",
    "green": "#17845A",
    "green_light": "#E8F6F0",
    "amber": "#925A00",
    "amber_light": "#FFF4DB",
    "danger": "#B42318",
    "danger_light": "#FDECEA",
}


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REGULAR, size=size)


def draw_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    size: int,
    color: str = COLORS["ink"],
    bold: bool = False,
    anchor: str | None = None,
) -> None:
    draw.text(xy, text, font=font(size, bold), fill=color, anchor=anchor)


def rounded_card(
    base: Image.Image,
    box: tuple[int, int, int, int],
    fill: str = COLORS["white"],
    outline: str = COLORS["line"],
    radius: int = 22,
    shadow: bool = True,
) -> None:
    x0, y0, x1, y1 = box
    if shadow:
        layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
        layer_draw = ImageDraw.Draw(layer)
        layer_draw.rounded_rectangle(
            (x0 + 5, y0 + 8, x1 + 5, y1 + 8),
            radius=radius,
            fill=(24, 33, 47, 28),
        )
        base.alpha_composite(layer.filter(ImageFilter.GaussianBlur(10)))
    draw = ImageDraw.Draw(base)
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=2)


def parse_metrics(path: Path) -> dict[tuple[str, str], dict[str, float]]:
    result: dict[tuple[str, str], dict[str, float]] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        parts = raw_line.split()
        if len(parts) < 4 or parts[0] not in {"condition", "ratio"}:
            continue
        category, name, scope = parts[:3]
        values: dict[str, float] = {}
        for token in parts[3:]:
            if "=" not in token:
                continue
            key, value = token.split("=", 1)
            try:
                values[key] = float(value)
            except ValueError:
                continue
        result[(f"{category}:{name}", scope)] = values
    return result


def parse_key_values(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        parts = raw_line.split(maxsplit=1)
        if len(parts) == 2:
            result[parts[0]] = parts[1]
    return result


def metric(
    parsed: dict[tuple[str, str], dict[str, float]],
    condition: str,
    scope: str,
    key: str,
) -> float:
    return parsed[(f"condition:{condition}", scope)][key]


def fit_plot(source: Path, target_size: tuple[int, int]) -> Image.Image:
    image = Image.open(source).convert("RGB")
    image = image.crop((8, 8, image.width - 8, image.height - 8))
    target_w, target_h = target_size
    scale = min(target_w / image.width, target_h / image.height)
    resized = image.resize(
        (int(image.width * scale), int(image.height * scale)), Image.Resampling.LANCZOS
    )
    canvas = Image.new("RGB", target_size, "white")
    canvas.paste(resized, ((target_w - resized.width) // 2, (target_h - resized.height) // 2))
    return canvas


def ratio_badge(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    text: str,
    fill: str,
    color: str,
) -> None:
    draw.rounded_rectangle(box, radius=13, fill=fill)
    draw_text(
        draw,
        ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2),
        text,
        20,
        color,
        True,
        "mm",
    )


def create_slide(results: Path) -> Image.Image:
    co = parse_metrics(results / "Co60_coupling_comparison_summary.txt")
    cs = parse_metrics(results / "Cs137_coupling_comparison_summary.txt")

    summaries = {"Co60": co, "Cs137": cs}
    labels = {"Co60": "Co-60", "Cs137": "Cs-137"}
    p90: dict[str, dict[str, float]] = {}
    edge: dict[str, dict[str, float]] = {}
    for source in ("Co60", "Cs137"):
        parsed = summaries[source]
        p90[source] = {
            condition: metric(parsed, condition, "total_full", "p90_npe")
            for condition in ("no_coupling", "optical_pad", "optical_gel")
        }
        edge[source] = {}
        for condition in ("no_coupling", "optical_pad", "optical_gel"):
            fit_values = parse_key_values(
                results / f"{source}_{condition}_edge_compton_edge_fit.txt"
            )
            edge[source][condition] = float(fit_values["edge"])

    base = Image.new("RGBA", (WIDTH, HEIGHT), COLORS["bg"])
    draw = ImageDraw.Draw(base)

    draw_text(draw, (70, 47), "현재 조립조건의 총응답: optical gel > pad > 무커플링", 50, bold=True)
    draw_text(
        draw,
        (72, 113),
        "Co-60 · Cs-137  |  background 차감 CH0+CH1  |  면적 정규화 spectrum  |  nominal NPE",
        22,
        COLORS["muted"],
    )

    banner = (70, 158, 1850, 254)
    draw.rounded_rectangle(banner, radius=24, fill=COLORS["gel_dark"])
    draw_text(draw, (102, 206), "Full-spectrum P90 / no coupling", 28, COLORS["white"], True, "lm")
    x = 720
    for source in ("Co60", "Cs137"):
        pad_ratio = p90[source]["optical_pad"] / p90[source]["no_coupling"]
        gel_ratio = p90[source]["optical_gel"] / p90[source]["no_coupling"]
        draw.rounded_rectangle((x, 176, x + 525, 237), radius=16, fill="#2457A2")
        draw_text(draw, (x + 22, 207), labels[source], 24, COLORS["white"], True, "lm")
        draw_text(draw, (x + 170, 207), f"Pad ×{pad_ratio:.2f}", 25, "#FFD38B", True, "lm")
        draw_text(draw, (x + 350, 207), f"Gel ×{gel_ratio:.2f}", 25, COLORS["white"], True, "lm")
        x += 545

    plot_y0, plot_y1 = 284, 696
    co_box = (70, plot_y0, 665, plot_y1)
    cs_box = (690, plot_y0, 1285, plot_y1)
    kpi_box = (1310, plot_y0, 1850, plot_y1)
    rounded_card(base, co_box)
    rounded_card(base, cs_box)
    rounded_card(base, kpi_box)
    draw = ImageDraw.Draw(base)
    draw_text(draw, (96, 314), "Co-60 shape", 27, bold=True)
    draw_text(draw, (716, 314), "Cs-137 shape", 27, bold=True)
    draw_text(draw, (1328, 314), "P90 비교", 29, bold=True)
    draw_text(draw, (1828, 318), "NPE", 18, COLORS["muted"], anchor="ra")

    co_plot = fit_plot(
        results / "Co60_coupling_comparison_total_shape_overlay.png", (545, 335)
    )
    cs_plot = fit_plot(
        results / "Cs137_coupling_comparison_total_shape_overlay.png", (545, 335)
    )
    base.paste(co_plot, (95, 345))
    base.paste(cs_plot, (715, 345))

    columns = [("무커플링", "no_coupling", COLORS["no"]),
               ("Pad", "optical_pad", COLORS["pad"]),
               ("Gel", "optical_gel", COLORS["gel"])]
    col_x = [1452, 1610, 1768]
    for (label, _, color), cx in zip(columns, col_x):
        draw_text(draw, (cx, 370), label, 19, color, True, "ma")
    y_rows = {"Co60": 430, "Cs137": 523}
    for source, y in y_rows.items():
        draw_text(draw, (1332, y), labels[source], 23, bold=True, anchor="lm")
        for (_, condition, color), cx in zip(columns, col_x):
            draw_text(draw, (cx, y), f"{p90[source][condition]:.1f}", 22, color, True, "mm")
        pad_ratio = p90[source]["optical_pad"] / p90[source]["no_coupling"]
        gel_ratio = p90[source]["optical_gel"] / p90[source]["no_coupling"]
        ratio_badge(draw, (1422, y + 33, 1580, y + 71), f"Pad ×{pad_ratio:.2f}", COLORS["pad_light"], COLORS["pad"])
        ratio_badge(draw, (1600, y + 33, 1794, y + 71), f"Gel ×{gel_ratio:.2f}", COLORS["gel_light"], COLORS["gel"])
    draw.line((1332, 505, 1827, 505), fill=COLORS["line"], width=2)
    draw_text(draw, (1332, 635), "P90: 누적 spectrum의 90% 지점", 18, COLORS["muted"])
    draw_text(draw, (1332, 665), "Rate normalization과 무관한 shape 지표", 18, COLORS["muted"])

    interpretation_box = (70, 729, 1160, 1007)
    summary_box = (1190, 729, 1850, 1007)
    rounded_card(base, interpretation_box, shadow=False)
    rounded_card(
        base,
        summary_box,
        fill=COLORS["gel_light"],
        outline="#B9D1F5",
        shadow=False,
    )
    draw = ImageDraw.Draw(base)
    draw_text(draw, (98, 764), "교차검증 및 채널별 결과", 28, bold=True)

    edge_pad_co = edge["Co60"]["optical_pad"] / edge["Co60"]["no_coupling"]
    edge_gel_co = edge["Co60"]["optical_gel"] / edge["Co60"]["no_coupling"]
    edge_pad_cs = edge["Cs137"]["optical_pad"] / edge["Cs137"]["no_coupling"]
    edge_gel_cs = edge["Cs137"]["optical_gel"] / edge["Cs137"]["no_coupling"]
    draw.rounded_rectangle((98, 810, 1130, 860), radius=14, fill=COLORS["green_light"])
    draw_text(draw, (118, 835), "Effective edge/no", 20, COLORS["green"], True, "lm")
    draw_text(
        draw,
        (1110, 835),
        f"Co: Pad ×{edge_pad_co:.2f} · Gel ×{edge_gel_co:.2f}   |   Cs: Pad ×{edge_pad_cs:.2f} · Gel ×{edge_gel_cs:.2f}",
        21,
        COLORS["green"],
        True,
        "rm",
    )

    channel_ratios: dict[str, dict[str, tuple[float, float]]] = {}
    for source, parsed in summaries.items():
        channel_ratios[source] = {}
        for condition in ("optical_pad", "optical_gel"):
            channel_ratios[source][condition] = (
                metric(parsed, condition, "channel_0_roi", "p90_npe")
                / metric(parsed, "no_coupling", "channel_0_roi", "p90_npe"),
                metric(parsed, condition, "channel_1_roi", "p90_npe")
                / metric(parsed, "no_coupling", "channel_1_roi", "p90_npe"),
            )
    draw_text(draw, (100, 883), "Pad P90/no", 21, COLORS["pad"], True)
    draw_text(
        draw,
        (300, 883),
        f"CH0 ×{channel_ratios['Co60']['optical_pad'][0]:.2f}/{channel_ratios['Cs137']['optical_pad'][0]:.2f} ↓   CH1 ×{channel_ratios['Co60']['optical_pad'][1]:.2f}/{channel_ratios['Cs137']['optical_pad'][1]:.2f} ↑  (Co/Cs)",
        21,
    )
    draw_text(draw, (100, 921), "Gel P90/no", 21, COLORS["gel"], True)
    draw_text(
        draw,
        (300, 921),
        f"CH0 ×{channel_ratios['Co60']['optical_gel'][0]:.2f}/{channel_ratios['Cs137']['optical_gel'][0]:.2f}   CH1 ×{channel_ratios['Co60']['optical_gel'][1]:.2f}/{channel_ratios['Cs137']['optical_gel'][1]:.2f}  (Co/Cs)",
        21,
    )
    draw_text(
        draw,
        (100, 958),
        "Pad의 총합 개선은 CH1이 주도하며 CH0에서는 오히려 감소  ·  채널 ROI: Co 50–600, Cs 30–350 NPE",
        18,
        COLORS["muted"],
    )
    draw_text(
        draw,
        (100, 989),
        "해석 한계: 절대 photon 투과율이 아니라 현재 geometry의 assembly-level 전하응답",
        19,
        COLORS["green"],
        True,
        "lm",
    )

    draw_text(draw, (1218, 764), "세 조건 상대 응답 요약", 28, COLORS["gel_dark"], True)
    draw_text(draw, (1218, 821), "두 선원에서 동일한 순위 재현", 24, COLORS["ink"], True)
    draw_text(draw, (1218, 867), "Optical gel", 24, COLORS["gel"], True)
    draw_text(draw, (1798, 867), "P90 ≈ 2.1×", 27, COLORS["gel"], True, "rm")
    draw_text(draw, (1218, 911), "Optical pad", 24, COLORS["pad"], True)
    draw_text(draw, (1798, 911), "P90 ≈ 1.2×", 27, COLORS["pad"], True, "rm")
    draw.rounded_rectangle((1218, 943, 1818, 987), radius=14, fill="#D8E7FC")
    draw_text(draw, (1518, 965), "Effective edge: Gel ≈ 2.1× · Pad ≈ 1.4×", 20, COLORS["gel_dark"], True, "mm")

    draw.line((70, 1031, 1850, 1031), fill=COLORS["line"], width=2)
    draw_text(
        draw,
        (72, 1052),
        "서로 다른 날짜·재조립 | run별 SPE 미보정 | fit-range systematic > formal error | 절대 photon 투과율이 아닌 assembly-level nominal charge response",
        17,
        COLORS["muted"],
        anchor="lm",
    )
    draw_text(draw, (1848, 1052), dt.date.today().isoformat(), 17, COLORS["muted"], anchor="rm")
    return base.convert("RGB")


def main() -> None:
    if len(sys.argv) > 2:
        raise SystemExit("Usage: make_optical_coupling_summary_slide.py [RESULTS_DIR]")
    results = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else Path(__file__).resolve().parents[2] / "results/compton_edge/optical_coupling_comparison"
    required = [
        results / "Co60_coupling_comparison_summary.txt",
        results / "Cs137_coupling_comparison_summary.txt",
        results / "Co60_coupling_comparison_total_shape_overlay.png",
        results / "Cs137_coupling_comparison_total_shape_overlay.png",
    ]
    missing = [path for path in required if not path.exists()]
    if missing:
        raise SystemExit("Missing required result files:\n" + "\n".join(map(str, missing)))

    slide = create_slide(results)
    stem = results / "optical_coupling_Co60_Cs137_summary_slide"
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
