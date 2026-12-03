"""Chunk-independent diagnostics. Subtract unsigned counters only after comparing them."""

from dataclasses import dataclass, field

import numpy as np

MAX_LOCAL_TICKS = np.iinfo(np.int64).max // 8
DT_LIMITS_NS = (0, 1000, 2000, 5000, 10_000, 100_000, 200_000, 1_000_000)


def local_nanoseconds(ttt: np.ndarray, first_ttt: int) -> np.ndarray:
    if ttt.dtype != np.dtype("uint64") or ttt.ndim != 1:
        raise ValueError("TTT must be a one-dimensional uint64 array")
    if type(first_ttt) is not int or not 0 <= first_ttt < 2**64:
        raise ValueError("first_ttt must be a uint64 integer")
    if np.any(ttt < first_ttt):
        raise ValueError("TTT before segment origin: split/reset before unsigned subtraction")
    ticks = ttt - np.uint64(first_ttt)
    if np.any(ticks > MAX_LOCAL_TICKS):
        raise OverflowError("segment local time exceeds int64 nanoseconds")
    return ticks.astype(np.int64) * 8


@dataclass
class TimingScanner:
    """Scan every record, carrying the previous record across input chunks.

    Reset and accepted-stream counter/ID discontinuities split the stream. Equal
    TTTs retain entry order. A long trigger interval alone is not missing history;
    an optional, explicitly chosen gap threshold can request extra segmentation.
    """

    event_id_bits: int = 32
    gap_threshold_ns: int | None = None
    entries: int = 0
    first_ttt: int | None = None
    last_ttt: int | None = None
    previous_id: int | None = None
    previous_counter: int | None = None
    boundaries: list[dict] = field(default_factory=list)
    spans: list[dict] = field(default_factory=list)
    counts: dict = field(
        default_factory=lambda: {
            "ttt_decreases": 0,
            "ttt_equal": 0,
            "event_id_nonconsecutive": 0,
            "counter_nonconsecutive_mod24": 0,
            "large_gaps": 0,
            "read_errors": 0,
        }
    )
    channel_masks: dict[str, int] = field(default_factory=dict)
    record_lengths: dict[str, int] = field(default_factory=dict)
    adjacent_dt_lt_ns: dict[str, int] = field(
        default_factory=lambda: {str(n): 0 for n in DT_LIMITS_NS}
    )
    max_adjacent_ticks: int = 0
    ttt_step_gcd: int = 0
    recorded_samples: int = 0
    _span_start: int = 0
    _span_first: int | None = None
    _span_reason: str = "dataset_start"
    _finished: bool = False

    def __post_init__(self):
        if self.event_id_bits not in (32, 64):
            raise ValueError("EventID width must be 32 or 64")
        if self.gap_threshold_ns is not None and (
            type(self.gap_threshold_ns) is not int or self.gap_threshold_ns <= 0
        ):
            raise ValueError("gap threshold must be a positive integer ns")

    def feed(self, columns: dict[str, np.ndarray]) -> None:
        if self._finished:
            raise ValueError("timing scanner is already finished")
        ttt = columns["SyncTime_TTT"]
        ids = columns["EventID"].astype(np.uint64, copy=False)
        counters = columns["BoardEventCounter"].astype(np.uint64, copy=False)
        if ttt.dtype != np.dtype("uint64") or ttt.ndim != 1 or not len(ttt):
            raise ValueError("timing scan requires nonempty uint64 TTT")
        if any(v.shape != ttt.shape for v in columns.values()):
            raise ValueError("timing columns must have matching row counts")
        if np.any(counters >= 2**24) or np.any(columns["RecordLength"] == 0):
            raise ValueError("invalid board counter (24-bit) or zero record length")
        if self.entries:
            prev = np.concatenate((np.array([self.last_ttt], dtype=np.uint64), ttt[:-1]))
            prev_id = np.concatenate((np.array([self.previous_id], dtype=np.uint64), ids[:-1]))
            prev_count = np.concatenate(
                (np.array([self.previous_counter], dtype=np.uint64), counters[:-1])
            )
            current, current_id, current_count, offset = ttt, ids, counters, 0
        else:
            self.first_ttt = self._span_first = int(ttt[0])
            prev, current = ttt[:-1], ttt[1:]
            prev_id, current_id = ids[:-1], ids[1:]
            prev_count, current_count, offset = counters[:-1], counters[1:], 1
        decrease = current < prev
        equal = current == prev
        expected_ids = (prev_id + np.uint64(1)) & np.uint64(2**self.event_id_bits - 1)
        id_bad = current_id != expected_ids
        counter_bad = current_count != ((prev_count + np.uint64(1)) & np.uint64(0xFFFFFF))
        safe = ~decrease
        delta = current[safe] - prev[safe]
        for limit in DT_LIMITS_NS:
            self.adjacent_dt_lt_ns[str(limit)] += int(np.count_nonzero(delta < (limit + 7) // 8))
        if delta.size:
            self.max_adjacent_ticks = max(self.max_adjacent_ticks, int(delta.max()))
            import math

            self.ttt_step_gcd = math.gcd(self.ttt_step_gcd, int(np.gcd.reduce(delta)))
        large = np.zeros(current.shape, dtype=bool)
        if self.gap_threshold_ns is not None:
            large[safe] = delta > self.gap_threshold_ns // 8
        for name, flag in (
            ("ttt_decreases", decrease),
            ("ttt_equal", equal),
            ("event_id_nonconsecutive", id_bad),
            ("counter_nonconsecutive_mod24", counter_bad),
            ("large_gaps", large),
        ):
            self.counts[name] += int(np.count_nonzero(flag))
        for index in np.flatnonzero(decrease | id_bad | counter_bad | large):
            entry = self.entries + offset + int(index)
            reason = "time_reset" if decrease[index] else "stream_gap"
            self._close_span(entry, int(prev[index]))
            self.boundaries.append(
                {
                    "entry_index": entry,
                    "reason": reason,
                    "previous_ttt": int(prev[index]),
                    "ttt": int(current[index]),
                    "event_id_gap": bool(id_bad[index]),
                    "counter_gap": bool(counter_bad[index]),
                    "explicit_large_gap": bool(large[index]),
                }
            )
            self._span_start, self._span_first, self._span_reason = (
                entry,
                int(current[index]),
                reason,
            )
        for name, target in (
            ("ChannelMask", self.channel_masks),
            ("RecordLength", self.record_lengths),
        ):
            values, frequencies = np.unique(columns[name], return_counts=True)
            for value, frequency in zip(values, frequencies, strict=True):
                key = str(int(value))
                target[key] = target.get(key, 0) + int(frequency)
        self.recorded_samples += sum(
            int(k) * int(v)
            for k, v in zip(*np.unique(columns["RecordLength"], return_counts=True), strict=True)
        )
        self.entries += len(ttt)
        self.last_ttt, self.previous_id, self.previous_counter = (
            int(ttt[-1]),
            int(ids[-1]),
            int(counters[-1]),
        )

    def _close_span(self, stop: int, last: int) -> None:
        if last < self._span_first or last - self._span_first > MAX_LOCAL_TICKS:
            raise OverflowError("invalid or overflowing segment local time")
        self.spans.append(
            {
                "entry_start": self._span_start,
                "entry_stop": stop,
                "first_ttt": self._span_first,
                "last_ttt": last,
                "boundary_reason": self._span_reason,
            }
        )

    def finish(self) -> dict:
        if not self.entries:
            raise ValueError("empty phys_tree")
        if not self._finished:
            self._close_span(self.entries, self.last_ttt)
            self._finished = True
        return {
            "entries": self.entries,
            "first_ttt": self.first_ttt,
            "last_ttt": self.last_ttt,
            **self.counts,
            "channel_masks": dict(self.channel_masks),
            "record_lengths": dict(self.record_lengths),
            "adjacent_dt_lt_ns": dict(self.adjacent_dt_lt_ns),
            "max_adjacent_ticks": self.max_adjacent_ticks,
            "ttt_step_gcd": self.ttt_step_gcd,
            "recorded_window_ns": self.recorded_samples * 2,
            "elapsed_ns": sum((s["last_ttt"] - s["first_ttt"]) * 8 for s in self.spans),
            "gap_threshold_ns": self.gap_threshold_ns,
            "boundaries": list(self.boundaries),
            "spans": list(self.spans),
        }
