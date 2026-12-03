"""Observed (record-triggered) muon evidence; no inferred independent history."""

import numpy as np

from ibd_analysis.contracts import ChannelSignal, SourceEventRef, TimeInterval, VetoTag
from ibd_analysis.contracts.api import SIGNAL_CODES
from ibd_analysis.timebase import contains, normalize_intervals

from .inputs import VERSION

TAG_NAMES = ("false", "true", "unknown")
CONTEXT_NAMES = ("complete", "unknown", "truncated")


def tag_codes(ch2, ch3):
    return np.where((ch2 == 1) | (ch3 == 1), 1, np.where((ch2 == 0) & (ch3 == 0), 0, 2)).astype(
        np.uint8
    )


def window_membership(times, tag_times, pre_ns, post_ns):
    """t ∈ [mu-pre,mu+post) iff t-post < mu <= t+pre; Python ints avoid overflow."""
    if not len(tag_times) or pre_ns + post_ns == 0:
        return np.zeros(len(times), dtype=bool)
    limit = np.iinfo(np.int64).max
    if max(pre_ns, post_ns) > limit - int(times.max(initial=0)):
        return np.array(
            [
                np.searchsorted(tag_times, int(t) + pre_ns, side="right")
                > np.searchsorted(tag_times, int(t) - post_ns, side="right")
                for t in times
            ]
        )
    return np.searchsorted(tag_times, times + pre_ns, side="right") > np.searchsorted(
        tag_times, times - post_ns, side="right"
    )


def veto_intervals(tag_times, segment, pre_ns, post_ns):
    """Clipped union within GTIs. Integer ns only; this is not a live-time estimate."""
    if pre_ns + post_ns == 0:
        return ()
    merged = []
    for mu in tag_times:
        start, stop = max(0, int(mu) - pre_ns), min(segment.elapsed_ns, int(mu) + post_ns)
        if start >= stop:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(stop, merged[-1][1]))
        else:
            merged.append((start, stop))
    return intersect_gti(merged, segment)


def intersect_gti(merged, segment):
    """Intersect an already sorted union with GTIs without merging across DQ gaps."""
    result = []
    gti = normalize_intervals(segment.good_intervals)
    g = 0
    for start, stop in merged:
        while g < len(gti) and gti[g].stop_ns <= start:
            g += 1
        j = g
        while j < len(gti) and gti[j].start_ns < stop:
            lo, hi = max(start, gti[j].start_ns), min(stop, gti[j].stop_ns)
            if lo < hi:
                result.append(TimeInterval(start_ns=lo, stop_ns=hi, reason="observed muon veto"))
            j += 1
    return tuple(result)


def iter_tags(prepared):
    """Optional lazy contract cards; compact arrays are preferred for entire DAY4."""
    batch, prov = prepared.features, prepared.provenance
    config = prov["config"]["veto"]
    from ibd_analysis.contracts import ArtifactRef, VetoConfig

    a, seg = batch.columns, batch.segment
    states = {v: k for k, v in SIGNAL_CODES.items()}
    codes = tag_codes(a["signal_ch2"], a["signal_ch3"])
    unknown = contains(seg.stream_unknown_intervals, a["local_ns"])
    bad = contains(seg.bad_intervals, a["local_ns"])
    for i in range(len(codes)):
        signals = [
            ChannelSignal(
                channel=ch,
                state=states[int(a[f"signal_ch{ch}"][i])],
                threshold_adc=config[f"ch{ch}_threshold_adc"],
                reason=f"S02 {config['mode']} evidence before main cuts",
                pulse_peak_times_ns=(float(a[f"PulseStart_T0_CH{ch}"][i]),)
                if a[f"signal_ch{ch}"][i] == 1 and config["mode"] == "recorded_peak_or"
                else (),
            )
            for ch in (2, 3)
        ]
        yield VetoTag(
            source=SourceEventRef.create(
                seg.file_sha256, seg.tree_cycle, int(a["entry_index"][i]), tree_name=seg.tree_name
            ),
            segment_id=seg.segment_id,
            local_ns=int(a["local_ns"][i]),
            ch2=signals[0],
            ch3=signals[1],
            state=TAG_NAMES[int(codes[i])],
            mode=config["mode"],
            algorithm_version=VERSION,
            veto_config_hash=VetoConfig.model_validate(config).fingerprint(),
            context="unknown" if unknown[i] else ("truncated" if bad[i] else "complete"),
            legacy_cache=ArtifactRef.model_validate(prov["legacy_artifact"])
            if prov["legacy_artifact"]
            else None,
        )
