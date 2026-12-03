#!/usr/bin/env python3
"""Create a one-slide Korean summary of no-coupling vs optical-gel data."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from PIL import Image, ImageDraw

import make_final_module_no_vs_pad_summary_slide as common


WIDTH, HEIGHT = common.WIDTH, common.HEIGHT
COLORS = dict(common.COLORS)
COLORS.update(
    {
        "gel": "#078A7A",
        "gel_light": "#E5F7F3",
        "gel_dark": "#05685D",
    }
)


def create_slide(results: Path) -> Image.Image:
    fits = {
        (source, condition): common.read_key_values(
            results / f"{source}_{condition}_edge_compton_edge_fit.txt"
        )
        for source in ("Co60", "Cs137")
        for condition in ("no_coupling", "optical_gel")
    }
    metrics, changes, channel_ratios = common.read_metrics(
        results / "final_module_no_vs_gel_metrics.txt"
    )
    edge_values = {
        key: float(value["edge"]) for key, value in fits.items()
    }
    edge_changes = {
        source: 100.0
        * (
            edge_values[(source, "optical_gel")]
            / edge_values[(source, "no_coupling")]
            - 1.0
        )
        for source in ("Co60", "Cs137")
    }

    base = Image.new("RGBA", (WIDTH, HEIGHT), COLORS["bg"])
    draw = ImageDraw.Draw(base)

    common.text(draw, (62, 42), "Final module: 무커플링 vs optical gel", 48, bold=True)
    common.text(
        draw,
        (64, 105),
        "Co-60 · Cs-137 각 1 h  |  조건별 background TTT 경과시간 정규화 차감  |  CH0+CH1  |  gain=1.0e7 가정 nominal NPE",
        20,
        COLORS["muted"],
    )

    draw.rounded_rectangle((60, 146, 1860, 236), radius=22, fill=COLORS["navy"])
    common.text(
        draw,
        (92, 191),
        "Gel 조건에서 두 선원 spectrum이 우측 이동 — edge +29–36%, P90 +21–29%",
        29,
        COLORS["white"],
        True,
        "lm",
    )
    draw.rounded_rectangle((1508, 164, 1828, 218), radius=16, fill="#285A78")
    common.text(
        draw,
        (1668, 191),
        f"Co {common.signed_percent(edge_changes['Co60'])}  |  Cs {common.signed_percent(edge_changes['Cs137'])}",
        21,
        "#C9F5EB",
        True,
        "mm",
    )

    plot_boxes = [(60, 266, 636, 706), (656, 266, 1232, 706)]
    for box in plot_boxes:
        common.card(base, box)
    co_plot = common.fit_image(results / "Co60_no_vs_gel_overlay.png", (548, 362))
    cs_plot = common.fit_image(results / "Cs137_no_vs_gel_overlay.png", (548, 362))
    base.paste(co_plot, (74, 282))
    base.paste(cs_plot, (670, 282))
    draw = ImageDraw.Draw(base)
    common.text(
        draw,
        (348, 675),
        f"{edge_values[('Co60', 'no_coupling')]:.1f} → {edge_values[('Co60', 'optical_gel')]:.1f} NPE  ({common.signed_percent(edge_changes['Co60'])})†",
        22,
        COLORS["gel"],
        True,
        "mm",
    )
    common.text(
        draw,
        (944, 675),
        f"{edge_values[('Cs137', 'no_coupling')]:.1f} → {edge_values[('Cs137', 'optical_gel')]:.1f} NPE  ({common.signed_percent(edge_changes['Cs137'])})†",
        22,
        COLORS["gel"],
        True,
        "mm",
    )

    table_box = (1252, 266, 1860, 706)
    common.card(base, table_box)
    draw = ImageDraw.Draw(base)
    common.text(draw, (1282, 304), "Total response 요약", 28, bold=True)
    headers = [("지표", 1324), ("무커플링", 1518), ("Gel", 1663), ("변화", 1798)]
    for label, x in headers:
        common.text(draw, (x, 356), label, 17, COLORS["muted"], True, "mm")
    draw.line((1282, 378, 1830, 378), fill=COLORS["line"], width=2)

    rows = [
        ("Co edge†", "Co60", "edge", 414),
        ("Cs edge†", "Cs137", "edge", 463),
        ("Co P90", "Co60", "p90", 536),
        ("Cs P90", "Cs137", "p90", 585),
    ]
    for label, source, kind, y in rows:
        common.text(draw, (1290, y), label, 20, bold=True, anchor="lm")
        if kind == "edge":
            no_value = edge_values[(source, "no_coupling")]
            gel_value = edge_values[(source, "optical_gel")]
            change = edge_changes[source]
        else:
            no_value = metrics[("no_coupling", source, "total")]["p90"]
            gel_value = metrics[("optical_gel", source, "total")]["p90"]
            change = changes[(source, "total")]["percent"]
        common.text(draw, (1518, y), f"{no_value:.1f}", 21, COLORS["no"], True, "mm")
        common.text(draw, (1663, y), f"{gel_value:.1f}", 21, COLORS["gel"], True, "mm")
        common.text(draw, (1798, y), common.signed_percent(change), 21, COLORS["green"], True, "mm")
    draw.line((1282, 498, 1830, 498), fill=COLORS["line"], width=2)
    draw.rounded_rectangle((1282, 620, 1830, 676), radius=14, fill=COLORS["gel_light"])
    common.text(
        draw,
        (1556, 648),
        "P90에서도 +21–29% 우측 이동 확인",
        20,
        COLORS["gel_dark"],
        True,
        "mm",
    )

    channel_box = (60, 734, 1095, 1009)
    interpretation_box = (1115, 734, 1860, 1009)
    common.card(base, channel_box, shadow=False)
    common.card(
        base,
        interpretation_box,
        fill=COLORS["gel_light"],
        outline="#A8DDD4",
        shadow=False,
    )
    draw = ImageDraw.Draw(base)
    common.text(draw, (88, 774), "채널별 P90 — 양 채널이 함께 증가", 27, bold=True)
    headers = [("Source", 132), ("CH0  No → Gel", 390), ("CH1  No → Gel", 675), ("CH1/CH0", 950)]
    for label, x in headers:
        common.text(draw, (x, 818), label, 18, COLORS["muted"], True, "mm")
    draw.line((88, 838, 1066, 838), fill=COLORS["line"], width=2)
    for label, source, y in [("Co-60", "Co60", 882), ("Cs-137", "Cs137", 936)]:
        common.text(draw, (132, y), label, 21, bold=True, anchor="mm")
        for scope, x in (("ch0", 390), ("ch1", 675)):
            no_value = metrics[("no_coupling", source, scope)]["p90"]
            gel_value = metrics[("optical_gel", source, scope)]["p90"]
            delta = changes[(source, scope)]["percent"]
            common.text(
                draw,
                (x, y),
                f"{no_value:.1f} → {gel_value:.1f}  ({common.signed_percent(delta)})",
                20,
                COLORS["gel"],
                True,
                "mm",
            )
        no_ratio = channel_ratios[("no_coupling", source)]
        gel_ratio = channel_ratios[("optical_gel", source)]
        common.text(draw, (950, y), f"{no_ratio:.3f} → {gel_ratio:.3f}", 20, bold=True, anchor="mm")
    common.text(
        draw,
        (90, 982),
        "Co: CH0/CH1 모두 +28.4%  ·  Cs: +18.2%/+17.0%  → 접촉 비대칭 징후 없음",
        18,
        COLORS["gel_dark"],
        True,
    )

    common.text(draw, (1145, 774), "해석", 27, COLORS["navy"], True)
    draw.rounded_rectangle((1145, 809, 1830, 863), radius=14, fill="#CDEEE8")
    common.text(
        draw,
        (1488, 836),
        "Gel에서 nominal collected-charge response가 뚜렷이 증가",
        21,
        COLORS["gel_dark"],
        True,
        "mm",
    )
    common.text(draw, (1148, 902), "• 두 채널이 거의 같은 비율로 증가 → 균형 유지", 18)
    common.text(draw, (1148, 934), "• Co/Cs 증가폭이 달라 단일 gel 배수로 일반화하지 않음", 18, COLORS["amber"], True)
    common.text(draw, (1148, 966), "• 절대 photon 수 또는 gel 고유 투과율 증가율은 아님", 18, COLORS["red"], True)

    draw.line((60, 1032, 1860, 1032), fill=COLORS["line"], width=2)
    common.text(
        draw,
        (62, 1057),
        "서로 다른 날짜·재조립 run · run별 SPE gain 미보정 · † 동일 erfc 규칙의 empirical edge marker; Gel fit residual 큼 (χ²/ndf Co 40.5, Cs 57.7)",
        15,
        COLORS["muted"],
        anchor="lm",
    )
    common.text(draw, (1858, 1057), dt.date.today().isoformat(), 15, COLORS["muted"], anchor="rm")
    return base.convert("RGB")


def main() -> None:
    if len(sys.argv) > 2:
        raise SystemExit("Usage: make_final_module_no_vs_gel_summary_slide.py [RESULTS_DIR]")
    results = (
        Path(sys.argv[1]).resolve()
        if len(sys.argv) == 2
        else Path(__file__).resolve().parents[2] / "results/compton_edge/final_module_no_vs_gel_20260819"
    )
    required = [
        "Co60_no_vs_gel_overlay.png",
        "Cs137_no_vs_gel_overlay.png",
        "final_module_no_vs_gel_metrics.txt",
    ] + [
        f"{source}_{condition}_edge_compton_edge_fit.txt"
        for source in ("Co60", "Cs137")
        for condition in ("no_coupling", "optical_gel")
    ]
    missing = [results / name for name in required if not (results / name).exists()]
    if missing:
        raise SystemExit("Missing required result files:\n" + "\n".join(map(str, missing)))

    slide = create_slide(results)
    stem = results / "final_module_no_coupling_vs_optical_gel_summary_slide"
    png_path = stem.with_suffix(".png")
    pdf_path = stem.with_suffix(".pdf")
    pptx_path = stem.with_suffix(".pptx")
    slide.save(png_path, format="PNG", optimize=True)
    slide.save(pdf_path, format="PDF", resolution=144.0)
    common.write_minimal_pptx(png_path, pptx_path)
    print(png_path)
    print(pdf_path)
    print(pptx_path)


if __name__ == "__main__":
    main()
