"""S03 fixtures only; no writes to shared fixture/data."""

import numpy as np

from ibd_analysis.contracts import (
    AnalysisConfig,
    ColumnBatch,
    EnergyWindow,
    MultiplicityConfig,
    Segment,
    TimeInterval,
    VetoConfig,
    content_hash,
    file_id,
    segment_id,
)
from ibd_analysis.contracts.api import SCALAR_DTYPES
from ibd_analysis.features import AcquisitionSettings, FeatureBuilder
from ibd_analysis.selection import SelectionStage, prepare_batch


def config(**changes):
    base = AnalysisConfig(
        profile_name="s03_synthetic",
        dt_min_ns=16,
        dt_max_ns=80,
        prompt=EnergyWindow(low=100, high=20000),
        delayed=EnergyWindow(low=100, high=20000),
        veto=VetoConfig(
            ch2_threshold_adc=30,
            ch3_threshold_adc=30,
            threshold_basis="synthetic",
            pre_ns=16,
            post_ns=24,
        ),
        multiplicity=MultiplicityConfig(
            main_like_window=EnergyWindow(low=100, high=20000),
            before_prompt_ns=16,
            after_delayed_ns=24,
        ),
    )
    return base.validated_replace(**changes)


def builder(settings=None, calibrations=None, legacy_signals=None):
    return FeatureBuilder(
        AcquisitionSettings(
            polarity=("falling",) * 4,
            adc_bits=14,
            input_range_mvpp=2000,
            baseline_samples=411,
            evidence="S03 synthetic acquisition",
        ),
        settings=settings,
        calibrations=calibrations,
        legacy_signals=legacy_signals,
    )


def batch(
    times,
    *,
    sha="a" * 64,
    first_ttt=2**64 - 20_000_000,
    changes=None,
    good=None,
    unknown=(),
    bad=(),
):
    times = np.asarray(times, dtype=np.int64)
    assert times[0] == 0 and np.all(times % 8 == 0)
    n, end = len(times), int(times[-1])
    seg = Segment(
        segment_id=segment_id(sha, "phys_tree", 2, 0, n),
        file_sha256=sha,
        file_id=file_id(sha),
        tree_cycle=2,
        entry_start=0,
        entry_stop=n,
        first_ttt=first_ttt,
        last_ttt=first_ttt + end // 8,
        elapsed_ns=end,
        boundary_reason="dataset_start",
        good_intervals=tuple(good)
        if good is not None
        else (
            (TimeInterval(start_ns=0, stop_ns=end, reason="synthetic observed stream"),)
            if end
            else ()
        ),
        stream_unknown_intervals=unknown,
        bad_intervals=bad,
    )
    a = {key: np.zeros(n, dtype=dtype) for key, dtype in SCALAR_DTYPES.items()}
    a.update(
        entry_index=np.arange(n, dtype=np.int64),
        local_ns=times,
        SyncTime_TTT=np.array([first_ttt + int(t) // 8 for t in times], dtype=np.uint64),
    )
    a["EventID"][:] = np.arange(n)
    a["BoardEventCounter"][:] = np.arange(n)
    a["ChannelMask"][:] = 15
    a["RecordLength"][:] = 1030
    for ch in range(4):
        for name in ("Charge", "ShortCharge"):
            a[f"{name}_CH{ch}"][:] = 6000 if ch < 2 else 1
        a[f"PulseHeight_CH{ch}"][:] = 200 if ch < 2 else 0
        a[f"PulseStart_T0_CH{ch}"][:] = 1000
        a[f"Baseline_CH{ch}"][:] = 1000
    for key, rows in (changes or {}).items():
        for i, v in rows.items():
            a[key][i] = v
    return ColumnBatch(seg, 0, n, a)


def slices(raw, size):
    for start in range(raw.entry_start, raw.entry_stop, size):
        stop = min(start + size, raw.entry_stop)
        yield ColumnBatch(
            raw.segment, start, stop, {k: v[start:stop] for k, v in raw.columns.items()}
        )


def prepare(raw, cfg, b=None):
    return prepare_batch(
        raw, cfg, b or builder(), scalar_dependency_hash=content_hash("synthetic source")
    )


def run(raw, cfg, size, b=None, checkpoint=None):
    b = b or builder()
    stage, rows = None, []
    for index, chunk in enumerate(slices(raw, size)):
        prepared = prepare(chunk, cfg, b)
        if stage is None:
            stage = SelectionStage(chunk.segment, cfg, prepared.provenance)
        stage.feed(prepared)
        rows.extend(row for block in stage.drain() for row in block.iter_candidates())
        if checkpoint is not None and index == 1:
            stage.checkpoint(checkpoint)
            stage = SelectionStage.restore(checkpoint, expected_provenance=prepared.provenance)
    stage.require_complete()
    return rows, stage
