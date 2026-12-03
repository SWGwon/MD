"""Portable waveform diagnostics; no external feature cache or raw data needed."""

from pathlib import Path

import numpy as np

from ibd_analysis.jobs.storage import checked_file, read_json


def aggregate_pulses(root):
    root = Path(root)
    index = read_json(root / "index.json")
    names = [name for name in index["files"] if name.endswith("/selection/pulse_diagnostics.npz")]
    totals = {}
    for name in names:
        checked_file(root / name, index["files"][name])
        with np.load(root / name, allow_pickle=False) as data:
            if totals and set(data.files) != set(totals):
                raise ValueError("pulse diagnostic schemas differ across segments")
            for key in data.files:
                if key not in totals:
                    totals[key] = data[key].copy()
                elif key in ("charge_edges", "dt_edges_us", "psd_edges"):
                    if not np.array_equal(totals[key], data[key]):
                        raise ValueError("pulse diagnostic binning differs across segments")
                else:
                    totals[key] += data[key]
    return {k: v.tolist() for k, v in totals.items()}


def make_pulse_plots(root, save):
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm

    data = aggregate_pulses(root)
    if not data:
        return
    for key, title in (
        ("time_only", "Time matching only"),
        ("quality_veto", "Quality, charge range and observed veto"),
        ("before_score", "Gamma-compatible roles, before score cut"),
        ("selected", "Final source-response selection"),
    ):
        if key + "_charge_2d" not in data:
            continue
        fig, ax = plt.subplots(figsize=(8, 7))
        counts = np.asarray(data[key + "_charge_2d"])
        mesh = ax.pcolormesh(
            data["charge_edges"],
            data["charge_edges"],
            counts.T,
            norm=LogNorm(vmin=1, vmax=max(2, counts.max())),
            shading="auto",
        )
        fig.colorbar(mesh, ax=ax, label="Pairs / bin")
        ax.set(
            xlabel="Prompt charge [ADC sample]",
            ylabel="Delayed charge [ADC sample]",
            title=title,
            aspect="equal",
        )
        save(
            "pulse_" + key,
            fig,
            {k: v for k, v in data.items() if k.startswith(key) or k == "charge_edges"},
            "Same full charge axes; lower boundaries arise from explicit selection. Not IBD truth.",
        )
    fig, ax = plt.subplots(figsize=(9, 5))
    for key in ("quality_veto", "before_score", "selected"):
        if key + "_dt" in data:
            ax.stairs(data[key + "_dt"], data["dt_edges_us"], label=key)
    ax.set(
        xlabel="Delayed - prompt [us]",
        ylabel="Pairs / bin",
        title="Time difference before/after source selection",
    )
    ax.legend()
    save(
        "pulse_dt",
        fig,
        {k: v for k, v in data.items() if k.endswith("_dt") or k == "dt_edges_us"},
        "Raw correlated + accidental pairs within the configured window; no capture-time fit.",
    )
    fig, ax = plt.subplots(figsize=(9, 6))
    counts = np.asarray(data["charge_psd_records"])
    mesh = ax.pcolormesh(
        data["charge_edges"],
        data["psd_edges"],
        counts.T,
        norm=LogNorm(vmin=1, vmax=max(2, counts.max())),
        shading="auto",
    )
    fig.colorbar(mesh, ax=ax, label="Quality-passing records / bin")
    ax.set(
        xlabel="Charge [ADC sample]",
        ylabel="Mean PSD = mean(1 - Q40/Q220)",
        title="Recorded pulse response",
    )
    save(
        "pulse_psd",
        fig,
        {k: data[k] for k in ("charge_edges", "psd_edges", "charge_psd_records")},
        "All main-quality-passing records; before role/veto/score selection, "
        "not a pure neutron sample.",
    )
