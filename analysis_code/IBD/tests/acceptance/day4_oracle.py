"""Independent direct-ROOT DAY4 reference, with a delayed-first deque sweep.

No feature/selection/background production routines are called. The frozen
ADC profile is read as data; QA derives from schema3 metadata and contracts.
Small exhaustive tests separately establish endpoint and graph semantics.
"""

import bisect
import hashlib
import json
import resource
import time
from collections import deque
from pathlib import Path

import numpy as np
import uproot

from .oracle import pair_id

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path("/home/sgwon/MD/results/ibd/gui/S07/oracle")


def scalar_facts(a, cfg):
    n = len(a["SyncTime_TTT"])
    q = a["Charge_CH0"] + a["Charge_CH1"]
    main = np.isfinite(q) & (q > 0)
    state = []
    for ch in range(4):
        charge, short, height, baseline, peak = [
            a[f"{s}_CH{ch}"]
            for s in ("Charge", "ShortCharge", "PulseHeight", "Baseline", "PulseStart_T0")
        ]
        observed = (a["ChannelMask"] & (1 << ch)) != 0
        readable = (
            observed
            & np.isfinite(height)
            & (height >= 0)
            & np.isfinite(baseline)
            & (baseline >= 0)
            & (baseline <= 16383)
            & np.isfinite(peak)
            & (peak >= 0)
            & (peak <= 2 * (a["RecordLength"].astype(np.int64) - 1))
            & (peak % 2 == 0)
        )
        if ch < 2:
            main &= (
                readable
                & np.isfinite(charge)
                & np.isfinite(short)
                & (charge == short)
                & (charge > 0)
                & (baseline - height > 1)
                & (peak >= 20)
                & (peak + 40 <= 2 * a["RecordLength"])
            )
        else:
            signal = height >= cfg["veto"][f"ch{ch}_threshold_adc"]
            state.append(np.where(~observed, 2, np.where(~readable, 3, signal)).astype(np.uint8))
    tag = np.full(n, 2, dtype=np.uint8)
    tag[(state[0] == 0) & (state[1] == 0)] = 0
    tag[(state[0] == 1) | (state[1] == 1)] = 1
    return q, main, state, tag


def union_duration(t, tags, pre, post, end):
    starts = np.maximum(0, t[tags] - pre)
    stops = np.minimum(end, t[tags] + post)
    keep = starts < stops
    starts, stops = starts[keep], stops[keep]
    if not len(starts):
        return 0
    edges = np.r_[starts, stops]
    change = np.r_[np.ones(len(starts), dtype=np.int64), -np.ones(len(stops), dtype=np.int64)]
    order = np.argsort(edges, kind="stable")
    coverage = np.cumsum(change[order])
    return int(np.diff(edges[order])[coverage[:-1] > 0].sum())


def main():
    started = time.monotonic()
    cfg = json.loads((Path("/home/sgwon/MD/results/ibd/gui/S07/inputs/config.json")).read_text())
    assert cfg["prompt"]["unit"] == "ADC_sample" and not cfg["calibrations"]
    assert cfg["quality"] == dict(
        schema_version="1.0.0",
        reject_main_rail_proxy=True,
        rail_margin_adc=1.0,
        reject_gate_clipping=True,
        require_positive_main_charge=True,
        main_min_height_adc=None,
        max_main_peak_difference_ns=None,
        max_abs_asymmetry=None,
    )
    m = json.loads((ROOT / "docs/handoff/S01_artifacts/manifest.json").read_text())
    OUTPUT.mkdir(parents=True, exist_ok=False)
    reports = []
    for source, seg in zip(m["files"], m["segments"], strict=True):
        tick = time.monotonic()
        assert (
            source["file_id"] == seg["file_id"]
            and len(seg["good_intervals"]) == 1
            and not seg["stream_unknown_intervals"]
        )
        path = source["input_fingerprint"]["path"]
        with uproot.open(path) as root:
            branches = ["SyncTime_TTT", "ChannelMask", "RecordLength"] + [
                f"{b}_CH{ch}"
                for ch in range(4)
                for b in ("Charge", "ShortCharge", "PulseHeight", "Baseline", "PulseStart_T0")
            ]
            a = root["phys_tree;2"].arrays(branches, library="np")
        t = (a["SyncTime_TTT"] - a["SyncTime_TTT"][0]).astype(np.int64) * 8
        q, quality, states, tags = scalar_facts(a, cfg)
        assert not np.any(tags == 2), "DAY4 assumption of fully interpretable recorded veto changed"
        v = cfg["veto"]
        mult = cfg["multiplicity"]
        ps = quality & (q >= cfg["prompt"]["low"]) & (q < cfg["prompt"]["high"])
        ds = quality & (q >= cfg["delayed"]["low"]) & (q < cfg["delayed"]["high"])
        population = (
            quality
            & (q >= mult["main_like_window"]["low"])
            & (q < mult["main_like_window"]["high"])
        )
        observed = t[tags == 1].tolist()
        population_times = t[population].tolist()
        times = t.tolist()
        end = times[-1]
        left = max(mult["before_prompt_ns"], v["post_ns"], cfg["dt_max_ns"])
        right = max(mult["after_delayed_ns"], v["pre_ns"] + 1, cfg["dt_max_ns"])

        def vetoed(at):
            k = bisect.bisect_right(observed, at + v["pre_ns"]) - 1
            return k >= 0 and observed[k] > at - v["post_ns"]

        pending = deque()
        rows = []
        for d, td in enumerate(times):
            while pending and td - times[pending[0]] >= cfg["dt_max_ns"]:
                pending.popleft()
            for p in pending:
                tp = times[p]
                if td - tp < cfg["dt_min_ns"]:
                    continue
                ml, mr = tp - mult["before_prompt_ns"], td + mult["after_delayed_ns"]
                extra = (
                    bisect.bisect_left(population_times, mr)
                    - bisect.bisect_left(population_times, ml)
                    - int(population[p])
                    - int(population[d])
                )
                truncated = tp - left < 0 or td + right > end
                failures = [
                    td >= end,
                    not (quality[p] and quality[d]),
                    False,
                    not ps[p],
                    not ds[d],
                    False,
                    tags[p] == 1 or tags[d] == 1,
                    vetoed(tp) or vetoed(td),
                    False,
                    truncated,
                    extra > 0 or truncated,
                ]
                mask = sum(1 << k for k, fail in enumerate(failures) if fail)
                rows.append([p, d, mask, extra, 2 if truncated else 0])
            pending.append(d)
        r = np.asarray(rows, dtype=np.int64).reshape(-1, 5)
        degrees = {}
        for p, d in r[r[:, 2] == 0, :2].tolist():
            degrees[p] = degrees.get(p, 0) + 1
            degrees[d] = degrees.get(d, 0) + 1
        for row in r:
            if row[2] == 0 and (degrees[int(row[0])] > 1 or degrees[int(row[1])] > 1):
                row[2] |= 2048
        r = r[np.lexsort((r[:, 1], r[:, 0]))]
        selected = r[r[:, 2] == 0, :2]
        ids = [pair_id(seg["file_sha256"], int(p), int(d)) for p, d in selected]
        np.savez_compressed(
            OUTPUT / f"part{source['part']:02d}.npz", pairs=r, accepted_ids=np.array(ids)
        )
        counts = []
        active = list(r[:, 2])
        for bit in range(12):
            passed = [mask for mask in active if not mask & (1 << bit)]
            fail = len(active) - len(passed)
            counts.append(
                dict(
                    entered=len(active),
                    passed=len(passed),
                    rejected=fail if bit not in (8, 9) else 0,
                    unknown=fail if bit in (8, 9) else 0,
                )
            )
            active = passed
        union = union_duration(t, tags == 1, v["pre_ns"], v["post_ns"], end)
        reports.append(
            dict(
                part=source["part"],
                sha256=seg["file_sha256"],
                entries=len(t),
                generated=len(r),
                accepted=len(ids),
                tag_true=int((tags == 1).sum()),
                tag_unknown=int((tags == 2).sum()),
                main_pass=int(quality.sum()),
                main_failed_tag_true=int((~quality & (tags == 1)).sum()),
                ch2_only=int(((states[0] == 1) & (states[1] != 1)).sum()),
                ch3_only=int(((states[0] != 1) & (states[1] == 1)).sum()),
                elapsed_ns=end,
                veto_union_ns=union,
                analysis_exposure_ns=end - union,
                pair_cutflow=counts,
                accepted_id_sha256=hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest(),
                seconds=time.monotonic() - tick,
            )
        )
        print(json.dumps({k: v for k, v in reports[-1].items() if k != "pair_cutflow"}), flush=True)
    report = dict(
        status="reference_computed_comparison_pending",
        parts=reports,
        source="direct ROOT, no production features/selection/background calls",
        seconds=time.monotonic() - started,
        peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
    )
    (ROOT / "docs/validation/S07_day4_oracle.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
