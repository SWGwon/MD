#!/usr/bin/env python3
"""Create a one-slide Korean summary of no-coupling vs optical-pad data."""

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
    "ink": "#17212F",
    "muted": "#667085",
    "line": "#D8E1EC",
    "white": "#FFFFFF",
    "navy": "#17375E",
    "blue": "#1769E0",
    "blue_light": "#EAF2FF",
    "no": "#667085",
    "no_light": "#EEF1F5",
    "pad": "#E56A2F",
    "pad_light": "#FFF0E8",
    "green": "#157A55",
    "green_light": "#E7F6EF",
    "amber": "#9A5C00",
    "amber_light": "#FFF3D8",
    "red": "#B42318",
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
            fill=(23, 33, 47, 28),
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


def read_metrics(
    path: Path,
) -> tuple[
    dict[tuple[str, str, str], dict[str, float]],
    dict[tuple[str, str], dict[str, float]],
    dict[tuple[str, str], float],
]:
    metrics: dict[tuple[str, str, str], dict[str, float]] = {}
    changes: dict[tuple[str, str], dict[str, float]] = {}
    ratios: dict[tuple[str, str], float] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        parts = raw.split()
        if not parts:
            continue
        if parts[0] == "metric" and len(parts) >= 5:
            condition, source, scope = parts[1:4]
            metrics[(condition, source, scope)] = {
                key: float(value)
                for key, value in (token.split("=", 1) for token in parts[4:])
            }
        elif parts[0] == "change" and len(parts) >= 4:
            source, scope = parts[1:3]
            changes[(source, scope)] = {
                key: float(value)
                for key, value in (token.split("=", 1) for token in parts[3:])
            }
        elif parts[0] == "channel_ratio" and len(parts) >= 4:
            condition, source = parts[1:3]
            ratios[(condition, source)] = float(parts[3].split("=", 1)[1])
    return metrics, changes, ratios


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


def signed_percent(value: float, digits: int = 1) -> str:
    return f"{value:+.{digits}f}%"


def create_slide(results: Path) -> Image.Image:
    fits = {
        (source, condition): read_key_values(
            results / f"{source}_{condition}_edge_compton_edge_fit.txt"
        )
        for source in ("Co60", "Cs137")
        for condition in ("no_coupling", "optical_pad")
    }
    metrics, changes, channel_ratios = read_metrics(
        results / "final_module_no_vs_pad_metrics.txt"
    )

    edge_values: dict[tuple[str, str], float] = {
        key: float(value["edge"]) for key, value in fits.items()
    }
    edge_changes = {
        source: 100.0
        * (
            edge_values[(source, "optical_pad")]
            / edge_values[(source, "no_coupling")]
            - 1.0
        )
        for source in ("Co60", "Cs137")
    }

    base = Image.new("RGBA", (WIDTH, HEIGHT), COLORS["bg"])
    draw = ImageDraw.Draw(base)

    text(draw, (62, 42), "Final module: 무커플링 vs optical pad", 48, bold=True)
    text(
        draw,
        (64, 105),
        "Co-60 · Cs-137 각 1 h  |  조건별 background TTT 경과시간 정규화 차감  |  CH0+CH1  |  gain=1.0e7 가정 nominal NPE",
        20,
        COLORS["muted"],
    )

    draw.rounded_rectangle((60, 146, 1860, 236), radius=22, fill=COLORS["navy"])
    text(
        draw,
        (92, 191),
        "Optical pad 조건에서 effective edge가 두 선원 모두 약 4–5% 높게 관찰됨",
        29,
        COLORS["white"],
        True,
        "lm",
    )
    draw.rounded_rectangle((1508, 164, 1828, 218), radius=16, fill="#2B527F")
    text(
        draw,
        (1668, 191),
        f"Co {signed_percent(edge_changes['Co60'])}  |  Cs {signed_percent(edge_changes['Cs137'])}",
        21,
        "#FFE1D0",
        True,
        "mm",
    )

    plot_boxes = [(60, 266, 636, 706), (656, 266, 1232, 706)]
    for box in plot_boxes:
        card(base, box)
    co_plot = fit_image(results / "Co60_no_vs_pad_overlay.png", (548, 362))
    cs_plot = fit_image(results / "Cs137_no_vs_pad_overlay.png", (548, 362))
    base.paste(co_plot, (74, 282))
    base.paste(cs_plot, (670, 282))
    draw = ImageDraw.Draw(base)
    text(
        draw,
        (348, 675),
        f"{edge_values[('Co60', 'no_coupling')]:.1f} → {edge_values[('Co60', 'optical_pad')]:.1f} NPE  ({signed_percent(edge_changes['Co60'])})",
        22,
        COLORS["pad"],
        True,
        "mm",
    )
    text(
        draw,
        (944, 675),
        f"{edge_values[('Cs137', 'no_coupling')]:.1f} → {edge_values[('Cs137', 'optical_pad')]:.1f} NPE  ({signed_percent(edge_changes['Cs137'])})†",
        22,
        COLORS["pad"],
        True,
        "mm",
    )

    table_box = (1252, 266, 1860, 706)
    card(base, table_box)
    draw = ImageDraw.Draw(base)
    text(draw, (1282, 304), "Total response 요약", 28, bold=True)
    headers = [("지표", 1324), ("무커플링", 1518), ("Pad", 1663), ("변화", 1798)]
    for label, x in headers:
        text(draw, (x, 356), label, 17, COLORS["muted"], True, "mm")
    draw.line((1282, 378, 1830, 378), fill=COLORS["line"], width=2)

    rows = [
        ("Co edge", "Co60", "edge", 414),
        ("Cs edge†", "Cs137", "edge", 463),
        ("Co P90", "Co60", "p90", 536),
        ("Cs P90", "Cs137", "p90", 585),
    ]
    for label, source, kind, y in rows:
        text(draw, (1290, y), label, 20, bold=True, anchor="lm")
        if kind == "edge":
            no_value = edge_values[(source, "no_coupling")]
            pad_value = edge_values[(source, "optical_pad")]
            change = edge_changes[source]
        else:
            no_value = metrics[("no_coupling", source, "total")]["p90"]
            pad_value = metrics[("optical_pad", source, "total")]["p90"]
            change = changes[(source, "total")]["percent"]
        text(draw, (1518, y), f"{no_value:.1f}", 21, COLORS["no"], True, "mm")
        text(draw, (1663, y), f"{pad_value:.1f}", 21, COLORS["pad"], True, "mm")
        text(draw, (1798, y), signed_percent(change), 21, COLORS["green"], True, "mm")
    draw.line((1282, 498, 1830, 498), fill=COLORS["line"], width=2)
    draw.rounded_rectangle((1282, 620, 1830, 676), radius=14, fill=COLORS["green_light"])
    text(
        draw,
        (1556, 648),
        "Total P90도 +2.6–3.4%로 같은 방향",
        20,
        COLORS["green"],
        True,
        "mm",
    )

    channel_box = (60, 734, 1095, 1009)
    interpretation_box = (1115, 734, 1860, 1009)
    card(base, channel_box, shadow=False)
    card(
        base,
        interpretation_box,
        fill=COLORS["blue_light"],
        outline="#B8CFF0",
        shadow=False,
    )
    draw = ImageDraw.Draw(base)

    text(draw, (88, 774), "채널별 P90 — 변화는 CH0 중심", 27, bold=True)
    headers = [("Source", 132), ("CH0  No → Pad", 390), ("CH1  No → Pad", 675), ("CH1/CH0", 950)]
    for label, x in headers:
        text(draw, (x, 818), label, 18, COLORS["muted"], True, "mm")
    draw.line((88, 838, 1066, 838), fill=COLORS["line"], width=2)
    for label, source, y in [("Co-60", "Co60", 882), ("Cs-137", "Cs137", 936)]:
        text(draw, (132, y), label, 21, bold=True, anchor="mm")
        for scope, x in (("ch0", 390), ("ch1", 675)):
            no_value = metrics[("no_coupling", source, scope)]["p90"]
            pad_value = metrics[("optical_pad", source, scope)]["p90"]
            delta = changes[(source, scope)]["percent"]
            color = COLORS["pad"] if scope == "ch0" else COLORS["ink"]
            text(
                draw,
                (x, y),
                f"{no_value:.1f} → {pad_value:.1f}  ({signed_percent(delta)})",
                20,
                color,
                scope == "ch0",
                "mm",
            )
        no_ratio = channel_ratios[("no_coupling", source)]
        pad_ratio = channel_ratios[("optical_pad", source)]
        text(draw, (950, y), f"{no_ratio:.3f} → {pad_ratio:.3f}", 20, bold=True, anchor="mm")
    text(
        draw,
        (90, 982),
        "CH0: +3.5–5.1%  ·  CH1: −0.2–+1.3%  → 양채널의 균일한 개선은 아님",
        18,
        COLORS["amber"],
        True,
    )

    text(draw, (1145, 774), "해석", 27, COLORS["navy"], True)
    draw.rounded_rectangle((1145, 809, 1830, 863), radius=14, fill="#D7E6FA")
    text(
        draw,
        (1488, 836),
        "현재 조립체의 nominal charge response가 소폭 증가",
        21,
        COLORS["navy"],
        True,
        "mm",
    )
    text(draw, (1148, 902), "• 두 선원의 일관된 edge 이동은 응답 증가를 지지", 18)
    text(draw, (1148, 934), "• Pad 고유 투과율 또는 절대 photon 수 증가율은 아님", 18, COLORS["red"], True)
    text(draw, (1148, 966), "• A–B–A 재조립 반복 + run별 SPE gain으로 인과 검증 필요", 18)

    draw.line((60, 1032, 1860, 1032), fill=COLORS["line"], width=2)
    text(
        draw,
        (62, 1057),
        "서로 다른 날짜·재조립 run · paired fit-window 점검: Co +4.2–5.3%, Cs +3.7–4.6% · † Cs empirical fit은 model-dependent (χ²/ndf≈5.3)",
        15,
        COLORS["muted"],
        anchor="lm",
    )
    text(draw, (1858, 1057), dt.date.today().isoformat(), 15, COLORS["muted"], anchor="rm")
    return base.convert("RGB")


def main() -> None:
    if len(sys.argv) > 2:
        raise SystemExit("Usage: make_final_module_no_vs_pad_summary_slide.py [RESULTS_DIR]")
    results = (
        Path(sys.argv[1]).resolve()
        if len(sys.argv) == 2
        else Path(__file__).resolve().parents[2] / "results/compton_edge/final_module_no_vs_pad_20260819"
    )
    required = [
        "Co60_no_vs_pad_overlay.png",
        "Cs137_no_vs_pad_overlay.png",
        "final_module_no_vs_pad_metrics.txt",
    ] + [
        f"{source}_{condition}_edge_compton_edge_fit.txt"
        for source in ("Co60", "Cs137")
        for condition in ("no_coupling", "optical_pad")
    ]
    missing = [results / name for name in required if not (results / name).exists()]
    if missing:
        raise SystemExit("Missing required result files:\n" + "\n".join(map(str, missing)))

    slide = create_slide(results)
    stem = results / "final_module_no_coupling_vs_optical_pad_summary_slide"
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
