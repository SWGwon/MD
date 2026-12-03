"""Small independent exhaustive oracle: loops and direct interval predicates only.

No production search, halo, veto, multiplicity, graph, mask or ID helper is called.
The oracle consumes S02 features; S02 signal/quality correctness has separate tests.
"""

import hashlib
import json
from collections import Counter


def identity(namespace, values):
    return (
        namespace
        + hashlib.sha256(
            json.dumps(values, separators=(",", ":"), ensure_ascii=False).encode()
        ).hexdigest()
    )


def exhaustive(prepared, cfg):
    a, seg = prepared.features.columns, prepared.features.segment
    n = len(a["local_ns"])
    times = [int(x) for x in a["local_ns"]]
    tags = []
    for i in range(n):
        s2, s3 = int(a["signal_ch2"][i]), int(a["signal_ch3"][i])
        tags.append("true" if 1 in (s2, s3) else ("false" if s2 == s3 == 0 else "unknown"))
    ids = [
        identity(
            "event:v1:", ["source-event", 1, seg.file_sha256, seg.tree_name, seg.tree_cycle, int(e)]
        )
        for e in a["entry_index"]
    ]

    def covered(lo, hi):
        cursor = lo
        for g in seg.good_intervals:
            if g.start_ns <= cursor < g.stop_ns:
                cursor = g.stop_ns
            if cursor >= hi:
                return True
        return False

    def good(t):
        return any(g.start_ns <= t < g.stop_ns for g in seg.good_intervals)

    def energy(i, w):
        return a["energy_status"][i] == 0 and w.low <= a["energy_value"][i] < w.high

    def influence(i, wanted):
        return any(
            tags[k] == wanted
            and times[k] - cfg.veto.pre_ns <= times[i] < times[k] + cfg.veto.post_ns
            for k in range(n)
        )

    mult = cfg.multiplicity
    population = [
        mult.population == "all_source_records"
        or (prepared.main_pass[i] and energy(i, mult.main_like_window))
        for i in range(n)
    ]
    rows = {}
    graph = Counter()
    for p in range(n):
        for d in range(p + 1, n):
            tp, td = times[p], times[d]
            if not cfg.dt_min_ns <= td - tp < cfg.dt_max_ns:
                continue
            left = min(tp - mult.before_prompt_ns, tp - cfg.veto.post_ns)
            right = max(td + mult.after_delayed_ns, td + cfg.veto.pre_ns + 1, td + 1)
            if mult.shared_event_policy == "reject":
                left, right = min(left, tp - cfg.dt_max_ns), max(right, td + cfg.dt_max_ns)
            truncated = not covered(left, right)
            unknown = (
                tags[p] == "unknown"
                or tags[d] == "unknown"
                or influence(p, "unknown")
                or influence(d, "unknown")
                or any(
                    left < u.stop_ns and u.start_ns < right for u in seg.stream_unknown_intervals
                )
            )
            extra = sum(
                population[k]
                and tp - mult.before_prompt_ns <= times[k] < td + mult.after_delayed_ns
                for k in range(n)
                if k not in (p, d)
            )
            failures = [
                not (good(tp) and good(td)),
                not (prepared.main_pass[p] and prepared.main_pass[d]),
                not (prepared.calibration_pass[p] and prepared.calibration_pass[d]),
                not energy(p, cfg.prompt),
                not energy(d, cfg.delayed),
                False,
                tags[p] == "true" or tags[d] == "true",
                influence(p, "true") or influence(d, "true"),
                unknown,
                truncated,
                extra > mult.max_extra_events or truncated or unknown,
                False,
            ]
            mask = sum((1 << i) for i, fail in enumerate(failures) if fail)
            key = identity("pair:v1:", ["ordered-pair", 1, ids[p], ids[d]])
            rows[key] = dict(
                p=p,
                d=d,
                mask=mask,
                extra=None if unknown or truncated else extra,
                context="truncated" if truncated else ("unknown" if unknown else "complete"),
            )
            if mask == 0:
                graph[p] += 1
                graph[d] += 1
    for row in rows.values():
        row["shares"] = (
            None if row["context"] != "complete" else (graph[row["p"]] > 1 or graph[row["d"]] > 1)
        )
        if row["mask"] == 0 and row["shares"] and mult.shared_event_policy == "reject":
            row["mask"] |= 1 << 11
    return rows
