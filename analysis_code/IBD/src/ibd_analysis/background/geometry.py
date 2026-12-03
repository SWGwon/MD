"""Continuous observed pair opportunities; integer-ns endpoints, s² integrals.

This integrates time geometry, NOT recording efficiency or multiplicity acceptance.
"""

import numpy as np

from ibd_analysis.contracts import ExposureSummary, PairAcceptance
from ibd_analysis.selection.veto import veto_intervals


def intervals(items):
    return np.array([(x.start_ns, x.stop_ns) for x in items], dtype=np.int64).reshape(-1, 2)


def intersection(a, b):
    out = []
    i = j = 0
    while i < len(a) and j < len(b):
        lo, hi = max(a[i, 0], b[j, 0]), min(a[i, 1], b[j, 1])
        if lo < hi:
            out.append((lo, hi))
        if a[i, 1] < b[j, 1]:
            i += 1
        else:
            j += 1
    return np.asarray(out, dtype=np.int64).reshape(-1, 2)


def subtract(a, b):
    out, j = [], 0
    for lo, hi in a:
        while j < len(b) and b[j, 1] <= lo:
            j += 1
        k, cursor = j, lo
        while k < len(b) and b[k, 0] < hi:
            if cursor < b[k, 0]:
                out.append((cursor, min(hi, b[k, 0])))
            cursor = max(cursor, b[k, 1])
            k += 1
        if cursor < hi:
            out.append((cursor, hi))
    return np.asarray(out, dtype=np.int64).reshape(-1, 2)


def clip(a, lo, hi):
    if lo >= hi:
        return np.empty((0, 2), dtype=np.int64)
    # Narrow before intersection: important for many blocks and observed tags.
    begin = np.searchsorted(a[:, 1], lo, side="right")
    end = np.searchsorted(a[:, 0], hi, side="left")
    return intersection(a[begin:end], np.array([[lo, hi]], dtype=np.int64))


def duration(a):
    return int(np.sum(a[:, 1] - a[:, 0], dtype=np.int64)) / 1e9


def band_area(a, b, low, high):
    """Exact piecewise-linear overlap integral ∫low^high |A ∩ (B-dt)| ddt.

    Avoid subtracting squares of absolute times (catastrophic cancellation for
    hour-long GTIs and microsecond windows). Only nearby interval pairs enter.
    """
    if not len(a) or not len(b):
        return 0.0
    lo = np.searchsorted(b[:, 1], a[:, 0] + low, side="right")
    hi = np.searchsorted(b[:, 0], a[:, 1] + high, side="left")
    lengths = np.maximum(hi - lo, 0)
    ai = np.repeat(np.arange(len(a)), lengths)
    if not len(ai):
        return 0.0
    bi = (
        np.repeat(lo, lengths)
        + np.arange(len(ai))
        - np.repeat(np.cumsum(lengths) - lengths, lengths)
    )
    aa, bb, cc, dd = a[ai, 0], a[ai, 1], b[bi, 0], b[bi, 1]
    knots = np.sort(np.clip(np.stack([cc - bb, cc - aa, dd - bb, dd - aa]), low, high), axis=0)
    knots = np.vstack([np.full(len(ai), low), knots, np.full(len(ai), high)])
    height = np.maximum(0, np.minimum(bb, dd - knots) - np.maximum(aa, cc - knots))
    return (
        float(
            np.sum(
                np.diff(knots, axis=0).astype(float)
                * (height[1:].astype(float) + height[:-1])
                * 0.5
            )
        )
        / 1e18
    )


def observed_geometry(evaluator):
    seg, cfg, a = evaluator.segment, evaluator.config, evaluator.a
    good = intervals(seg.good_intervals)
    veto = intervals(
        veto_intervals(a["local_ns"][a["tag"] == 1], seg, cfg.veto.pre_ns, cfg.veto.post_ns)
    )
    unknown = intervals(
        veto_intervals(a["local_ns"][a["tag"] == 2], seg, cfg.veto.pre_ns, cfg.veto.post_ns)
    )
    clean = subtract(
        subtract(subtract(good, veto), unknown), intervals(seg.stream_unknown_intervals)
    )
    exposure = ExposureSummary(
        segment_ids=(seg.segment_id,),
        elapsed_observed_s=seg.elapsed_ns / 1e9,
        good_time_s=duration(good),
        observed_veto_excluded_s=duration(veto),
        analysis_exposure_s=duration(clean),
        analysis_exposure_definition=(
            "GTI minus union of observed veto and unknown-tag influence and explicit "
            "stream-unknown intervals; no waveform-duration, DAQ-busy, efficiency, "
            "same-record, context-edge or multiplicity correction"
        ),
        pair_acceptance=PairAcceptance(
            status="unvalidated",
            definition=(
                "Full pair acceptance includes time geometry, event selection, recording "
                "and multiplicity. Only continuous geometric opportunity in s² is computed; "
                "see S04 block sidecar. This is not single-event exposure."
            ),
            evidence=("Exact overlap integration of both endpoints and source/shift geometry",),
        ),
    )
    return good, clean, exposure


def opportunities(clean, start, stop, evaluator, shifts):
    left, right = evaluator.context_margins()
    cfg = evaluator.config
    p = clip(clean, start + left, stop)
    d = clip(clean, start, stop - right)
    original_d = clip(clean, start + cfg.veto.post_ns, stop - cfg.veto.pre_ns - 1)
    values = [band_area(p, d, cfg.dt_min_ns, cfg.dt_max_ns)]
    for shift in shifts:
        moved = original_d - shift
        values.append(band_area(p, intersection(d, moved), cfg.dt_min_ns, cfg.dt_max_ns))
    return np.asarray(values)
