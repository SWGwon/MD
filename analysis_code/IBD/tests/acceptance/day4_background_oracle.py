"""Audit every control row against independent direct-ROOT event predicates.

Enumeration completeness follows from the independent delayed-coordinate count,
unique source pairs and valid dt. No production evaluator or geometry is called.
"""

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import uproot

from .day4_oracle import scalar_facts
from .opportunity_oracle import area, intersection

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("result", type=Path)
    parser.add_argument("--report", default="S07_background_oracle.json")
    args = parser.parse_args()
    started = time.monotonic()
    cfg = json.loads((args.result / "config.json").read_text())
    bg = json.loads((args.result / "background.json").read_text())
    manifest = json.loads((args.result / "manifest.json").read_text())
    v, m = cfg["veto"], cfg["multiplicity"]
    block_ns = bg["background_config"]["block_ns"]
    left = max(m["before_prompt_ns"], v["post_ns"], cfg["dt_max_ns"])
    right = max(m["after_delayed_ns"], v["pre_ns"] + 1, cfg["dt_max_ns"])
    reports = []
    independent_weights = []
    max_opportunity_error = 0.0
    for number, (source, seg) in enumerate(
        zip(manifest["files"], manifest["segments"], strict=True)
    ):
        assert len(seg["good_intervals"]) == 1 and not seg["stream_unknown_intervals"]
        with uproot.open(source["input_fingerprint"]["path"]) as root:
            a = root["phys_tree;2"].arrays(
                ["SyncTime_TTT", "ChannelMask", "RecordLength"]
                + [
                    f"{field}_CH{ch}"
                    for ch in range(4)
                    for field in (
                        "Charge",
                        "ShortCharge",
                        "PulseHeight",
                        "Baseline",
                        "PulseStart_T0",
                    )
                ],
                library="np",
            )
        t = (a["SyncTime_TTT"] - a["SyncTime_TTT"][0]).astype(np.int64) * 8
        q, quality, states, tags = scalar_facts(a, cfg)
        assert np.all(tags < 2)
        tag_times = t[tags == 1]

        def near(times):
            previous = np.searchsorted(tag_times, times + v["pre_ns"], side="right") - 1
            return (previous >= 0) & (tag_times[np.maximum(previous, 0)] > times - v["post_ns"])

        original_veto = near(t)
        population = (
            quality & (q >= m["main_like_window"]["low"]) & (q < m["main_like_window"]["high"])
        )
        mult_times = t[population]
        directory = args.result / f"segments/{number:03d}/background/controls"
        summary = json.loads((directory / "segment.json").read_text())
        part = {"part": source["part"], "controls": {}}
        # Independent disjoint coverage pieces for block clean-time verification.
        endpoints = np.r_[
            0,
            t[-1],
            np.maximum(0, tag_times - v["pre_ns"]),
            np.minimum(t[-1], tag_times + v["post_ns"]),
        ]
        signs = np.r_[
            0, 0, np.ones(len(tag_times), dtype=np.int64), -np.ones(len(tag_times), dtype=np.int64)
        ]
        order = np.argsort(endpoints, kind="stable")
        level = np.cumsum(signs[order])
        edges = endpoints[order]
        covered_start = edges[:-1][level[:-1] > 0]
        covered_stop = edges[1:][level[:-1] > 0]
        gap = (level[:-1] == 0) & (np.diff(edges) > 0)
        clean_intervals = np.column_stack([edges[:-1][gap], edges[1:][gap]])
        eligible = quality & (tags == 0) & ~original_veto & (t < t[-1])
        for block in summary["blocks"]:
            lo, hi = block["start_ns"], block["stop_ns"]
            union = int(
                np.maximum(0, np.minimum(hi, covered_stop) - np.maximum(lo, covered_start)).sum()
            )
            clean = (hi - lo - union) / 1e9
            assert math.isclose(block["clean_time_s"], clean, rel_tol=0, abs_tol=1e-12)
            inblock = (lo <= t) & (t < hi)
            prompt = eligible & inblock & (cfg["prompt"]["low"] <= q) & (q < cfg["prompt"]["high"])
            delayed = (
                eligible & inblock & (cfg["delayed"]["low"] <= q) & (q < cfg["delayed"]["high"])
            )
            nprompt, ndelayed, overlap = map(
                int, (prompt.sum(), delayed.sum(), (prompt & delayed).sum())
            )
            assert (
                block["prompt_singles"],
                block["delayed_singles"],
                block["overlapping_role_singles"],
            ) == (nprompt, ndelayed, overlap)
            expected_weight = (nprompt * ndelayed - overlap) / clean**2 if clean else 0
            assert block["rate_product_per_s2"] == expected_weight
            local_clean = clean_intervals[
                (clean_intervals[:, 0] < hi) & (clean_intervals[:, 1] > lo)
            ]
            prompt_ranges = intersection(local_clean, np.array([[lo + left, hi]]))
            delayed_ranges = intersection(local_clean, np.array([[lo, hi - right]]))
            source_ranges = intersection(
                local_clean, np.array([[lo + v["post_ns"], hi - v["pre_ns"] - 1]])
            )
            targets = [delayed_ranges] + [
                intersection(delayed_ranges, source_ranges - shift)
                for shift in bg["background_config"]["shifts_ns"]
            ]
            expected_q = np.array(
                [area(prompt_ranges, d, cfg["dt_min_ns"], cfg["dt_max_ns"]) for d in targets]
            )
            np.testing.assert_allclose(block["opportunity_s2"], expected_q, rtol=2e-15, atol=1e-30)
            max_opportunity_error = max(
                max_opportunity_error,
                float(np.max(np.abs(np.array(block["opportunity_s2"]) - expected_q))),
            )
            independent_weights.append(expected_weight * expected_q)
            for ch in (2, 3):
                assert block[f"ch{ch}_signal_count"] == int(((states[ch - 2] == 1) & inblock).sum())
        for name, artifact in summary["artifacts"].items():
            table = pq.read_table(directory / artifact["path"])
            arrays = {
                key: table[key].to_numpy()
                for key in table.column_names
                if table[key].null_count == 0
            }
            shift = int(name.removeprefix("shift_")) if name.startswith("shift_") else 0
            p = arrays["delayed_entry"] if name == "reverse" else arrays["prompt_entry"]
            d = arrays["prompt_entry"] if name == "reverse" else arrays["delayed_entry"]
            tp, td = t[p], t[d] - shift
            expected_count = int(
                (
                    np.searchsorted(t, t - shift - cfg["dt_min_ns"], side="right")
                    - np.searchsorted(t, t - shift - cfg["dt_max_ns"], side="right")
                ).sum()
            )
            assert len(p) == expected_count and len(np.unique(p * len(t) + d)) == len(p)
            assert np.all(p != d) and np.all(
                (cfg["dt_min_ns"] <= td - tp) & (td - tp < cfg["dt_max_ns"])
            )
            assert np.array_equal(arrays["early_ns"], tp) and np.array_equal(
                arrays["late_view_ns"], td
            )
            assert np.array_equal(arrays["view_dt_ns"], td - tp)
            role_p, role_d = arrays["prompt_entry"], arrays["delayed_entry"]
            assert np.array_equal(arrays["prompt_source_ns"], t[role_p])
            assert np.array_equal(arrays["delayed_source_ns"], t[role_d])
            assert np.array_equal(arrays["signed_source_dt_ns"], t[role_d] - t[role_p])
            base_truncated = (tp - left < 0) | (td + right > t[-1])
            ml, mr = tp - m["before_prompt_ns"], td + m["after_delayed_ns"]
            extra = np.searchsorted(mult_times, mr, side="left") - np.searchsorted(
                mult_times, ml, side="left"
            )
            extra -= population[p] & ((ml <= tp) & (tp < mr))
            extra -= population[d] & ((ml <= t[d]) & (t[d] < mr))
            failures = [
                (t[p] >= t[-1]) | (t[d] >= t[-1]),
                ~(quality[p] & quality[d]),
                np.zeros(len(p), bool),
                ~(
                    quality[role_p]
                    & (cfg["prompt"]["low"] <= q[role_p])
                    & (q[role_p] < cfg["prompt"]["high"])
                ),
                ~(
                    quality[role_d]
                    & (cfg["delayed"]["low"] <= q[role_d])
                    & (q[role_d] < cfg["delayed"]["high"])
                ),
                np.zeros(len(p), bool),
                (tags[p] == 1) | (tags[d] == 1),
                original_veto[p] | original_veto[d] | near(td),
                np.zeros(len(p), bool),
                base_truncated,
                (extra > 0) | base_truncated,
            ]
            mask = sum(f.astype(np.uint16) * (1 << i) for i, f in enumerate(failures))
            np.testing.assert_array_equal(mask, arrays["base_failed_mask"])
            np.testing.assert_array_equal(np.where(base_truncated, 2, 0), arrays["base_context"])
            live_base = np.ones(len(p), bool)
            for bit, row in enumerate(summary["summary"]["controls"][name]["base_cutflow"]):
                failed = (mask & (1 << bit)) != 0
                assert (
                    row["entered"],
                    row["rejected"],
                    row["passed"],
                    row["all_failure_count"],
                ) == (
                    int(live_base.sum()),
                    int((live_base & failed).sum()),
                    int((live_base & ~failed).sum()),
                    int(failed.sum()),
                )
                live_base &= ~failed
            membership = np.ones(len(p), bool)
            if name == "muon_tagged":
                mask &= np.uint16(4095 - 64 - 128)
                membership = (tags[p] == 1) | (tags[d] == 1)
            elif name == "post_muon":
                mask &= np.uint16(4095 - 128)
                k = np.searchsorted(tag_times, tp, side="right") - 1
                since = tp - tag_times[np.maximum(k, 0)]
                membership = (
                    (k >= 0)
                    & (bg["background_config"]["post_muon_min_ns"] <= since)
                    & (since < bg["background_config"]["post_muon_max_ns"])
                )
            np.testing.assert_array_equal(membership, arrays["control_membership"])
            block_start = (tp // block_ns) * block_ns
            block_stop = np.minimum(block_start + block_ns, t[-1])
            boundary = (
                (tp >= t[-1])
                | (t[d] >= t[-1])
                | (t[d] // block_ns != tp // block_ns)
                | (tp - left < block_start)
                | (td + right > block_stop)
                | (td < block_start)
                | (td >= block_stop)
            )
            if shift:
                boundary |= (t[d] - v["post_ns"] < block_start) | (
                    t[d] + v["pre_ns"] + 1 > block_stop
                )
            mask[boundary] |= 512
            context = np.where(base_truncated | boundary, 2, 0)
            eligible_pairs = (mask == 0) & membership
            values, freq = np.unique(
                np.r_[p[eligible_pairs], d[eligible_pairs]], return_counts=True
            )
            degree = np.zeros(len(t), np.int64)
            degree[values] = freq
            shared = (degree[p] > 1) | (degree[d] > 1)
            mask[eligible_pairs & shared] |= 2048
            np.testing.assert_array_equal(mask, arrays["failed_mask"])
            np.testing.assert_array_equal((mask == 0) & membership, arrays["accepted"])
            np.testing.assert_array_equal(context, arrays["context"])
            np.testing.assert_array_equal(boundary, arrays["boundary_rejected"])
            np.testing.assert_array_equal(extra, arrays["raw_multiplicity_extra_count"])
            assert table["multiplicity_extra_count"].to_pylist() == [
                int(x) if c == 0 else None for x, c in zip(extra, context, strict=True)
            ]
            assert table["shares_event"].to_pylist() == [
                bool(x) if c == 0 else None for x, c in zip(shared, context, strict=True)
            ]
            flow = summary["summary"]["controls"][name]["effective_cutflow"]
            live = membership.copy()
            for bit, row in enumerate(flow):
                failed = (mask & (1 << bit)) != 0
                assert (
                    row["entered"],
                    row["passed"],
                    row["rejected"],
                    row["all_failure_count"],
                ) == (
                    int(live.sum()),
                    int((live & ~failed).sum()),
                    int((live & failed).sum()),
                    int((membership & failed).sum()),
                )
                live &= ~failed
            part["controls"][name] = dict(
                rows=len(p),
                accepted=int(live.sum()),
                all_masks_context_extra_and_sources_exact=True,
            )
        reports.append(part)
        print(json.dumps(part), flush=True)
    weights = np.array(independent_weights)
    weighted = [math.fsum(weights[:, k]) for k in range(weights.shape[1])]
    alpha = weighted[0] / math.fsum(weighted[1:])
    saved = bg["backgrounds"][0]
    assert math.isclose(saved["alpha"], alpha, rel_tol=0, abs_tol=1e-14)
    excess = saved["on_count"] - alpha * saved["off_count"]
    assert math.isclose(saved["excess"], excess, rel_tol=0, abs_tol=1e-8)
    assert (
        saved["status"] == "unvalidated"
        and bg["alpha_total_uncertainty"] is None
        and bg["alpha_model_systematic_uncertainty"] is None
    )
    report = dict(
        status="pass",
        result=str(args.result),
        parts=reports,
        rows=sum(c["rows"] for p in reports for c in p["controls"].values()),
        alpha_independent=alpha,
        alpha_saved=saved["alpha"],
        excess_independent=excess,
        alpha_tolerance=1e-14,
        excess_tolerance=1e-8,
        full_opportunity_integration="independent integer prompt-time CDF integral on all blocks",
        opportunity_absolute_max_error_s2=max_opportunity_error,
        opportunity_tolerance=dict(rtol=2e-15, atol_s2=1e-30),
        seconds=time.monotonic() - started,
    )
    (ROOT / "docs/validation" / args.report).write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
