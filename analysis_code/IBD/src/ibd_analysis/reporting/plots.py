"""Presentation histograms of saved rows. No selection or background fitting."""

from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from .diagnostics import ADC_2D_RANGE


def make_plots(root, value):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm

    root = Path(root)
    figures = root / "figures"
    figures.mkdir()
    result, bg = value["result"], value["background"]
    table = pq.read_table(
        root / "candidates.parquet",
        columns=[
            "dt_ns",
            "prompt_qsum_adc_sample",
            "delayed_qsum_adc_sample",
            "segment_id",
            "prompt_energy",
            "delayed_energy",
        ],
    )
    dt = table["dt_ns"].to_numpy() / 1000
    qp, qd = (table[f"{role}_qsum_adc_sample"].to_numpy() for role in ("prompt", "delayed"))
    waveform = result["config"].get("waveform") is not None
    if waveform:
        qp, qd = (
            table[f"{role}_energy"].combine_chunks().field("value").to_numpy()
            for role in ("prompt", "delayed")
        )
    charge_label = "charge [ADC sample]" if waveform else "Qsum [ADC_sample]"
    part_map = {f["file_id"]: f["part"] for f in value["manifest"]["files"]}
    segments = value["manifest"]["segments"]
    parts = [part_map[s["file_id"]] for s in segments]
    scope = (
        f"{value['manifest']['dataset_id']} | {len(parts)} parts "
        f"({min(parts)}..{max(parts)}), {len(dt):,} accepted pairs"
    )
    footer = f"{scope} | config {result['config_hash'][:16]}\n"
    plots = {}

    def save(name, fig, data, meaning):
        fig.text(0.02, 0.015, footer + meaning, fontsize=7)
        fig.tight_layout(rect=(0, 0.10, 1, 0.96))
        for extension in ("png", "pdf"):
            fig.savefig(figures / f"{name}.{extension}", dpi=140)
        plt.close(fig)
        plots[name] = {
            "scope": scope,
            "config_hash": result["config_hash"],
            "normalization": meaning,
            "data": data,
        }

    fig, ax = plt.subplots(figsize=(9, 5))
    charge_data = {}
    edges = np.histogram_bin_edges(np.concatenate([qp, qd]), bins=80)
    for name, data in (("prompt", qp), ("delayed", qd)):
        counts, _ = np.histogram(data, edges)
        ax.stairs(counts, edges, label=name)
        charge_data[name] = counts.tolist()
    ax.set(
        xlabel=charge_label,
        ylabel="Accepted pairs / bin",
        title="Accepted prompt and delayed charge",
    )
    ax.legend()
    save(
        "charge",
        fig,
        {"edges_adc_sample": edges.tolist(), **charge_data},
        "Raw counts; one entry per accepted pair per role; no MeV calibration implied",
    )

    counts, edges = np.histogram(dt, bins=80)  # same display bins as GUI chart_payload
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.stairs(counts, edges)
    ax.set(
        xlabel="Delayed - prompt [us]",
        ylabel="Accepted pairs / bin",
        title="Accepted forward time difference (S03)",
    )
    save(
        "dt",
        fig,
        {"edges_us": edges.tolist(), "counts": counts.tolist()},
        "Raw S03 counts; S04 matched forward can exclude additional block boundaries",
    )

    for name, x, y, xlabel, ylabel in (
        ("charge_2d", qp, qd, "Prompt " + charge_label, "Delayed " + charge_label),
        ("dt_charge_2d", dt, qd, "Delayed - prompt [us]", "Delayed " + charge_label),
    ):
        bins = (np.linspace(*ADC_2D_RANGE, 61),) * 2 if name == "charge_2d" else 60
        counts2, xe, ye = np.histogram2d(x, y, bins=bins)
        fig, ax = plt.subplots(figsize=(9, 5))
        norm = LogNorm(vmin=1, vmax=max(2, float(counts2.max())))
        mesh = ax.pcolormesh(xe, ye, counts2.T, shading="auto", norm=norm)
        fig.colorbar(mesh, ax=ax, label="Accepted pairs / bin")
        ax.set(xlabel=xlabel, ylabel=ylabel, title="Accepted pair distribution")
        if name == "charge_2d":
            ax.set_aspect("equal", adjustable="box")
        save(
            name,
            fig,
            {
                "x_edges": xe.tolist(),
                "y_edges": ye.tolist(),
                "counts": counts2.tolist(),
                "x_unit": xlabel,
                "y_unit": ylabel,
                "log_counts": True,
                "outside_count": int(len(x) - counts2.sum()),
            },
            "Raw counts; zeros are measured empty bins; no efficiency normalization",
        )

    fig, axes = plt.subplots(1, 2, figsize=(13, 6))
    for ax, population in zip(axes, ("records", "pairs"), strict=True):
        flow = [f for f in result["cutflow"] if f["population"] == population]
        names = [f["stage"].split(".")[-1] for f in flow]
        ax.barh(names, [f["passed"] for f in flow], label="passed")
        ax.barh(
            names, [f["rejected"] for f in flow], left=[f["passed"] for f in flow], label="rejected"
        )
        ax.barh(
            names,
            [f["unknown"] for f in flow],
            left=[f["passed"] + f["rejected"] for f in flow],
            label="unknown",
        )
        ax.invert_yaxis()
        ax.set(xlabel=f"{population} [count]", title=population)
        ax.legend(fontsize=7)
    save(
        "cutflow",
        fig,
        result["cutflow"],
        "Records: parallel checks; pairs: sequential cuts; unknown retained separately",
    )

    stages = ["dt_window", "same_record_tag", "observed_veto_window", "veto_unknown"]
    flow = [next(f for f in result["cutflow"] if f["stage"] == f"pairs.{s}") for s in stages]
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.bar(
        ["Before veto", "After same-record OR", "After time veto", "After unknown policy"],
        [f["passed"] for f in flow],
    )
    ax.set(ylabel="Surviving pairs [count]", title="Conditional veto cutflow before multiplicity")
    save(
        "veto",
        fig,
        flow,
        "Earlier QA/role/dt cuts fixed; conditional raw pair counts, not veto efficiency",
    )

    # Control rows are already selected and sealed. Stream accepted rows only.
    control_edges = np.linspace(
        result["config"]["dt_min_ns"] / 1000, result["config"]["dt_max_ns"] / 1000, 81
    )
    control_counts = {}
    for path in sorted((root / "segments").glob("*/background/controls/*.parquet")):
        total = control_counts.setdefault(path.stem, np.zeros(80, dtype=np.int64))
        for batch in pq.ParquetFile(path).iter_batches(
            columns=["accepted", "view_dt_ns"], batch_size=65536
        ):
            arr = batch.to_pydict()
            times = np.asarray(arr["view_dt_ns"])[np.asarray(arr["accepted"], dtype=bool)]
            total += np.histogram(times / 1000, control_edges)[0]
    fig, ax = plt.subplots(figsize=(10, 6))
    for name, values in control_counts.items():
        ax.stairs(values, control_edges, label=f"{name}: {int(values.sum()):,}")
    ax.set(
        xlabel="View time difference [us]",
        ylabel="Control pairs / bin",
        title="Off-time / reverse / observed-muon controls",
    )
    ax.legend(fontsize=8)
    save(
        "controls",
        fig,
        {
            "edges_us": control_edges.tolist(),
            "counts": {k: v.tolist() for k, v in control_counts.items()},
        },
        "Raw counts, no alpha scaling; reverse uses positive view dt; muon controls relax veto",
    )

    per_segment = Counter(table["segment_id"].to_pylist())
    fig, axes = plt.subplots(2, 1, figsize=(11, 7))
    segment_counts = [per_segment[s["segment_id"]] for s in segments]
    axes[0].bar(parts, segment_counts)
    axes[0].set(
        xlabel="Part number",
        ylabel="Accepted pairs [count]",
        title="Recorded-stream stability by part and block",
    )
    for ch in (2, 3):
        axes[1].plot([b[f"ch{ch}_signal_count"] for b in bg["blocks"]], label=f"ch{ch}", lw=0.7)
    axes[1].set(xlabel="Block index (separate part clocks)", ylabel="Observed signals [count]")
    axes[1].legend()
    save(
        "stability",
        fig,
        {
            "parts": parts,
            "accepted_counts": segment_counts,
            "blocks": [
                {
                    k: b[k]
                    for k in (
                        "segment_id",
                        "start_ns",
                        "stop_ns",
                        "ch2_signal_count",
                        "ch3_signal_count",
                        "record_count",
                    )
                }
                for b in bg["blocks"]
            ],
        },
        "Raw counts; unequal elapsed durations; blocks are not a continuous wall clock or DAQ rate",
    )
    if waveform:
        from .pulse import make_pulse_plots

        make_pulse_plots(root, save)
    return plots
