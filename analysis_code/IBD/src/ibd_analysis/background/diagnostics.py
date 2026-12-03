"""Descriptive stability diagnostics; do not certify stationarity or reactor state."""

import numpy as np


def rate_diagnostics(blocks):
    result = []
    for segment_id in dict.fromkeys(b["segment_id"] for b in blocks):
        rows = [b for b in blocks if b["segment_id"] == segment_id]
        elapsed = np.array([(b["stop_ns"] - b["start_ns"]) / 1e9 for b in rows])
        records = np.array([b["record_count"] for b in rows])
        clean = np.array([b["clean_time_s"] for b in rows])
        rates = np.divide(records, elapsed, out=np.zeros(len(rows)), where=elapsed > 0)
        prompt = np.array([b["prompt_singles"] for b in rows])
        delayed = np.array([b["delayed_singles"] for b in rows])
        rate_p = np.divide(prompt, clean, out=np.zeros(len(rows)), where=clean > 0)
        rate_d = np.divide(delayed, clean, out=np.zeros(len(rows)), where=clean > 0)
        total = int(records.sum())
        expected = records.sum() * elapsed / elapsed.sum() if elapsed.sum() else np.zeros(len(rows))
        positive = expected > 0
        dispersion = (
            float(
                np.sum((records[positive] - expected[positive]) ** 2 / expected[positive])
                / (positive.sum() - 1)
            )
            if positive.sum() > 1
            else None
        )
        result.append(
            {
                "segment_id": segment_id,
                "blocks": len(rows),
                "gti_records": total,
                "record_rate_per_elapsed_s": float(total / elapsed.sum())
                if elapsed.sum()
                else None,
                "record_rate_min_max": [float(rates.min()), float(rates.max())],
                "prompt_rate_min_max": [float(rate_p.min()), float(rate_p.max())],
                "delayed_rate_min_max": [float(rate_d.min()), float(rate_d.max())],
                "ch2_signal_fraction": sum(b["ch2_signal_count"] for b in rows) / total
                if total
                else None,
                "ch3_signal_fraction": sum(b["ch3_signal_count"] for b in rows) / total
                if total
                else None,
                "main_failed_fraction": sum(b["main_failed_count"] for b in rows) / total
                if total
                else None,
                "poisson_dispersion_diagnostic": dispersion,
                "lag1_record_rate_correlation": float(np.corrcoef(rates[:-1], rates[1:])[0, 1])
                if len(rates) > 3 and rates[:-1].std() > 0 and rates[1:].std() > 0
                else None,
                "interpretation": (
                    "descriptive observed stream diagnostic; no stationarity certification"
                ),
            }
        )
    return result
