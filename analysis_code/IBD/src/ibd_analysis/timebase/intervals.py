"""Half-open intervals. Empty GTIs remain empty; final records remain in the reader."""

from collections.abc import Iterable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

from ibd_analysis.contracts import Segment, TimeInterval, WallClockAnchor


def normalize_intervals(intervals: Iterable[TimeInterval]) -> tuple[TimeInterval, ...]:
    merged: list[TimeInterval] = []
    for item in sorted(intervals, key=lambda x: (x.start_ns, x.stop_ns)):
        if merged and item.start_ns <= merged[-1].stop_ns:
            old = merged.pop()
            reasons = sorted(set(old.reason.split("; ") + item.reason.split("; ")))
            merged.append(
                TimeInterval(
                    start_ns=old.start_ns,
                    stop_ns=max(old.stop_ns, item.stop_ns),
                    reason="; ".join(reasons),
                )
            )
        else:
            merged.append(item)
    return tuple(merged)


def apply_exclusions(
    segment: Segment,
    *,
    bad_intervals: Iterable[TimeInterval] = (),
    stream_unknown_intervals: Iterable[TimeInterval] = (),
) -> Segment:
    """Subtract exclusions from *existing* GTIs without restoring earlier exclusions.

    Main event quality alone is not a stream exclusion. Callers supply explicit DQ
    intervals and reasons. Out-of-range intervals are rejected, never silently clipped.
    """
    bad = normalize_intervals((*segment.bad_intervals, *bad_intervals))
    unknown = normalize_intervals((*segment.stream_unknown_intervals, *stream_unknown_intervals))
    excluded = normalize_intervals((*bad, *unknown))
    if any(i.stop_ns > segment.elapsed_ns for i in excluded):
        raise ValueError("exclusion is outside the segment span")
    good = []
    for interval in segment.good_intervals:
        cursor = interval.start_ns
        for cut in excluded:
            if cut.stop_ns <= cursor or cut.start_ns >= interval.stop_ns:
                continue
            if cursor < cut.start_ns:
                good.append(
                    TimeInterval(start_ns=cursor, stop_ns=cut.start_ns, reason=interval.reason)
                )
            cursor = max(cursor, cut.stop_ns)
        if cursor < interval.stop_ns:
            good.append(
                TimeInterval(start_ns=cursor, stop_ns=interval.stop_ns, reason=interval.reason)
            )
    return segment.validated_replace(
        good_intervals=tuple(good), bad_intervals=bad, stream_unknown_intervals=unknown
    )


def contains(intervals: Iterable[TimeInterval], local_ns: np.ndarray) -> np.ndarray:
    """Return half-open membership; the inclusive last source record may be outside GTI."""
    if local_ns.dtype != np.dtype("int64") or local_ns.ndim != 1:
        raise ValueError("local_ns must be a one-dimensional int64 array")
    ordered = normalize_intervals(intervals)
    if not ordered:
        return np.zeros(local_ns.shape, dtype=bool)
    starts = np.array([i.start_ns for i in ordered], dtype=np.int64)
    stops = np.array([i.stop_ns for i in ordered], dtype=np.int64)
    indices = np.searchsorted(starts, local_ns, side="right") - 1
    return (indices >= 0) & (local_ns < stops[np.maximum(indices, 0)])


def coarse_kst(anchor: WallClockAnchor, local_ns: int) -> datetime:
    """Plot-only timestamp quantized to anchor precision, never a pair time reference."""
    if type(local_ns) is not int or local_ns < 0:
        raise ValueError("local_ns must be a nonnegative integer")
    offset = local_ns - anchor.local_ns
    quantized = (offset // anchor.precision_ns) * anchor.precision_ns
    return datetime.fromtimestamp(anchor.unix_s, ZoneInfo("Asia/Seoul")) + timedelta(
        microseconds=quantized // 1000
    )
