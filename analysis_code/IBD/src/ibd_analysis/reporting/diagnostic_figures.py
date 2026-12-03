"""Render/export exactly the same bounded plot document shown in the GUI."""

import csv
import json
from pathlib import Path

import numpy as np

from .diagnostics import BINS, GUIDES


def rebin(counts, edges, bins):
    if bins not in (20, 40, 80):
        raise ValueError("supported plot bins: 20, 40, 80")
    factor = BINS // bins
    return np.asarray(counts).reshape(bins, factor).sum(axis=1).tolist(), edges[::factor]


def plot_document(catalog, key, bins=80):
    title, question, guide = GUIDES[key]
    doc = {
        "key": key,
        "title": title,
        "question": question,
        "guide": guide,
        "bins": bins,
        "log_default": key in ("pd", "dt_delayed", "pd_time_only"),
        "panels": [],
        "available": False,
    }
    if catalog is None:
        doc["reason"] = "완료된 분석 결과를 열면 그래프를 생성합니다."
        return doc
    doc["provenance"] = {
        k: catalog[k]
        for k in (
            "version",
            "source_directory",
            "dataset_id",
            "config_hash",
            "manifest_hash",
            "result_kind",
            "result_status",
            "parts",
            "candidate_count",
            "accepted_count",
        )
    }
    doc["provenance"]["selection_scope"] = "saved result; independent of candidate-table filter"
    doc["provenance"]["bin_uncertainty"] = "not evaluated; no independent-Poisson assumption"
    doc["missing"] = catalog["missing"]
    doc["outside"] = catalog["outside"]
    if key == "reactor" or (key in ("psd", "pd_before_score") and not catalog.get("pulse")):
        doc["reason"] = guide
        return doc
    if bins not in (20, 40, 80):
        raise ValueError("supported plot bins: 20, 40, 80")
    cfg = catalog["config"]
    alpha = catalog["background_summary"].get("alpha")
    controls = catalog["controls"]

    def hist_panel(name, xlabel, series, edges, *, signed=False, ylabel="Pairs / bin"):
        items = []
        for label, values in series:
            y, x = rebin(values, edges, bins)
            items.append({"label": label, "edges": x, "y": y})
        return {
            "kind": "hist",
            "title": name,
            "xlabel": xlabel,
            "ylabel": ylabel,
            "series": items,
            "signed": signed,
        }

    def points(name, xlabel, ylabel, series, signed=False):
        return {
            "kind": "points",
            "title": name,
            "xlabel": xlabel,
            "ylabel": ylabel,
            "series": series,
            "signed": signed,
        }

    def observable(role):
        return f"{role.capitalize()} [{cfg[role]['unit']}]"

    if key in ("psd", "pd_before_score"):
        pulse = catalog["pulse"]
        field = "charge_psd_records" if key == "psd" else "before_score_charge_2d"
        if field not in pulse:
            doc["reason"] = "이 프로필에는 비교할 선원 PSD 선택이 없습니다."
            return doc
        factor = BINS // bins
        z = np.asarray(pulse[field]).reshape(bins, factor, bins, factor).sum(axis=(1, 3))
        doc["panels"] = [
            {
                "kind": "heatmap",
                "title": "Waveform charge-PSD" if key == "psd" else "Before delayed score cut",
                "xlabel": "Charge [ADC sample]" if key == "psd" else "Prompt charge [ADC sample]",
                "ylabel": "Mean PSD (1 - Q40/Q220)"
                if key == "psd"
                else "Delayed charge [ADC sample]",
                "x_edges": pulse["charge_edges"][::factor],
                "y_edges": pulse["psd_edges" if key == "psd" else "charge_edges"][::factor],
                "colorbar_label": "Records / bin" if key == "psd" else "Pairs / bin",
                "counts": z.tolist(),
            }
        ]
        doc["log_default"] = True
        doc["normalization"] = (
            "Saved waveform diagnostic counts; no IBD efficiency or purity claim."
        )
    elif key in ("prompt", "delayed", "dt"):
        dt = key == "dt"
        doc["panels"] = [
            hist_panel(
                "Accepted forward time difference" if dt else f"Accepted {key} spectrum",
                "Delayed - prompt [us]" if dt else observable(key),
                [("Accepted pairs", catalog["counts"][key])],
                catalog["dt_edges"] if dt else catalog["observable_edges"][key],
            )
        ]
        doc["normalization"] = "Raw accepted pair counts; no background subtraction."
    elif key == "pd_time_only":
        data = catalog.get("time_only_adc", {})
        if not data.get("available"):
            doc["reason"] = "전체 시간쌍 목록과 모든 part의 검증된 전하 캐시가 필요합니다."
            doc["lookup_issues"] = data.get("issues", [])
            return doc
        totals = data["totals"]
        doc["population_counts"] = totals
        doc["population_label"] = (
            f"{totals['generated']:,} time-window pairs | {totals['plotted']:,} shown"
        )
        doc["missing"] = {key: totals["missing"]}
        doc["outside"] = {key: totals["outside"]}
        doc["provenance"]["selection_scope"] = "all saved temporal pairs before selection cuts"
        doc["provenance"]["time_pair_evidence"] = data["evidence"]
        doc["time_window_ns"] = [cfg["dt_min_ns"], cfg["dt_max_ns"]]
        factor = BINS // bins
        z = np.asarray(data["counts"]).reshape(bins, factor, bins, factor).sum(axis=(1, 3))
        doc["panels"] = [
            {
                "kind": "heatmap",
                "title": "Time-window pair distribution (before cuts)",
                "xlabel": "Prompt (earlier) charge [ADC_sample]",
                "ylabel": "Delayed (later) charge [ADC_sample]",
                "x_edges": data["edges"][::factor],
                "y_edges": data["edges"][::factor],
                "aspect": "equal",
                "colorbar_label": "Time-window pairs / bin",
                "counts": z.tolist(),
            }
        ]
        doc["normalization"] = (
            f"Time window {cfg['dt_min_ns'] / 1000:g} ≤ Δt < {cfg['dt_max_ns'] / 1000:g} μs only; "
            f"no selection cuts; {totals['missing']:,} missing, "
            f"{totals['outside']:,} outside display."
        )
    elif key in ("pd", "dt_delayed"):
        dt = key == "dt_delayed"
        doc["missing"] = {key: catalog["map_missing"][key]}
        doc["outside"] = {key: catalog["map_outside"][key]}
        edges = catalog["observable_edges"] if dt else catalog["pd_edges"]
        factor = BINS // bins
        z = np.asarray(catalog["maps"][key]).reshape(bins, factor, bins, factor).sum(axis=(1, 3))
        doc["panels"] = [
            {
                "kind": "heatmap",
                "title": "Accepted pair distribution",
                "xlabel": "Delayed - prompt [us]" if dt else observable("prompt"),
                "ylabel": observable("delayed"),
                "x_edges": (catalog["dt_edges"] if dt else edges["prompt"])[::factor],
                "y_edges": edges["delayed"][::factor],
                "aspect": "auto" if dt else "equal",
                "counts": z.tolist(),
            }
        ]
        doc["normalization"] = "Raw accepted pairs per 2D bin; no efficiency correction."
    elif key in ("accidental", "accidental_prompt", "accidental_delayed"):
        if not catalog["complete_controls"] or alpha is None:
            doc["reason"] = "대응하는 forward/off-time 표본 또는 유효한 정규화 α가 없습니다."
            return doc
        forward = np.asarray(controls["forward"])
        background = alpha * np.asarray(catalog["off_counts"])
        x_edges, xlabel = catalog["dt_edges"], "View time difference [us]"
        if key != "accidental":
            spectra = catalog.get("control_spectra", {})
            if not spectra.get("available"):
                doc["reason"] = "모든 part에 대응하는 검증된 에너지 캐시가 필요합니다."
                doc["energy_lookup_issues"] = spectra.get("issues", [])
                return doc
            role = key.removeprefix("accidental_")
            counts = spectra["counts"]
            forward = np.asarray(counts["forward"][role])
            background = alpha * sum(
                (np.asarray(v[role]) for k, v in counts.items() if k.startswith("shift_")),
                np.zeros(BINS),
            )
            x_edges, xlabel = catalog["observable_edges"][role], observable(role)
            doc["provenance"]["feature_evidence"] = spectra["feature_evidence"]
        doc["panels"] = [
            hist_panel(
                "Matched forward and estimated accidentals",
                xlabel,
                [("Matched forward", forward), ("alpha x off-time", background)],
                x_edges,
            ),
            hist_panel(
                "Signed difference (not pure IBD)",
                xlabel,
                [("Forward - alpha x off-time", forward - background)],
                x_edges,
                signed=True,
                ylabel="Difference / bin",
            ),
        ]
        doc["normalization"] = (
            f"Global alpha={alpha:.12g} applied to each bin. Bin acceptance/errors unvalidated."
        )
        doc["alpha"] = alpha
    elif key == "shift_prompt_shape":
        spectra = catalog.get("control_spectra", {})
        if not spectra.get("available"):
            doc["reason"] = "모든 part에 대응하는 검증된 에너지 캐시가 필요합니다."
            doc["energy_lookup_issues"] = spectra.get("issues", [])
            return doc
        series, totals, empty = [], {}, []
        for name, counts in spectra["counts"].items():
            if not name.startswith("shift_"):
                continue
            h = np.asarray(counts["prompt"])
            total = int(h.sum())
            totals[name] = total
            if total:
                shift_ms = int(name.removeprefix("shift_")) / 1e6
                series.append((f"{shift_ms:g} ms (n={total:,})", h / total))
            else:
                empty.append(name)
        doc["raw_totals"], doc["empty_shifts"] = totals, empty
        doc["provenance"]["feature_evidence"] = spectra["feature_evidence"]
        if not series:
            doc["reason"] = "시간 이동 대조 표본이 모두 비어 있어 모양을 정규화할 수 없습니다."
            return doc
        doc["panels"] = [
            hist_panel(
                "Off-time prompt spectrum by shift",
                observable("prompt"),
                series,
                catalog["observable_edges"]["prompt"],
                ylabel="Fraction of pairs / bin",
            )
        ]
        doc["normalization"] = (
            "Each nonempty shift sums to 1; shared events; no independent errors or alpha scaling."
        )
    elif key == "multiplicity_dt":
        counts = catalog.get("multiplicity_dt", {})
        if not counts:
            doc["reason"] = "모든 part의 forward 조건별 자료가 필요합니다."
            return doc
        doc["panels"] = [
            hist_panel(
                "Multiplicity and shared-event selection (matched forward)",
                "Delayed - prompt [us]",
                [
                    (label, counts[k])
                    for k, label in (
                        ("before", "Before multiplicity/shared"),
                        ("accepted", "Accepted"),
                        ("rejected", "Rejected by multiplicity/shared"),
                    )
                ],
                catalog["dt_edges"],
            )
        ]
        doc["raw_totals"] = {k: int(sum(h)) for k, h in counts.items()}
        doc["normalization"] = (
            "Raw matched-forward pairs passing all other cuts; descriptive counts, not efficiency."
        )
    elif key == "controls":
        if not controls:
            doc["reason"] = "저장된 배경 대조 표본이 없습니다."
            return doc
        doc["panels"] = [
            hist_panel(
                "Background controls (unscaled)",
                "Positive view time difference [us]",
                list(controls.items()),
                catalog["dt_edges"],
            )
        ]
        doc["normalization"] = "Raw counts; no exposure matching; muon controls relax veto."
    elif key in ("stability", "veto"):
        blocks = catalog["blocks"]
        if not blocks:
            doc["reason"] = "시간 block 자료가 없습니다."
            return doc
        doc["block_coordinates"] = [
            {"index": i, **{k: b[k] for k in ("part", "segment_id", "start_ns", "stop_ns")}}
            for i, b in enumerate(blocks)
        ]

        def block_series(label, numerator, denominator):
            x, y = [], []
            for i, b in enumerate(blocks):
                den = denominator(b)
                if den > 0:
                    x.append(i)
                    y.append(float(numerator(b) / den))
            return {"label": label, "x": x, "y": y}

        def duration(b):
            return (b["stop_ns"] - b["start_ns"]) / 1e9

        xlabel = "Block index (part boundaries marked; elapsed time within each part)"
        if key == "stability":
            series = [block_series("Matched forward", lambda b: b["counts"][0], duration)]
            if alpha is not None:
                series.append(
                    block_series(
                        "alpha x off-time",
                        lambda b: alpha * sum(b["counts"][1:]),
                        duration,
                    )
                )
            doc["panels"] = [points("Recorded pair rates", xlabel, "Pairs / elapsed s", series)]
            if alpha is not None:
                doc["panels"].append(
                    points(
                        "Signed rate difference (not pure IBD)",
                        xlabel,
                        "Difference / elapsed s",
                        [
                            block_series(
                                "Forward - alpha x off-time",
                                lambda b: b["counts"][0] - alpha * sum(b["counts"][1:]),
                                duration,
                            )
                        ],
                        signed=True,
                    )
                )
            doc["normalization"] = (
                "Counts / block elapsed seconds; global alpha; not DAQ live rate."
            )
        else:
            fields = [
                ("ch2", "ch2_signal_count"),
                ("ch3", "ch3_signal_count"),
                ("ch2 OR ch3", "tag_count"),
            ]
            doc["panels"] = [
                points(
                    "Observed veto fraction",
                    xlabel,
                    "Signal records / all records [%]",
                    [
                        block_series(
                            label, lambda b, f=field: 100 * b[f], lambda b: b["record_count"]
                        )
                        for label, field in fields
                    ],
                ),
                points(
                    "Recorded stream rate",
                    xlabel,
                    "Records / elapsed s",
                    [
                        block_series(label, lambda b, f=field: b[f], duration)
                        for label, field in [("All records", "record_count"), *fields]
                    ],
                ),
            ]
            doc["normalization"] = "Observed record fractions/rates, not muon efficiency or flux."
    elif key == "cutflow":
        for population in ("records", "pairs"):
            flow = [r for r in catalog["cutflow"] if r["population"] == population]
            if flow:
                doc["panels"].append(
                    {
                        "kind": "barh",
                        "title": population
                        + (
                            " (parallel checks)"
                            if population == "records"
                            else " (sequential cuts)"
                        ),
                        "xlabel": "Count",
                        "ylabel": "Selection stage",
                        "labels": [r["stage"] for r in flow],
                        "series": [
                            {"label": k, "y": [r[k] for r in flow]}
                            for k in ("passed", "rejected", "unknown")
                        ],
                        "entered": [r["entered"] for r in flow],
                    }
                )
        doc["normalization"] = "Raw counts; record/pair populations differ; not IBD efficiency."
    elif key == "shifts":
        values = [r for r in catalog["shift_normalizations"] if r["alpha"] is not None]
        if not values:
            doc["reason"] = "이동값별 유효한 정규화가 없습니다."
            return doc
        x = [r["shift_ns"] / 1e6 for r in values]
        a = [r["alpha"] * r["off_count"] for r in values]
        diff = [r["on_count"] - v for r, v in zip(values, a, strict=True)]
        doc["panels"] = [
            points(
                "Accidental estimate by shift",
                "Time shift [ms]",
                "Estimated pairs",
                [{"label": "Individual alpha x control", "x": x, "y": a}],
            ),
            points(
                "Signed difference by shift (correlated estimates)",
                "Time shift [ms]",
                "Difference [pairs]",
                [{"label": "Forward - estimate", "x": x, "y": diff}],
                signed=True,
            ),
        ]
        doc["shift_normalizations"] = values
        doc["normalization"] = (
            "Individual saved alpha per shift; shared events; no independent errors."
        )
    doc["available"] = bool(doc["panels"])
    if not doc["available"]:
        doc["reason"] = "이 그래프에 필요한 결과가 없습니다."
    return doc


COLORS = ("#176b9a", "#d27b2c", "#25806a", "#a35183", "#6b65ac", "#657b83", "#967020")


def draw_document(figure, doc, *, log=None):
    """No pyplot/backend mutation: usable by Qt canvas and headless exports."""
    from matplotlib.colors import LogNorm

    figure.clear()
    if not doc["available"]:
        return
    if log is None:
        log = doc.get("log_default", False)
    panels = doc["panels"]
    axes = figure.subplots(len(panels), 1, squeeze=False)[:, 0]
    for ax, panel in zip(axes, panels, strict=True):
        kind = panel["kind"]
        if kind == "heatmap":
            z = np.asarray(panel["counts"], dtype=float).T
            norm = LogNorm(vmin=1, vmax=max(2, float(z.max()))) if log else None
            mesh = ax.pcolormesh(
                panel["x_edges"], panel["y_edges"], z, shading="auto", cmap="viridis", norm=norm
            )
            figure.colorbar(mesh, ax=ax, label=panel.get("colorbar_label", "Accepted pairs / bin"))
            ax.set_aspect(panel.get("aspect", "auto"), adjustable="box")
        else:
            left = None
            for i, series in enumerate(panel["series"]):
                style = {"label": series["label"], "color": COLORS[i % len(COLORS)]}
                if kind == "hist":
                    ax.stairs(series["y"], series["edges"], linewidth=1.5, **style)
                elif kind == "barh":
                    y = np.asarray(series["y"])
                    if left is None:
                        left = np.zeros(len(y))
                    ax.barh(panel["labels"], y, left=left, **style)
                    left += y
                else:
                    ax.plot(
                        series["x"],
                        series["y"],
                        linestyle="none",
                        marker=".",
                        markersize=3 if len(series["x"]) > 200 else 6,
                        **style,
                    )
            if kind == "barh":
                ax.invert_yaxis()
                ax.tick_params(axis="y", labelsize=7)
            if panel.get("signed"):
                ax.axhline(0, color="#555555", linewidth=0.8)
            elif (
                log
                and kind != "barh"
                and any(any(y > 0 for y in series["y"]) for series in panel["series"])
            ):
                ax.set_yscale("log", nonpositive="mask")
            ax.legend(fontsize=8, loc="best")
            ax.grid(alpha=0.18)
        ax.set(title=panel["title"], xlabel=panel["xlabel"], ylabel=panel["ylabel"])
        if "block_coordinates" in doc:
            blocks = doc["block_coordinates"]
            starts = [
                b
                for i, b in enumerate(blocks)
                if i == 0 or b["segment_id"] != blocks[i - 1]["segment_id"]
            ]
            for i, b in enumerate(starts):
                ax.axvline(b["index"] - 0.5, color="#526b80", linewidth=0.5, alpha=0.3)
                if i % max(1, len(starts) // 8) == 0:
                    ax.text(
                        b["index"],
                        1.01,
                        f"part {b['part']}",
                        fontsize=7,
                        transform=ax.get_xaxis_transform(),
                    )
    provenance = doc["provenance"]
    parts = provenance["parts"]
    population = doc.get("population_label", f"{provenance['accepted_count']:,} accepted pairs")
    scope = (
        f"{provenance['dataset_id']} | {len(parts)} parts | "
        f"{population} | {provenance['result_kind']}"
    )
    figure.text(0.02, 0.043, scope, fontsize=7)
    figure.text(0.02, 0.023, doc["normalization"], fontsize=7)
    figure.text(0.02, 0.005, f"Config: {provenance['config_hash']}", fontsize=6)
    figure.tight_layout(rect=(0, 0.075, 1, 0.99), h_pad=2)


def export_document(doc, directory, *, log=None):
    """Create a new standalone directory containing images and their exact values."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    if not doc["available"]:
        raise ValueError("unavailable plot cannot be exported")
    if log is None:
        log = doc.get("log_default", False)
    directory = Path(directory).resolve()
    source = Path(doc["provenance"]["source_directory"]).resolve()
    if directory.is_relative_to(source):
        raise ValueError("검증된 분석 결과 폴더 밖에 그래프를 저장해 주세요.")
    directory.mkdir(parents=True, exist_ok=False)
    figure = Figure(figsize=(11, 8 if len(doc["panels"]) > 1 else 6))
    FigureCanvasAgg(figure)
    draw_document(figure, doc, log=log)
    for extension in ("png", "pdf"):
        figure.savefig(directory / f"{doc['key']}.{extension}", dpi=160)
    payload = {**doc, "display": {"log_counts": log, "signed_panels": "always linear"}}
    (directory / "data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    with (directory / "data.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["panel", "series", "x", "x_low", "x_high", "y_low", "y_high", "value"])
        for i, panel in enumerate(doc["panels"]):
            if panel["kind"] == "heatmap":
                for ix, row in enumerate(panel["counts"]):
                    for iy, count in enumerate(row):
                        writer.writerow(
                            [
                                i,
                                "time_window_pairs" if doc["key"] == "pd_time_only" else "accepted",
                                "",
                                *panel["x_edges"][ix : ix + 2],
                                *panel["y_edges"][iy : iy + 2],
                                count,
                            ]
                        )
            else:
                for series in panel["series"]:
                    for j, y in enumerate(series["y"]):
                        if panel["kind"] == "hist":
                            lo, hi = series["edges"][j : j + 2]
                            writer.writerow([i, series["label"], (lo + hi) / 2, lo, hi, "", "", y])
                        else:
                            x = panel["labels"][j] if panel["kind"] == "barh" else series["x"][j]
                            writer.writerow([i, series["label"], x, "", "", "", "", y])
    return str(directory)
