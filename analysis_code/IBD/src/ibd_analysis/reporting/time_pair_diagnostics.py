"""ADC distribution of saved temporal pairs, without any selection-mask cuts."""

import numpy as np
import pyarrow.parquet as pq

from ibd_analysis.jobs.storage import read_json


def time_pair_histogram(root, directory, records, segment, config, index, edges):
    pair_name = str(directory / "selection/diagnostic_pairs.parquet")
    summary_name = str(directory / "selection/selection.json")
    if pair_name not in index["files"] or summary_name not in index["files"]:
        raise ValueError("time-pair diagnostics are not sealed in the result")
    summary = read_json(root / summary_name)
    if summary["provenance"]["segment"] != segment or summary["provenance"]["config"] != config:
        raise ValueError("time-pair provenance differs from the saved selection")
    t = records["local_ns"]
    ttt = records["SyncTime_TTT"]
    if (
        t.dtype != np.dtype("int64")
        or ttt.dtype != np.dtype("uint64")
        or np.any(ttt < segment["first_ttt"])
        or not np.array_equal(t, ((ttt - np.uint64(segment["first_ttt"])) * 8).astype(np.int64))
        or (len(t) and (t[0] != 0 or t[-1] != segment["elapsed_ns"] or np.any(np.diff(t) < 0)))
    ):
        raise ValueError("time-pair feature times are inconsistent")
    counts = np.zeros((len(edges) - 1, len(edges) - 1), dtype=np.int64)
    totals = dict(generated=0, plotted=0, missing=0, outside=0)
    # Do not read failed_mask, main_pass, energy_status or any veto/quality flag.
    # Raw Qsum survives main-quality/calibration failure and remains in ADC_sample.
    for batch in pq.ParquetFile(root / pair_name).iter_batches(
        columns=["prompt_entry", "delayed_entry"], batch_size=65536, use_threads=False
    ):
        positions = []
        for role in ("prompt", "delayed"):
            entries = batch.column(f"{role}_entry").to_numpy()
            if entries.dtype.kind not in "iu" or np.any(
                (entries < segment["entry_start"]) | (entries >= segment["entry_stop"])
            ):
                raise ValueError("time-pair source entry is outside its bound segment")
            positions.append(entries.astype(np.int64) - segment["entry_start"])
        p, d = positions
        dt = t[d] - t[p]
        if np.any((p >= d) | (dt < config["dt_min_ns"]) | (dt >= config["dt_max_ns"])):
            raise ValueError("saved time pair is unordered or outside its time window")
        key = "energy_value" if config.get("waveform") else "qsum_adc_sample"
        x, y = records[key][p], records[key][d]
        finite = np.isfinite(x) & np.isfinite(y)
        hist = np.histogram2d(x[finite], y[finite], bins=(edges, edges))[0].astype(np.int64)
        counts += hist
        totals["generated"] += len(p)
        totals["plotted"] += int(hist.sum())
        totals["missing"] += int((~finite).sum())
        totals["outside"] += int(finite.sum() - hist.sum())
    if totals["generated"] != summary["generated_pairs"]:
        raise ValueError("time-pair row count differs from the saved selection")
    return (
        counts,
        totals,
        {
            "segment_id": segment["segment_id"],
            "pairs_path": pair_name,
            "pairs_sha256": index["files"][pair_name],
            **totals,
        },
    )
