"""Streaming channel diagnostics, separately for each segment and local time bin."""

import numpy as np

from ibd_analysis.contracts import QualityFlag


class DQAccumulator:
    def __init__(self, builder, config, *, bin_width_ns=600_000_000_000):
        if type(bin_width_ns) is not int or bin_width_ns <= 0:
            raise ValueError("DQ bin width must be a positive integer ns")
        self.builder = builder
        self.config = config
        self.bin_width_ns = bin_width_ns
        self._bins = {}

    def update(self, batch):
        out, qc, *_ = self.builder._calculate(batch.columns, batch.segment.segment_id, self.config)
        indexes = batch.columns["local_ns"] // self.bin_width_ns
        for index in np.unique(indexes):
            rows = indexes == index
            key = batch.segment.segment_id, int(index)
            record = self._bins.setdefault(
                key,
                {
                    "segment_id": key[0],
                    "start_ns": key[1] * self.bin_width_ns,
                    "stop_ns": (key[1] + 1) * self.bin_width_ns,
                    "records": 0,
                    "channels": [
                        {
                            "channel": ch,
                            "observed": 0,
                            "signal": 0,
                            "no_signal": 0,
                            "invalid": 0,
                            "unobserved": 0,
                            "qc_counts": {flag.name: 0 for flag in QualityFlag},
                            "baseline_count": 0,
                            "baseline_sum_adc": 0.0,
                            "height_sum_adc": 0.0,
                            "height_count": 0,
                        }
                        for ch in range(4)
                    ],
                },
            )
            record["records"] += int(rows.sum())
            for ch, channel in enumerate(record["channels"]):
                observed = rows & ((batch.columns["ChannelMask"] & (1 << ch)) != 0)
                channel["observed"] += int(observed.sum())
                for flag in QualityFlag:
                    channel["qc_counts"][flag.name] += int(
                        np.count_nonzero(qc[ch, rows] & int(flag))
                    )
                for branch, label in [("Baseline", "baseline"), ("PulseHeight", "height")]:
                    value = batch.columns[f"{branch}_CH{ch}"]
                    finite = observed & np.isfinite(value)
                    channel[f"{label}_sum_adc"] += float(value[finite].sum())
                    channel[f"{label}_count"] += int(finite.sum())
                if ch in (2, 3):
                    for code, name in enumerate(("no_signal", "signal", "unobserved", "invalid")):
                        channel[name] += int(np.count_nonzero(out[f"signal_ch{ch}"][rows] == code))

    def snapshot(self):
        import copy

        bins = copy.deepcopy([self._bins[key] for key in sorted(self._bins)])
        for record in bins:
            for channel in record["channels"]:
                for label in ("baseline", "height"):
                    count = channel[f"{label}_count"]
                    channel[f"{label}_mean_adc"] = (
                        channel[f"{label}_sum_adc"] / count if count else None
                    )
                ch = channel["channel"]
                channel["signal_fraction_of_records"] = (
                    channel["signal"] / record["records"] if ch in (2, 3) else None
                )
                channel["threshold_adc"] = (
                    getattr(self.config.veto, f"ch{ch}_threshold_adc") if ch >= 2 else None
                )
        return {
            "config_hash": self.config.fingerprint(),
            "bin_width_ns": self.bin_width_ns,
            "threshold_unit": "ADC",
            "comparison": ">=",
            "bins": bins,
            "scope": "recorded channels; signal fraction is not standalone veto rate",
            "limitations": [
                "baseline mean drift only; baseline RMS unavailable",
                "CH2 and CH3 kept separately; no automatic channel exclusion",
            ],
        }
