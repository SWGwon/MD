#!/usr/bin/env python3
"""Render the final-module Cs-137 Data/MC comparison using fitted edge markers.

The comparison metric is the mean of successful fits in a 3x3 fit-window
scan.  P90 is used only to place a scale-covariant fit window; it is not drawn
or compared on the slide.  The same linear-background + smeared-erfc model and
the same normalized window rule are applied to Data, R_eff=0.60 MC, and the
uncorrected MC.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import zipfile

from PIL import Image, ImageDraw, ImageFilter, ImageFont


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
DEFAULT_RESULTS = REPO_ROOT / "results/data_mc/systematics/cs137_offsets_final_module_20260819"
DEFAULT_EDGE_DIR = DEFAULT_RESULTS / "edge_reanalysis"
DEFAULT_FINAL_MC = (
    REPO_ROOT / "results/simulation/data_mc_optical_scan"
    / "20260820_cs137_offset_calibrated_100000evt_edge"
)
DEFAULT_UNCORRECTED_MC = (
    REPO_ROOT / "results/simulation/data_mc_optical_scan"
    / "20260820_cs137_offset_provisional_100000evt_edge"
)
PPTX_HELPER_DIR = REPO_ROOT / "analysis_code/compton_edge"
PPTX_HELPER = PPTX_HELPER_DIR / "make_optical_gel_summary_slide.py"

WIDTH, HEIGHT = 1920, 1080
FONT_REGULAR = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

COLORS = {
    "bg": "#F4F7FB",
    "white": "#FFFFFF",
    "ink": "#172230",
    "muted": "#5C697A",
    "line": "#D7E0EB",
    "navy": "#12345B",
    "blue": "#1769E0",
    "blue_light": "#EAF2FF",
    "green": "#167A53",
    "red": "#C4322B",
    "red_light": "#FDECEA",
    "amber": "#925A00",
    "amber_light": "#FFF4DB",
    "gray_light": "#EEF2F6",
}


class SlideError(RuntimeError):
    """Raised when an input or generated artifact fails validation."""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the edge-based Data/MC slide")
    parser.add_argument("results_dir", nargs="?", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--edge-dir", type=Path, default=DEFAULT_EDGE_DIR)
    parser.add_argument("--final-mc", type=Path, default=DEFAULT_FINAL_MC)
    parser.add_argument("--uncorrected-mc", type=Path, default=DEFAULT_UNCORRECTED_MC)
    parser.add_argument("--stem", default="data_mc_final_summary_slide")
    return parser.parse_args()


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_BOLD if bold else FONT_REGULAR
    try:
        return ImageFont.truetype(path, size=size)
    except OSError as error:
        raise SlideError(f"required font is unavailable: {path}") from error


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
    *,
    fill: str = COLORS["white"],
    outline: str = COLORS["line"],
    shadow: bool = True,
    radius: int = 22,
) -> None:
    x0, y0, x1, y1 = box
    if shadow:
        layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
        layer_draw = ImageDraw.Draw(layer)
        layer_draw.rounded_rectangle(
            (x0 + 5, y0 + 7, x1 + 5, y1 + 7), radius=radius,
            fill=(23, 34, 48, 27),
        )
        base.alpha_composite(layer.filter(ImageFilter.GaussianBlur(9)))
    ImageDraw.Draw(base).rounded_rectangle(
        box, radius=radius, fill=fill, outline=outline, width=2
    )


def load_json(path: Path) -> dict:
    if not path.is_file() or path.stat().st_size == 0:
        raise SlideError(f"required JSON is missing/empty: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SlideError(f"cannot read JSON {path}: {error}") from error
    if not isinstance(value, dict):
        raise SlideError(f"JSON root must be an object: {path}")
    return value


def read_key_values(path: Path) -> dict[str, str]:
    if not path.is_file() or path.stat().st_size == 0:
        raise SlideError(f"required fit summary is missing/empty: {path}")
    result: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        fields = line.split(maxsplit=1)
        if len(fields) == 2 and fields[0] not in result:
            result[fields[0]] = fields[1]
    return result


def number(mapping: dict[str, str], key: str, path: Path) -> float:
    try:
        value = float(mapping[key])
    except (KeyError, ValueError) as error:
        raise SlideError(f"missing/invalid {key} in {path}") from error
    if not math.isfinite(value):
        raise SlideError(f"non-finite {key} in {path}")
    return value


def integer(mapping: dict[str, str], key: str, path: Path) -> int:
    value = number(mapping, key, path)
    if value != int(value):
        raise SlideError(f"non-integer {key} in {path}")
    return int(value)


def load_edge_result(edge_dir: Path, stem: str) -> tuple[dict, list[Path]]:
    fit_path = edge_dir / f"{stem}_edge_hs_compton_edge_fit.txt"
    scan_path = edge_dir / f"{stem}_edge_hs_compton_edge_scan.txt"
    fit = read_key_values(fit_path)
    scan = read_key_values(scan_path)
    if fit.get("model") != "erfc_linear" or scan.get("model") != "erfc_linear":
        raise SlideError(f"{stem} must use erfc_linear for fit and scan")
    n_good = integer(scan, "n_good", scan_path)
    n_total = integer(scan, "n_total", scan_path)
    if n_total != 9 or n_good < 6:
        raise SlideError(f"{stem} range scan has only {n_good}/{n_total} good fits")
    result = {
        "edge": number(scan, "edge_mean", scan_path),
        "range_rms": number(scan, "edge_rms", scan_path),
        "edge_min": number(scan, "edge_min", scan_path),
        "edge_max": number(scan, "edge_max", scan_path),
        "n_good": n_good,
        "n_total": n_total,
        "nominal_edge": number(fit, "edge", fit_path),
        "fit_error": number(fit, "edge_error", fit_path),
        "fit_status": integer(fit, "status", fit_path),
        "chi2_ndf": number(fit, "chi2_ndf", fit_path),
        "pull_rms": number(fit, "pull_rms", fit_path),
        "warnings": fit.get("warnings", "none"),
    }
    return result, [fit_path, scan_path]


def load_gaussian_scan(edge_dir: Path, stem: str) -> tuple[dict, Path]:
    path = edge_dir / f"{stem}_edge_gaussian_hs_compton_edge_scan.txt"
    scan = read_key_values(path)
    if scan.get("model") != "erfc_gaussian":
        raise SlideError(f"{stem} model-dependence scan is not erfc_gaussian")
    return {
        "edge": number(scan, "edge_mean", path),
        "range_rms": number(scan, "edge_rms", path),
        "n_good": integer(scan, "n_good", path),
        "n_total": integer(scan, "n_total", path),
    }, path


def require_mc_run(directory: Path, point: str) -> list[Path]:
    point_dir = directory / point
    root_path = point_dir / "Cs137.root"
    manifest_path = point_dir / "Cs137.manifest.json"
    validation_path = point_dir / "Cs137.validation.json"
    manifest = load_json(manifest_path)
    validation = load_json(validation_path)
    request = manifest.get("request", {})
    if not (
        request.get("events") == 100_000
        and request.get("jobs_used") == 16
        and validation.get("ok") is True
        and validation.get("output_entries") == 100_000
        and root_path.is_file()
        and root_path.stat().st_size > 0
    ):
        raise SlideError(f"100k MC validation failed: {point_dir}")
    return [root_path, manifest_path, validation_path]


def load_values(
    results: Path, edge_dir: Path, final_mc: Path, uncorrected_mc: Path
) -> tuple[dict, list[Path]]:
    tags = {-400: "m400", 0: "0", 400: "p400"}
    series: dict[str, dict[int, dict]] = {
        "data": {}, "final": {}, "uncorrected": {}
    }
    inputs: list[Path] = []
    for x_mm, tag in tags.items():
        for key, stem in (
            ("data", f"data_{tag}"),
            ("final", f"final_{tag}"),
            ("uncorrected", f"uncorrected_{tag}"),
        ):
            series[key][x_mm], paths = load_edge_result(edge_dir, stem)
            inputs.extend(paths)

    gaussian_data, gaussian_data_path = load_gaussian_scan(edge_dir, "data_0")
    gaussian_mc, gaussian_mc_path = load_gaussian_scan(edge_dir, "final_0")
    inputs.extend((gaussian_data_path, gaussian_mc_path))

    metrics_path = results / "metrics.json"
    preset_path = results / "recommended_effective_preset.json"
    metrics = load_json(metrics_path)
    preset = load_json(preset_path)
    inputs.extend((metrics_path, preset_path))
    try:
        old_r = float(metrics["optical_closure_diagnostic"]
                              ["current_effective_reflectivity_at_420nm"])
        new_r = float(preset["parameters"]
                              ["ptfe_wet_flat_effective_reflectivity"])
    except (KeyError, TypeError, ValueError) as error:
        raise SlideError(f"cannot load R_eff values: {error}") from error
    if abs(old_r - 0.89797) > 2e-5 or abs(new_r - 0.60) > 1e-9:
        raise SlideError("unexpected provisional/candidate R_eff values")

    final_points = {
        -400: "source_x_m400_r060_pmtcal",
        0: "source_x_0_r060_pmtcal",
        400: "source_x_p400_r060_pmtcal",
    }
    uncorrected_points = {
        -400: "source_x_m400_provisional",
        0: "source_x_0_provisional",
        400: "source_x_p400_provisional",
    }
    for x_mm in tags:
        inputs.extend(require_mc_run(final_mc, final_points[x_mm]))
        inputs.extend(require_mc_run(uncorrected_mc, uncorrected_points[x_mm]))
    inputs.extend((final_mc / "run_manifest.json", uncorrected_mc / "run_manifest.json"))

    x_values = [-400, 0, 400]
    residual = []
    residual_uncertainty = []
    for x_mm in x_values:
        data = series["data"][x_mm]
        mc = series["final"][x_mm]
        ratio = mc["edge"] / data["edge"]
        residual.append(100.0 * (ratio - 1.0))
        relative = math.hypot(
            mc["range_rms"] / mc["edge"],
            data["range_rms"] / data["edge"],
        )
        residual_uncertainty.append(100.0 * ratio * relative)

    center_data = series["data"][0]
    center_mc = series["final"][0]
    if not (
        center_data["chi2_ndf"] > 5.0
        and center_data["pull_rms"] > 3.0
        and center_mc["fit_status"] != 0
        and gaussian_mc["n_good"] < 3
    ):
        raise SlideError("central fit-instability QA no longer matches the audited result")

    values = {
        "x": x_values,
        "data": [series["data"][x]["edge"] for x in x_values],
        "data_error": [series["data"][x]["range_rms"] for x in x_values],
        "final": [series["final"][x]["edge"] for x in x_values],
        "final_error": [series["final"][x]["range_rms"] for x in x_values],
        "uncorrected": [series["uncorrected"][x]["edge"] for x in x_values],
        "uncorrected_error": [
            series["uncorrected"][x]["range_rms"] for x in x_values
        ],
        "residual": residual,
        "residual_error": residual_uncertainty,
        "old_r": old_r,
        "new_r": new_r,
        "center_data_chi2_ndf": center_data["chi2_ndf"],
        "center_data_pull_rms": center_data["pull_rms"],
        "center_mc_fit_status": center_mc["fit_status"],
        "center_mc_good_scans": center_mc["n_good"],
        "center_data_gaussian": gaussian_data,
        "center_mc_gaussian": gaussian_mc,
        "series_detail": series,
    }
    return values, inputs


def draw_marker(
    draw: ImageDraw.ImageDraw, x: int, y: int, color: str, style: str, radius: int = 8
) -> None:
    if style == "circle":
        draw.ellipse((x - radius, y - radius, x + radius, y + radius),
                     fill=color, outline=COLORS["white"], width=2)
    elif style == "square":
        draw.rounded_rectangle((x - radius, y - radius, x + radius, y + radius),
                               radius=3, fill=color, outline=COLORS["white"], width=2)
    elif style == "diamond":
        draw.polygon(
            ((x, y - radius), (x + radius, y), (x, y + radius), (x - radius, y)),
            fill=color, outline=COLORS["white"],
        )
    else:
        raise SlideError(f"unknown marker style: {style}")


def draw_dashed_polyline(
    draw: ImageDraw.ImageDraw,
    points: list[tuple[int, int]],
    *, fill: str, width: int = 4, dash: int = 14, gap: int = 9,
) -> None:
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        length = math.hypot(x1 - x0, y1 - y0)
        if length == 0:
            continue
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        position = 0.0
        while position < length:
            end = min(position + dash, length)
            draw.line((round(x0 + ux * position), round(y0 + uy * position),
                       round(x0 + ux * end), round(y0 + uy * end)),
                      fill=fill, width=width)
            position += dash + gap


def draw_error_bar(
    draw: ImageDraw.ImageDraw, x: int, y_low: int, y_high: int, color: str
) -> None:
    draw.line((x, y_low, x, y_high), fill=color, width=3)
    draw.line((x - 8, y_low, x + 8, y_low), fill=color, width=3)
    draw.line((x - 8, y_high, x + 8, y_high), fill=color, width=3)


def draw_edge_plot(
    base: Image.Image, box: tuple[int, int, int, int], values: dict
) -> None:
    x0, y0, x1, y1 = box
    card(base, box)
    draw = ImageDraw.Draw(base)
    text(draw, (x0 + 30, y0 + 28), "Cs-137 empirical edge marker", 30, bold=True)
    text(draw, (x1 - 30, y0 + 34), "100k generated MC / position", 16,
         COLORS["muted"], anchor="ra")

    plot_left, plot_right = x0 + 92, x1 - 38
    plot_top, plot_bottom = y0 + 108, y0 + 490
    y_max = 275.0
    draw.line((plot_left, plot_top, plot_left, plot_bottom), fill=COLORS["ink"], width=2)
    draw.line((plot_left, plot_bottom, plot_right, plot_bottom), fill=COLORS["ink"], width=2)
    for tick in range(0, 276, 50):
        y = round(plot_bottom - tick / y_max * (plot_bottom - plot_top))
        draw.line((plot_left - 7, y, plot_right, y), fill=COLORS["line"], width=1)
        text(draw, (plot_left - 14, y), str(tick), 16, COLORS["muted"], anchor="rm")
    text(draw, (x0 + 34, (plot_top + plot_bottom) // 2), "Edge [NPE]", 17,
         COLORS["muted"], anchor="mm")

    plot_x = [plot_left + 90, (plot_left + plot_right) // 2, plot_right - 90]
    for px, label in zip(plot_x, ("−400", "0", "+400"), strict=True):
        draw.line((px, plot_bottom, px, plot_bottom + 7), fill=COLORS["ink"], width=2)
        text(draw, (px, plot_bottom + 13), label, 18, COLORS["muted"], anchor="ma")
    text(draw, ((plot_left + plot_right) // 2, plot_bottom + 46),
         "Measurement position [mm]", 17, COLORS["muted"], anchor="ma")

    def py(value: float) -> int:
        return round(plot_bottom - value / y_max * (plot_bottom - plot_top))

    styles = (
        ("uncorrected", "uncorrected_error", COLORS["red"], "diamond", True),
        ("final", "final_error", COLORS["blue"], "square", False),
        ("data", "data_error", COLORS["ink"], "circle", False),
    )
    for key, error_key, color, marker, dashed in styles:
        points = [(px, py(value)) for px, value in zip(plot_x, values[key], strict=True)]
        if dashed:
            draw_dashed_polyline(draw, points, fill=color, width=5)
        else:
            draw.line([item for point in points for item in point], fill=color, width=5)
        for px, value, uncertainty in zip(
            plot_x, values[key], values[error_key], strict=True
        ):
            draw_error_bar(draw, px, py(value - uncertainty), py(value + uncertainty), color)
            draw_marker(draw, px, py(value), color, marker, 9)

    legend_y = plot_top + 15
    legend_items = (
        (plot_left + 25, COLORS["ink"], "circle", "Data", False),
        (plot_left + 230, COLORS["blue"], "square", "R_eff=0.60 MC", False),
        (plot_left + 565, COLORS["red"], "diamond", "Uncorrected MC", True),
    )
    for legend_x, color, marker, label, dashed in legend_items:
        if dashed:
            draw_dashed_polyline(draw, [(legend_x, legend_y), (legend_x + 42, legend_y)],
                                 fill=color, width=4, dash=10, gap=6)
        else:
            draw.line((legend_x, legend_y, legend_x + 42, legend_y), fill=color, width=4)
        draw_marker(draw, legend_x + 21, legend_y, color, marker, 7)
        text(draw, (legend_x + 54, legend_y), label, 16, anchor="lm")

    table_left, table_right = x0 + 30, x1 - 30
    table_top = y0 + 565
    draw.rounded_rectangle((table_left, table_top, table_right, y1 - 16), radius=15,
                           fill="#F9FBFD", outline=COLORS["line"], width=2)
    columns = [table_left + 80, table_left + 275, table_left + 515,
               table_left + 775, table_left + 1020]
    headings = ("x [mm]", "Data", "Uncorrected", "R_eff=0.60", "MC−Data")
    for label, cx in zip(headings, columns, strict=True):
        text(draw, (cx, table_top + 25), label, 16, COLORS["muted"], True, "mm")
    draw.line((table_left + 16, table_top + 49, table_right - 16, table_top + 49),
              fill=COLORS["line"], width=2)
    for row, x_value in enumerate(values["x"]):
        row_y = table_top + 76 + row * 36
        row_values = (
            f"{x_value:+d}",
            f"{values['data'][row]:.1f} ± {values['data_error'][row]:.1f}",
            f"{values['uncorrected'][row]:.1f}",
            f"{values['final'][row]:.1f} ± {values['final_error'][row]:.1f}",
            f"{values['residual'][row]:+.1f}%",
        )
        for label, cx in zip(row_values, columns, strict=True):
            text(draw, (cx, row_y), label, 17, bold=(row == 1), anchor="mm")


def create_slide(values: dict) -> Image.Image:
    base = Image.new("RGBA", (WIDTH, HEIGHT), COLORS["bg"])
    draw = ImageDraw.Draw(base)
    text(draw, (60, 38), "Data–MC comparison: Compton-edge marker", 46, bold=True)
    text(draw, (62, 98), "Final module · Cs-137 center / ±40 cm", 20, COLORS["muted"])

    draw.rounded_rectangle((60, 138, 1860, 225), radius=22, fill=COLORS["navy"])
    text(draw, (90, 181), "Gross excess reduced", 29, COLORS["white"], True, "lm")
    text(draw, (585, 181), "→", 32, "#9CB9D9", True, "mm")
    text(draw, (640, 181), "edge remains +8.6–22.3% high: R_eff=0.60 is not edge-finalized",
         28, "#FFE2A8", True, "lm")

    draw_edge_plot(base, (60, 252, 1270, 1018), values)

    card(base, (1300, 252, 1860, 1018))
    draw = ImageDraw.Draw(base)
    text(draw, (1336, 294), "Calibration status", 30, COLORS["navy"], True)
    draw.rounded_rectangle((1336, 345, 1824, 492), radius=20,
                           fill=COLORS["blue_light"], outline="#B8CFF0", width=2)
    text(draw, (1452, 390), f"{values['old_r']:.3f}", 42, COLORS["red"], True, "mm")
    text(draw, (1578, 390), "→", 35, COLORS["muted"], True, "mm")
    text(draw, (1705, 390), f"{values['new_r']:.2f}", 45, COLORS["blue"], True, "mm")
    text(draw, (1580, 453), "P90-tuned candidate; edge validation failed",
         18, COLORS["navy"], True, "mm")

    draw.rounded_rectangle((1336, 525, 1824, 713), radius=20,
                           fill=COLORS["red_light"], outline="#F0C1BE", width=2)
    text(draw, (1366, 563), "Center-point fit QA", 22, COLORS["red"], True)
    text(draw, (1366, 606),
         f"Data linear fit: χ²/ndf = {values['center_data_chi2_ndf']:.1f}",
         19, COLORS["ink"])
    text(draw, (1366, 643),
         f"Corrected MC nominal fit: status {values['center_mc_fit_status']}",
         19, COLORS["ink"])
    gaussian = values["center_data_gaussian"]
    text(draw, (1366, 680),
         f"Gaussian-nuisance scan: {gaussian['edge']:.1f} ± {gaussian['range_rms']:.1f} NPE",
         18, COLORS["red"], True)

    draw.rounded_rectangle((1336, 746, 1824, 925), radius=20,
                           fill=COLORS["amber_light"], outline="#EBCF95", width=2)
    text(draw, (1366, 784), "Why P90 was used", 22, COLORS["amber"], True)
    text(draw, (1366, 824), "• stable non-parametric response anchor", 18, COLORS["ink"])
    text(draw, (1366, 856), "• edge shifts with fit model / range", 18, COLORS["ink"])
    text(draw, (1366, 890), "P90 is not a Compton-edge energy calibration.",
         16, COLORS["amber"], True)

    text(draw, (1337, 955), "Error bars: ±10% fit-window scan RMS", 17,
         COLORS["muted"])
    text(draw, (1337, 984), "Empirical marker · not full systematic uncertainty", 16,
         COLORS["muted"])
    return base.convert("RGB")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def import_pptx_writer():
    if not PPTX_HELPER.is_file():
        raise SlideError(f"minimal PPTX helper is missing: {PPTX_HELPER}")
    sys.path.insert(0, str(PPTX_HELPER_DIR))
    try:
        from make_optical_gel_summary_slide import write_minimal_pptx
    except ImportError as error:
        raise SlideError(f"cannot import minimal PPTX helper: {error}") from error
    return write_minimal_pptx


def validate_outputs(png: Path, pdf: Path, pptx: Path) -> dict:
    for path in (png, pdf, pptx):
        if not path.is_file() or path.stat().st_size == 0:
            raise SlideError(f"slide output is missing/empty: {path}")
    with Image.open(png) as image:
        if image.size != (WIDTH, HEIGHT) or image.mode != "RGB":
            raise SlideError(f"PNG QA failed: size={image.size}, mode={image.mode}")
        image.verify()
    pdf_bytes = pdf.read_bytes()
    if not pdf_bytes.startswith(b"%PDF"):
        raise SlideError("PDF signature QA failed")
    if not re.search(rb"/Width\s+1920\b", pdf_bytes) or not re.search(
        rb"/Height\s+1080\b", pdf_bytes
    ):
        raise SlideError("PDF embedded raster is not 1920x1080")
    if not re.search(
        rb"/MediaBox\s*\[\s*0(?:\.0)?\s+0(?:\.0)?\s+960(?:\.0)?\s+540(?:\.0)?\s*\]",
        pdf_bytes,
    ):
        raise SlideError("PDF page is not 16:9 (expected 960x540 pt)")
    try:
        with zipfile.ZipFile(pptx) as archive:
            bad = archive.testzip()
            if bad is not None:
                raise SlideError(f"PPTX ZIP CRC failed at {bad}")
            required = {
                "[Content_Types].xml", "ppt/presentation.xml",
                "ppt/slides/slide1.xml", "ppt/media/image1.png",
            }
            if not required.issubset(archive.namelist()):
                raise SlideError("PPTX is missing required package members")
            if b'cx="12192000" cy="6858000"' not in archive.read(
                "ppt/presentation.xml"
            ):
                raise SlideError("PPTX slide size is not 16:9")
            if archive.read("ppt/media/image1.png") != png.read_bytes():
                raise SlideError("PPTX embedded image differs from PNG")
    except zipfile.BadZipFile as error:
        raise SlideError(f"PPTX is not a valid ZIP package: {error}") from error
    return {
        "png_dimensions": [WIDTH, HEIGHT],
        "pdf_page_points": [960, 540],
        "pptx_slide_emu": [12192000, 6858000],
        "pptx_embedded_png_matches": True,
        "pptx_zip_crc_ok": True,
    }


def main() -> int:
    args = parse_args()
    results = args.results_dir.expanduser().resolve()
    edge_dir = args.edge_dir.expanduser().resolve()
    final_mc = args.final_mc.expanduser().resolve()
    uncorrected_mc = args.uncorrected_mc.expanduser().resolve()
    for directory in (results, edge_dir, final_mc, uncorrected_mc):
        if not directory.is_dir():
            raise SlideError(f"required directory does not exist: {directory}")
    if Path(args.stem).name != args.stem or not args.stem:
        raise SlideError("--stem must be a plain non-empty filename stem")

    values, input_paths = load_values(results, edge_dir, final_mc, uncorrected_mc)
    unique_inputs = sorted({path.resolve() for path in input_paths if path.is_file()})

    edge_metrics = {
        "schema_version": 1,
        "method": {
            "comparison_metric": "mean edge of successful 3x3 fit-window scan",
            "fit_model": "linear background + smeared erfc",
            "fit_window_seed": "P90 only sets the window; it is not the comparison value",
            "normalized_window": [34.0 / 51.014, 70.0 / 51.014],
            "range_scan_fraction": 0.10,
            "uncertainty_shown": "RMS of successful +/-10 percent fit-window scans",
            "data_histogram": "TTT-scaled background-subtracted CH0+CH1 nominal NPE",
            "mc_histogram": "RAT output mcpecount > 0",
        },
        "points": [
            {
                "x_mm": x_mm,
                "data_edge_npe": values["data"][index],
                "data_range_rms_npe": values["data_error"][index],
                "uncorrected_mc_edge_pe": values["uncorrected"][index],
                "uncorrected_mc_range_rms_pe": values["uncorrected_error"][index],
                "candidate_r060_mc_edge_pe": values["final"][index],
                "candidate_r060_mc_range_rms_pe": values["final_error"][index],
                "candidate_mc_minus_data_percent": values["residual"][index],
                "range_only_residual_uncertainty_percent": values["residual_error"][index],
            }
            for index, x_mm in enumerate(values["x"])
        ],
        "calibration_status": {
            "provisional_r_eff": values["old_r"],
            "p90_tuned_candidate_r_eff": values["new_r"],
            "edge_finalized": False,
            "reason": "candidate MC edge remains high and the center edge fit is model dependent",
        },
        "center_fit_qa": {
            "data_linear_chi2_ndf": values["center_data_chi2_ndf"],
            "data_linear_pull_rms": values["center_data_pull_rms"],
            "candidate_mc_nominal_linear_status": values["center_mc_fit_status"],
            "candidate_mc_good_linear_range_scans": values["center_mc_good_scans"],
            "data_gaussian_nuisance_scan": values["center_data_gaussian"],
            "candidate_mc_gaussian_nuisance_scan": values["center_mc_gaussian"],
        },
        "inputs": [{"path": str(path), "sha256": sha256(path)} for path in unique_inputs],
    }
    metrics_path = edge_dir / "edge_metrics.json"
    metrics_path.write_text(
        json.dumps(edge_metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    slide = create_slide(values)
    stem = results / args.stem
    png = stem.with_suffix(".png")
    pdf = stem.with_suffix(".pdf")
    pptx = stem.with_suffix(".pptx")
    slide.save(png, format="PNG", optimize=True)
    slide.save(pdf, format="PDF", resolution=144.0)
    import_pptx_writer()(png, pptx)
    qa = validate_outputs(png, pdf, pptx)

    manifest = {
        "schema_version": 3,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "title": "Edge-based Data-MC optical-response comparison",
        "edge_metrics": {"path": str(metrics_path), "sha256": sha256(metrics_path)},
        "generator": {"path": str(Path(__file__).resolve()),
                      "sha256": sha256(Path(__file__).resolve())},
        "outputs": {
            path.suffix.lstrip("."): {
                "path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)
            }
            for path in (png, pdf, pptx)
        },
        "automated_qa": qa,
        "content_checks": {
            "comparison_metric": "edge_scan_mean",
            "p90_values_displayed": False,
            "uncorrected_mc_curve": True,
            "candidate_r060_curve": True,
            "edge_finalized": False,
            "removed_claim": "three-position P90 residual <=4.3 percent",
        },
    }
    manifest_path = results / f"{args.stem}_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for path in (png, pdf, pptx, metrics_path, manifest_path):
        print(path)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SlideError as error:
        raise SystemExit(f"make_final_data_mc_slide: {error}") from error
