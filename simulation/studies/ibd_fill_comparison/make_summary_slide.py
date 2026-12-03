#!/usr/bin/env python3
"""Build a one-slide summary of the MD IBD fill comparison.

The ROOT macro in this directory creates the three data plots.  This script
then combines those plots, the final comparison JSON, and a deliberately
schematic detector drawing into 1920x1080 PNG/PDF/PPTX outputs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont


WIDTH, HEIGHT = 1920, 1080
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[2]
ASSET_MACRO = SCRIPT_DIR / "make_summary_assets.C"
ASSET_NAMES = {
    "positron": "slide_positron_spectrum.png",
    "npe": "slide_npe_spectrum.png",
    "position": "slide_generation_xz.png",
}

FONT_REGULAR = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

COLORS = {
    "bg": "#F4F7FB",
    "white": "#FFFFFF",
    "ink": "#172230",
    "muted": "#596678",
    "line": "#D7E0EB",
    "navy": "#12345B",
    "blue": "#1769E0",
    "blue_light": "#EAF2FF",
    "orange": "#E66A00",
    "orange_light": "#FFF0E1",
    "green": "#167A53",
    "green_light": "#E8F6F0",
    "amber": "#925A00",
    "amber_light": "#FFF4DB",
    "steel": "#6F7B8D",
    "steel_dark": "#334155",
    "gdls": "#2F6FE4",
    "acrylic": "#BCEAF4",
    "cement": "#F59E0B",
    "pmt": "#24344D",
    "pmt_glass": "#8FB9CC",
    "pmt_case": "#111827",
    "pmt_active": "#5EE6C4",
    "ptfe": "#22C7C9",
    "air": "#F8FAFC",
}


class SlideError(RuntimeError):
    """Raised for invalid inputs or incomplete slide output."""


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_BOLD if bold else FONT_REGULAR
    try:
        return ImageFont.truetype(path, size=size)
    except OSError as error:
        raise SlideError(f"required Korean font is unavailable: {path}") from error


def draw_text(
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
            (x0 + 5, y0 + 7, x1 + 5, y1 + 7),
            radius=20,
            fill=(23, 34, 48, 26),
        )
        base.alpha_composite(layer.filter(ImageFilter.GaussianBlur(9)))
    ImageDraw.Draw(base).rounded_rectangle(
        box, radius=20, fill=fill, outline=outline, width=2
    )


def read_comparison(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SlideError(f"comparison JSON does not exist: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SlideError(f"cannot read comparison JSON: {error}") from error
    if not isinstance(value, dict) or not isinstance(value.get("samples"), dict):
        raise SlideError("comparison JSON does not contain the expected samples object")
    if not isinstance(value.get("comparison"), dict):
        raise SlideError("comparison JSON does not contain the expected comparison object")
    return value


def require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SlideError(f"{label} must be an object")
    return value


def require_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SlideError(f"{label} must be numeric")
    return float(value)


def require_integer(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise SlideError(f"{label} must be a positive integer")
    return value


def root_string(value: Path) -> str:
    return str(value.resolve()).replace("\\", "\\\\").replace('"', '\\"')


def generate_assets(results: Path, output: Path) -> None:
    root = shutil.which("root")
    if root is None:
        raise SlideError("ROOT executable is unavailable")
    if not ASSET_MACRO.is_file():
        raise SlideError(f"plot macro does not exist: {ASSET_MACRO}")
    for filename in ("full_fill.root", "underfill_2L.root"):
        path = results / filename
        if not path.is_file():
            raise SlideError(f"required ROOT input does not exist: {path}")
    invocation = (
        f'{root_string(ASSET_MACRO)}('
        f'"{root_string(results)}","{root_string(output)}")'
    )
    try:
        subprocess.run([root, "-l", "-b", "-q", invocation], check=True)
    except subprocess.CalledProcessError as error:
        raise SlideError(f"ROOT plot generation failed with status {error.returncode}") from error


def validate_assets(output: Path) -> dict[str, Path]:
    assets = {key: output / name for key, name in ASSET_NAMES.items()}
    for label, path in assets.items():
        if not path.is_file() or path.stat().st_size <= 0:
            raise SlideError(f"{label} plot is missing or empty: {path}")
        try:
            with Image.open(path) as image:
                image.verify()
        except (OSError, SyntaxError) as error:
            raise SlideError(f"{label} plot is not a readable image: {path}") from error
    return assets


def fit_image(path: Path, target: tuple[int, int]) -> Image.Image:
    image = Image.open(path).convert("RGB")
    target_width, target_height = target
    scale = min(target_width / image.width, target_height / image.height)
    resized = image.resize(
        (round(image.width * scale), round(image.height * scale)),
        Image.Resampling.LANCZOS,
    )
    canvas = Image.new("RGB", target, COLORS["white"])
    canvas.paste(
        resized,
        ((target_width - resized.width) // 2, (target_height - resized.height) // 2),
    )
    return canvas


def dashed_line(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    fill: str,
    width: int = 3,
    dash: int = 8,
    gap: int = 5,
) -> None:
    x0, y0 = start
    x1, y1 = end
    distance = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    if distance <= 0:
        return
    step = dash + gap
    position = 0.0
    while position < distance:
        stop = min(position + dash, distance)
        sx = round(x0 + (x1 - x0) * position / distance)
        sy = round(y0 + (y1 - y0) * position / distance)
        ex = round(x0 + (x1 - x0) * stop / distance)
        ey = round(y0 + (y1 - y0) * stop / distance)
        draw.line((sx, sy, ex, ey), fill=fill, width=width)
        position += step


def dashed_rectangle(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    fill: str,
    width: int = 3,
) -> None:
    x0, y0, x1, y1 = box
    dashed_line(draw, (x0, y0), (x1, y0), fill, width)
    dashed_line(draw, (x1, y0), (x1, y1), fill, width)
    dashed_line(draw, (x1, y1), (x0, y1), fill, width)
    dashed_line(draw, (x0, y1), (x0, y0), fill, width)


def draw_pmt(
    draw: ImageDraw.ImageDraw,
    face_x: int,
    center_y: int,
    direction: int,
) -> None:
    """Draw the case-equipped H6527 as a compact symbolic axial section.

    Radial proportions use the nominal Hamamatsu outline dimensions: a
    diameter-142 mm magnetic shield case, diameter-133 mm R1250 glass,
    diameter-120 mm active photocathode, and diameter-74 mm rear socket
    housing.  Axial lengths are compressed to fit the slide; in particular,
    the black case thickness is exaggerated so that the shell remains visible.
    """
    if direction not in (-1, 1):
        raise ValueError("PMT direction must be -1 or +1")

    case_half = 29
    glass_half = round(case_half * 133.0 / 142.0)
    active_half = round(case_half * 120.0 / 142.0)
    housing_half = round(case_half * 74.0 / 142.0)

    def axial_box(
        start: int,
        stop: int,
        top: int,
        bottom: int,
    ) -> tuple[int, int, int, int]:
        return (min(start, stop), top, max(start, stop), bottom)

    # R1250 borosilicate envelope.  This is deliberately shown through the
    # case so the optical face and the smaller active photocathode are clear.
    wide_end = face_x + 43 * direction
    taper_end = face_x + 68 * direction
    glass_end = face_x + 78 * direction
    glass_points = [
        (face_x, center_y - glass_half),
        (wide_end, center_y - glass_half),
        (taper_end, center_y - 12),
        (glass_end, center_y - 12),
        (glass_end, center_y + 12),
        (taper_end, center_y + 12),
        (wide_end, center_y + glass_half),
        (face_x, center_y + glass_half),
    ]
    draw.polygon(
        glass_points,
        fill=COLORS["pmt_glass"],
        outline=COLORS["steel_dark"],
    )

    # The case front is set back by the specified 1 mm from the glass plane.
    # Two pixels make that otherwise sub-pixel feature legible in this inset.
    case_front = face_x + 2 * direction
    case_end = face_x + 69 * direction
    shell_inner_half = case_half - 3
    draw.rectangle(
        axial_box(
            case_front,
            case_end,
            center_y - case_half,
            center_y - shell_inner_half,
        ),
        fill=COLORS["pmt_case"],
    )
    draw.rectangle(
        axial_box(
            case_front,
            case_end,
            center_y + shell_inner_half,
            center_y + case_half,
        ),
        fill=COLORS["pmt_case"],
    )

    # Black tape at the neck and the integrated voltage-divider/socket housing.
    tape_start = face_x + 68 * direction
    tape_end = face_x + 78 * direction
    draw.rectangle(
        axial_box(tape_start, tape_end, center_y - 14, center_y + 14),
        fill=COLORS["pmt_case"],
    )
    housing_start = face_x + 78 * direction
    housing_end = face_x + 108 * direction
    draw.rectangle(
        axial_box(
            housing_start,
            housing_end,
            center_y - housing_half,
            center_y + housing_half,
        ),
        fill=COLORS["pmt"],
        outline=COLORS["steel_dark"],
        width=1,
    )

    # Flat glass face and its diameter-120 mm active region.
    draw.line(
        (face_x, center_y - glass_half, face_x, center_y + glass_half),
        fill=COLORS["pmt_glass"],
        width=3,
    )
    draw.line(
        (face_x, center_y - active_half, face_x, center_y + active_half),
        fill=COLORS["pmt_active"],
        width=2,
    )


def draw_geometry_schematic(
    base: Image.Image,
    box: tuple[int, int, int, int],
    headspace_height_mm: float,
) -> None:
    x0, y0, x1, y1 = box
    card(base, box)
    draw = ImageDraw.Draw(base)
    draw_text(draw, (x0 + 24, y0 + 24), "Geometry / optical boundary", 25, bold=True)
    draw_text(draw, (x1 - 24, y0 + 27), "schematic · not to scale", 14,
              COLORS["muted"], anchor="ra")

    # Longitudinal x-z section.  The bright dashed line is intentionally
    # symbolic: the PTFE response is an optical surface and occupies no Geant4
    # volume or geometric thickness.
    long_left = x0 + 135
    long_right = x0 + 335
    center_y = y0 + 142
    vessel_top = center_y - 31
    vessel_bottom = center_y + 31
    draw.rectangle(
        (long_left - 3, vessel_top - 3, long_right + 3, vessel_bottom + 3),
        fill=COLORS["steel"],
        outline=COLORS["steel_dark"],
        width=2,
    )
    draw.rectangle(
        (long_left, vessel_top, long_right, vessel_bottom),
        fill=COLORS["gdls"],
    )
    dashed_rectangle(
        draw,
        (long_left, vessel_top, long_right, vessel_bottom),
        COLORS["ptfe"],
        width=3,
    )
    # Acrylic window and effective RTV27905 optical-gel layer at each end.
    draw.rectangle(
        (long_left - 10, vessel_top - 3, long_left - 4, vessel_bottom + 3),
        fill=COLORS["acrylic"], outline=COLORS["steel_dark"], width=1,
    )
    draw.rectangle(
        (long_right + 4, vessel_top - 3, long_right + 10, vessel_bottom + 3),
        fill=COLORS["acrylic"], outline=COLORS["steel_dark"], width=1,
    )
    # Preserve the Ø143 gel / Ø142 H6527-case distinction by one visible pixel.
    # Only the central Ø133 region meets R1250 glass; Ø120 is photosensitive.
    gel_half = 30
    draw.rectangle(
        (long_left - 14, center_y - gel_half, long_left - 11, center_y + gel_half),
        fill=COLORS["cement"],
    )
    draw.rectangle(
        (long_right + 11, center_y - gel_half, long_right + 14, center_y + gel_half),
        fill=COLORS["cement"],
    )
    draw_pmt(draw, long_left - 14, center_y, -1)
    draw_pmt(draw, long_right + 14, center_y, +1)
    draw_text(draw, ((long_left + long_right) // 2, center_y), "Gd-LS",
              18, COLORS["white"], True, "mm")
    draw_text(draw, (x0 + 24, y0 + 68), "Longitudinal x–z · full fill", 16,
              COLORS["muted"], True)
    dim_y = vessel_bottom + 22
    draw.line((long_left, dim_y, long_right, dim_y), fill=COLORS["muted"], width=1)
    draw.line((long_left, dim_y - 5, long_left, dim_y + 5), fill=COLORS["muted"], width=1)
    draw.line((long_right, dim_y - 5, long_right, dim_y + 5), fill=COLORS["muted"], width=1)
    draw_text(draw, ((long_left + long_right) // 2, dim_y + 12), "1000 mm active length",
              13, COLORS["muted"], anchor="ma")
    draw_text(
        draw,
        (x0 + 25, y0 + 238),
        "RTV Ø143×2 · H6527: case Ø142 / glass Ø133 / active Ø120 / rear Ø74 · case setback 1 mm",
        11,
        COLORS["muted"],
        True,
    )

    # Transverse y-z section for the exact 2 L-underfill option. The PTFE
    # stroke remains a visibility aid only.
    cross_left = x0 + 465
    cross_top = y0 + 100
    cross_size = 98
    draw_text(draw, (cross_left + cross_size // 2, y0 + 62),
              "Transverse y–z", 14, COLORS["muted"], True, "ma")
    draw_text(draw, (cross_left + cross_size // 2, y0 + 80),
              f"{headspace_height_mm:.3f} mm headspace", 13,
              COLORS["muted"], True, "ma")
    draw.rectangle(
        (cross_left - 4, cross_top - 4,
         cross_left + cross_size + 4, cross_top + cross_size + 4),
        fill=COLORS["steel"], outline=COLORS["steel_dark"], width=2,
    )
    draw.rectangle(
        (cross_left, cross_top, cross_left + cross_size, cross_top + cross_size),
        fill=COLORS["gdls"],
    )
    air_height = max(6, round(cross_size * headspace_height_mm / 170.0))
    draw.rectangle(
        (cross_left, cross_top, cross_left + cross_size, cross_top + air_height),
        fill=COLORS["air"],
    )
    dashed_rectangle(
        draw,
        (cross_left, cross_top, cross_left + cross_size, cross_top + cross_size),
        COLORS["ptfe"],
        width=3,
    )
    dashed_line(
        draw,
        (cross_left, cross_top + air_height),
        (cross_left + cross_size, cross_top + air_height),
        COLORS["orange"],
        width=2,
        dash=6,
        gap=4,
    )
    draw_text(draw, (cross_left + cross_size // 2, cross_top + air_height // 2),
              "air", 11, COLORS["muted"], True, "mm")
    draw_text(draw, (cross_left + cross_size // 2,
                     cross_top + air_height + (cross_size - air_height) // 2),
              "Gd-LS", 15, COLORS["white"], True, "mm")

    note_y = y1 - 76
    draw.rounded_rectangle(
        (x0 + 22, note_y, x1 - 22, y1 - 20),
        radius=12,
        fill="#E8FAFA",
        outline="#A5E6E7",
        width=1,
    )
    draw_text(draw, (x0 + 38, note_y + 17),
              "PTFE: provisional legacy curve · R≈0.898 at 420 nm · wet/dry uncalibrated",
              14, COLORS["ink"], True)
    draw_text(draw, (x0 + 38, note_y + 40),
              "Optical surface: geometry t=0 mm · bare SS fallback R≈0.56 at 420 nm",
              13, COLORS["muted"])


def paste_plot(
    base: Image.Image,
    box: tuple[int, int, int, int],
    title: str,
    source: Path,
    target: tuple[int, int],
    title_note: str | None = None,
) -> None:
    card(base, box)
    draw = ImageDraw.Draw(base)
    x0, y0, x1, _ = box
    draw_text(draw, (x0 + 24, y0 + 25), title, 25, bold=True)
    if title_note:
        draw_text(draw, (x1 - 24, y0 + 28), title_note, 14,
                  COLORS["muted"], anchor="ra")
    plot = fit_image(source, target)
    base.paste(plot, (x0 + (x1 - x0 - target[0]) // 2, y0 + 57))


def percent_text(value: float, decimals: int = 1) -> str:
    return f"{value:+.{decimals}f}%"


def create_slide(comparison: dict[str, Any], assets: dict[str, Path]) -> Image.Image:
    geometry = require_mapping(
        comparison.get("geometry_configuration"), "geometry_configuration"
    )
    underfill_volume_l = require_number(
        geometry.get("underfill_volume_L"),
        "geometry_configuration.underfill_volume_L",
    )
    headspace_height_mm = require_number(
        geometry.get("headspace_height_mm"),
        "geometry_configuration.headspace_height_mm",
    )
    if abs(underfill_volume_l - 2.0) > 1.0e-9:
        raise SlideError(
            f"summary slide expects the canonical 2 L underfill, got {underfill_volume_l} L"
        )
    samples = require_mapping(comparison.get("samples"), "samples")
    full = require_mapping(samples.get("full"), "samples.full")
    airgap = require_mapping(samples.get("airgap"), "samples.airgap")
    full_npe = require_mapping(full.get("npe"), "samples.full.npe")
    airgap_npe = require_mapping(airgap.get("npe"), "samples.airgap.npe")
    comparisons = require_mapping(comparison.get("comparison"), "comparison")
    npe_comparison = require_mapping(comparisons.get("npe"), "comparison.npe")

    n_full = require_integer(full_npe.get("n"), "samples.full.npe.n")
    n_airgap = require_integer(airgap_npe.get("n"), "samples.airgap.npe.n")
    if n_full != n_airgap:
        raise SlideError("full and 2 L-underfill event counts differ")
    full_mean = require_number(full_npe.get("mean"), "samples.full.npe.mean")
    airgap_mean = require_number(airgap_npe.get("mean"), "samples.airgap.npe.mean")
    full_sem = require_number(full_npe.get("sem"), "samples.full.npe.sem")
    airgap_sem = require_number(airgap_npe.get("sem"), "samples.airgap.npe.sem")
    percent = require_number(
        npe_comparison.get("mean_percent_change_airgap_vs_full"),
        "comparison.npe.mean_percent_change_airgap_vs_full",
    )
    percent_ci_value = npe_comparison.get("mean_percent_change_ci95_delta")
    if not isinstance(percent_ci_value, list) or len(percent_ci_value) != 2:
        raise SlideError("comparison.npe.mean_percent_change_ci95_delta is invalid")
    percent_ci = (
        require_number(percent_ci_value[0], "raw percent CI low"),
        require_number(percent_ci_value[1], "raw percent CI high"),
    )

    standard = require_mapping(
        comparisons.get("energy_standardized_npe"),
        "comparison.energy_standardized_npe",
    )
    standard_available = standard.get("available") is True
    standard_percent: float | None = None
    standard_ci: tuple[float, float] | None = None
    if standard_available:
        standard_comparison = require_mapping(
            standard.get("comparison"), "comparison.energy_standardized_npe.comparison"
        )
        standard_percent = require_number(
            standard_comparison.get("mean_percent_change_airgap_vs_full"),
            "energy-standardized percent change",
        )
        raw_ci = standard_comparison.get("mean_percent_change_ci95_delta")
        if not isinstance(raw_ci, list) or len(raw_ci) != 2:
            raise SlideError("energy-standardized percent CI is invalid")
        standard_ci = (
            require_number(raw_ci[0], "energy-standardized CI low"),
            require_number(raw_ci[1], "energy-standardized CI high"),
        )

    exposure_percent = require_number(
        comparisons.get("mass_weighted_npe_exposure_percent_change"),
        "comparison.mass_weighted_npe_exposure_percent_change",
    )
    volume_ratio = require_number(
        comparisons.get("modeled_gdls_volume_ratio_airgap_over_full"),
        "comparison.modeled_gdls_volume_ratio_airgap_over_full",
    )
    energy_ks = require_mapping(
        comparisons.get("ks_kinetic_energy"), "comparison.ks_kinetic_energy"
    )
    energy_ks_p = require_number(
        energy_ks.get("p_value_asymptotic"),
        "comparison.ks_kinetic_energy.p_value_asymptotic",
    )

    base = Image.new("RGBA", (WIDTH, HEIGHT), COLORS["bg"])
    draw = ImageDraw.Draw(base)
    draw_text(
        draw,
        (60, 39),
        f"PTFE 내부 반사면 적용: full fill vs 2 L underfill ({headspace_height_mm:.3f} mm)",
        43,
        bold=True,
    )
    draw_text(
        draw,
        (62, 101),
        f"RAT-PAC IBD[default] · {n_full:,} events/config · positron + annihilation γ · neutron off · RTV27905 Ø143×2 mm gel",
        19,
        COLORS["muted"],
    )

    draw.rounded_rectangle((60, 142, 1860, 235), radius=22, fill=COLORS["navy"])
    direction = "증가" if percent >= 0 else "감소"
    draw_text(draw, (92, 188),
              f"2 L underfill에서 event당 mean NPE {abs(percent):.1f}% {direction}",
              31, COLORS["white"], True, "lm")
    draw.rounded_rectangle((1118, 160, 1505, 218), radius=15, fill="#28517F")
    draw_text(draw, (1311, 189),
              f"95% CI  {percent_ci[0]:+.1f} … {percent_ci[1]:+.1f}%",
              20, COLORS["white"], True, "mm")
    draw.rounded_rectangle((1523, 160, 1828, 218), radius=15, fill="#28517F")
    draw_text(draw, (1675, 189),
              f"volume-weighted {exposure_percent:+.1f}%",
              19, "#BDE8D6", True, "mm")

    geometry_box = (60, 263, 650, 603)
    positron_box = (675, 263, 1260, 603)
    npe_box = (1285, 263, 1860, 603)
    draw_geometry_schematic(base, geometry_box, headspace_height_mm)
    paste_plot(
        base,
        positron_box,
        "Input positron spectrum",
        assets["positron"],
        (545, 268),
        f"KS p={energy_ks_p:.3f}",
    )
    paste_plot(
        base,
        npe_box,
        "Normalized total-NPE spectrum",
        assets["npe"],
        (535, 268),
        "99.5% display range",
    )

    position_box = (60, 626, 980, 1008)
    stats_box = (1005, 626, 1860, 1008)
    card(base, position_box)
    draw = ImageDraw.Draw(base)
    draw_text(draw, (84, 650), "Event generation position", 26, bold=True)
    draw_text(draw, (956, 654), "x–z density · volume-uniform", 15,
              COLORS["muted"], anchor="ra")
    position_plot = fit_image(assets["position"], (860, 300))
    base.paste(position_plot, (90, 688))

    card(base, stats_box, fill=COLORS["white"])
    draw = ImageDraw.Draw(base)
    draw_text(draw, (1034, 650), f"{n_full:,}/config comparison", 26, bold=True)
    draw.rounded_rectangle((1032, 687, 1832, 755), radius=16,
                           fill=COLORS["orange_light"])
    draw_text(draw, (1056, 721), "Raw mean response", 19, COLORS["orange"], True, "lm")
    draw_text(draw, (1810, 721), percent_text(percent), 36,
              COLORS["orange"], True, "rm")

    draw_text(draw, (1038, 791), "Full Gd-LS", 18, COLORS["blue"], True)
    draw_text(draw, (1374, 791), f"{full_mean:.1f} ± {full_sem:.1f}", 22,
              COLORS["blue"], True, "ra")
    draw_text(draw, (1038, 827), "2 L underfill", 18, COLORS["orange"], True)
    draw_text(draw, (1374, 827), f"{airgap_mean:.1f} ± {airgap_sem:.1f}", 22,
              COLORS["orange"], True, "ra")
    draw_text(draw, (1038, 858), "mean NPE/event ± SEM", 14, COLORS["muted"])
    draw.line((1403, 783, 1403, 871), fill=COLORS["line"], width=2)

    draw_text(draw, (1430, 791), "Energy-standardized", 17, COLORS["muted"], True)
    if standard_percent is not None and standard_ci is not None:
        draw_text(draw, (1812, 794), percent_text(standard_percent), 23,
                  COLORS["green"], True, "ra")
        draw_text(draw, (1430, 825),
                  f"95% CI {standard_ci[0]:+.1f} … {standard_ci[1]:+.1f}%",
                  15, COLORS["muted"])
    else:
        draw_text(draw, (1812, 794), "unavailable", 20, COLORS["amber"], True, "ra")
    draw_text(draw, (1430, 856),
              f"Target-volume ratio  {volume_ratio:.4f}",
              16, COLORS["muted"])

    caveat_y = 893
    draw.rounded_rectangle((1032, caveat_y - 12, 1832, 982), radius=13,
                           fill=COLORS["amber_light"])
    caveats = [
        "Provisional PTFE R≈0.898 @420 nm: 3/4 borders; installed product and wet/dry response unknown",
        "Zero geometry thickness; bare stainless fallback R≈0.56 @420 nm",
        "Generic IBD; idealized RTV27905 (no gel ABSLENGTH); rare PMT thin-film loop kills are numerical",
    ]
    for index, value in enumerate(caveats):
        draw_text(draw, (1052, caveat_y + index * 29), f"• {value}", 15,
                  COLORS["ink"] if index < 2 else COLORS["amber"], index == 2)

    draw.line((60, 1030, 1860, 1030), fill=COLORS["line"], width=2)
    draw_text(draw, (62, 1055),
              "Normalized spectra use all events · symbolic geometry · H6527 black case is an opaque provisional surface (alloy/reflectance unmeasured)",
              14, COLORS["muted"], anchor="lm")
    draw_text(draw, (1858, 1055), dt.date.today().isoformat(), 16,
              COLORS["muted"], anchor="rm")
    return base.convert("RGB")


def write_pptx(image_path: Path, output_path: Path) -> None:
    """Reuse the project's validated single-image 16:9 PPTX packager."""
    helper_directory = PROJECT_ROOT / "analysis_code" / "compton_edge"
    helper_path = helper_directory / "make_optical_gel_summary_slide.py"
    if not helper_path.is_file():
        raise SlideError(f"PPTX helper is unavailable: {helper_path}")
    sys.path.insert(0, str(helper_directory))
    try:
        helper = importlib.import_module("make_optical_gel_summary_slide")
        writer = getattr(helper, "write_minimal_pptx", None)
        if not callable(writer):
            raise SlideError(f"PPTX helper has no write_minimal_pptx(): {helper_path}")
        writer(image_path, output_path)
    finally:
        try:
            sys.path.remove(str(helper_directory))
        except ValueError:
            pass


def save_slide(slide: Image.Image, output: Path, stem: str) -> dict[str, Path]:
    paths = {
        "png": output / f"{stem}.png",
        "pdf": output / f"{stem}.pdf",
        "pptx": output / f"{stem}.pptx",
    }
    slide.save(paths["png"], format="PNG", optimize=True)
    slide.save(paths["pdf"], format="PDF", resolution=144.0)
    write_pptx(paths["png"], paths["pptx"])
    for label, path in paths.items():
        if not path.is_file() or path.stat().st_size <= 0:
            raise SlideError(f"{label.upper()} slide is missing or empty: {path}")
    with Image.open(paths["png"]) as image:
        if image.size != (WIDTH, HEIGHT):
            raise SlideError(f"slide PNG has wrong size: {image.size}")
    return paths


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results_dir", type=Path, help="comparison result directory")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        help="asset/slide output directory (default: results directory)",
    )
    parser.add_argument(
        "--stem",
        default="ibd_fill_ptfe_summary_slide",
        help="output slide basename without extension",
    )
    parser.add_argument(
        "--skip-assets",
        action="store_true",
        help="reuse the three plot PNG files already present in the output directory",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    results = args.results_dir.resolve()
    if not results.is_dir():
        raise SystemExit(f"make_summary_slide: results directory does not exist: {results}")
    output = (args.output_dir or results).resolve()
    output.mkdir(parents=True, exist_ok=True)
    if not args.stem or Path(args.stem).name != args.stem:
        raise SystemExit("make_summary_slide: --stem must be a plain filename stem")

    try:
        comparison = read_comparison(results / "comparison.json")
        if not args.skip_assets:
            generate_assets(results, output)
        assets = validate_assets(output)
        slide = create_slide(comparison, assets)
        slide_paths = save_slide(slide, output, args.stem)
    except SlideError as error:
        raise SystemExit(f"make_summary_slide: {error}") from error

    print("Summary slide outputs:")
    for path in [*assets.values(), *slide_paths.values()]:
        print(f"  {path}")


if __name__ == "__main__":
    main()
