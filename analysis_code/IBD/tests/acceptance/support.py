"""Independent event facts and their synthetic scalar representation."""

import numpy as np

from ibd_analysis.contracts import (
    AnalysisConfig,
    ColumnBatch,
    EnergyWindow,
    MultiplicityConfig,
    Segment,
    TimeInterval,
    VetoConfig,
    file_id,
    segment_id,
)
from ibd_analysis.contracts.api import SCALAR_DTYPES
from ibd_analysis.features import AcquisitionSettings, FeatureBuilder
from ibd_analysis.selection import SelectionStage, prepare_batch


def config(**changes):
    cfg = AnalysisConfig(
        profile_name="S07 independent synthetic",
        prompt=EnergyWindow(low=10, high=20),
        delayed=EnergyWindow(low=15, high=30),
        dt_min_ns=16,
        dt_max_ns=80,
        veto=VetoConfig(
            ch2_threshold_adc=30,
            ch3_threshold_adc=30,
            threshold_basis="S07 synthetic only",
            pre_ns=16,
            post_ns=24,
        ),
        multiplicity=MultiplicityConfig(
            main_like_window=EnergyWindow(low=10, high=30), before_prompt_ns=24, after_delayed_ns=16
        ),
    )
    return cfg.validated_replace(**changes)


def event(t, q=16.0, main=True, s2="no_signal", s3="no_signal"):
    return dict(t=t, q=q, main=main, s2=s2, s3=s3)


def acquisition():
    return AcquisitionSettings(
        polarity=("falling",) * 4,
        adc_bits=14,
        input_range_mvpp=2000,
        baseline_samples=411,
        evidence="S07 synthetic declared metadata",
    )


def fixture(events, good=None, unknown=(), sha="7" * 64):
    n, stop = len(events), events[-1]["t"]
    origin = 2**64 - stop // 8 - 1000
    good = [(0, stop)] if good is None else good
    seg = Segment(
        segment_id=segment_id(sha, "phys_tree", 2, 0, n),
        file_sha256=sha,
        file_id=file_id(sha),
        tree_cycle=2,
        entry_start=0,
        entry_stop=n,
        first_ttt=origin,
        last_ttt=origin + stop // 8,
        elapsed_ns=stop,
        boundary_reason="dataset_start",
        good_intervals=tuple(
            TimeInterval(start_ns=left_bound, stop_ns=r, reason="S07 GTI") for left_bound, r in good
        ),
        stream_unknown_intervals=tuple(
            TimeInterval(start_ns=left_bound, stop_ns=r, reason="S07 damaged stream")
            for left_bound, r in unknown
        ),
    )
    a = {k: np.zeros(n, dtype=dtype) for k, dtype in SCALAR_DTYPES.items()}
    a["entry_index"][:] = a["EventID"][:] = a["BoardEventCounter"][:] = np.arange(n)
    a["local_ns"][:] = [e["t"] for e in events]
    a["SyncTime_TTT"][:] = [origin + e["t"] // 8 for e in events]
    a["ChannelMask"][:] = 15
    a["RecordLength"][:] = 1030
    for ch in range(4):
        a[f"Baseline_CH{ch}"][:] = 1000
        a[f"PulseStart_T0_CH{ch}"][:] = 1000
        a[f"PulseHeight_CH{ch}"][:] = 100 if ch < 2 else 0
        a[f"Charge_CH{ch}"][:] = [e["q"] / 2 for e in events] if ch < 2 else 0
        a[f"ShortCharge_CH{ch}"][:] = a[f"Charge_CH{ch}"]
    for i, e in enumerate(events):
        if not e["main"]:
            a["PulseHeight_CH0"][i] = 1000  # rail proxy, preserves the charge
        for ch in (2, 3):
            state = e[f"s{ch}"]
            if state == "signal":
                a[f"PulseHeight_CH{ch}"][i] = 1000  # large/rail veto remains valid
            elif state == "unobserved":
                a["ChannelMask"][i] &= 15 ^ (1 << ch)
            elif state == "invalid":
                a[f"Baseline_CH{ch}"][i] = np.nan
    return ColumnBatch(seg, 0, n, a)


def run(raw, cfg, chunk, checkpoint=None):
    builder = FeatureBuilder(acquisition())
    stage, rows = None, {}
    for start in range(0, raw.entry_stop, chunk):
        stop = min(start + chunk, raw.entry_stop)
        batch = ColumnBatch(
            raw.segment, start, stop, {k: v[start:stop] for k, v in raw.columns.items()}
        )
        prepared = prepare_batch(batch, cfg, builder, scalar_dependency_hash="b" * 64)
        if stage is None:
            stage = SelectionStage(raw.segment, cfg, prepared.provenance)
        stage.feed(prepared)
        for block in stage.drain():
            for row in block.iter_candidates():
                key = row.prompt.entry_index, row.delayed.entry_index
                assert key not in rows
                rows[key] = row
        if checkpoint is not None and start == chunk:
            stage.checkpoint(checkpoint)
            stage = SelectionStage.restore(checkpoint, expected_provenance=prepared.provenance)
    stage.require_complete()
    return rows, stage
