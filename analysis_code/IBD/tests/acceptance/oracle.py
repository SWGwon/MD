"""Small exhaustive reference from the written contracts, without backend imports.

Intentionally quadratic: enumerate source combinations and check literal interval
predicates. Inputs are independently assigned event facts, not production masks.
"""

import hashlib
import itertools
import json


def digest(value):
    return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def pair_id(sha, p, d, cycle=2):
    refs = ["event:v1:" + digest(["source-event", 1, sha, "phys_tree", cycle, i]) for i in (p, d)]
    return "pair:v1:" + digest(["ordered-pair", 1, *refs])


def tag(s2, s3):
    if "signal" in (s2, s3):
        return 1
    return 0 if (s2, s3) == ("no_signal", "no_signal") else 2


def reference(events, cfg, good, unknown=(), shift=0, blocks=None):
    """Return source-index keyed mask/context/extra/shared for forward or shift."""
    veto, mult = cfg["veto"], cfg["multiplicity"]
    tags = [tag(e["s2"], e["s3"]) for e in events]
    times = [e["t"] for e in events]

    def in_good(t):
        return any(left_bound <= t < r for left_bound, r in good)

    def near(t, kind):
        return any(
            tags[i] == kind and mu - veto["pre_ns"] <= t < mu + veto["post_ns"]
            for i, mu in enumerate(times)
        )

    def energy_ok(i, window):
        return events[i]["main"] and window["low"] <= events[i]["q"] < window["high"]

    def population(i):
        return mult["population"] == "all_source_records" or energy_ok(i, mult["main_like_window"])

    rows = {}
    pairs = (
        itertools.product(range(len(events)), repeat=2)
        if shift
        else itertools.combinations(range(len(events)), 2)
    )
    for p, d in pairs:
        tp, td = times[p], times[d] - shift
        if p == d or not cfg["dt_min_ns"] <= td - tp < cfg["dt_max_ns"]:
            continue
        left_margin = max(veto["post_ns"], mult["before_prompt_ns"])
        right_margin = max(veto["pre_ns"] + 1, mult["after_delayed_ns"])
        if mult["shared_event_policy"] == "reject":
            left_margin = max(left_margin, cfg["dt_max_ns"])
            right_margin = max(right_margin, cfg["dt_max_ns"])
        left_bound, r = tp - left_margin, td + right_margin
        truncated = not any(a <= left_bound and r <= b for a, b in good)
        missing = (
            tags[p] == 2
            or tags[d] == 2
            or any(near(t, 2) for t in (tp, times[d], td))
            or any(left_bound < b and a < r for a, b in unknown)
        )
        if blocks is not None:
            covered = any(
                a <= left_bound
                and r <= b
                and a <= times[d] < b
                and (
                    not shift
                    or (a <= times[d] - veto["post_ns"] and times[d] + veto["pre_ns"] + 1 <= b)
                )
                for a, b in blocks
            )
            truncated |= not covered
        context = 2 if truncated else 1 if missing else 0
        ml, mr = tp - mult["before_prompt_ns"], td + mult["after_delayed_ns"]
        extra = sum(
            population(i) and ml <= times[i] < mr for i in range(len(events)) if i not in (p, d)
        )
        # Literal contract bit positions; do not import production CutFlag values.
        failures = [
            not (in_good(tp) and in_good(times[d])),
            not (events[p]["main"] and events[d]["main"]),
            False,  # these fixtures are ADC; calibration is inapplicable
            not energy_ok(p, cfg["prompt"]),
            not energy_ok(d, cfg["delayed"]),
            False,  # enumeration already guarantees dt
            tags[p] == 1 or tags[d] == 1,
            any(near(t, 1) for t in (tp, times[d], td)),
            missing,
            truncated,
            extra > mult["max_extra_events"] or context != 0,
        ]
        # Background's block cut is applied AFTER base multiplicity; retain its
        # base-context meaning rather than invent a second multiplicity failure.
        if blocks is not None:
            base_truncated = not any(a <= left_bound and r <= b for a, b in good)
            failures[10] = extra > mult["max_extra_events"] or base_truncated or missing
        mask = sum(1 << i for i, failed in enumerate(failures) if failed)
        rows[p, d] = [mask, context, extra, False]
    eligible = [pd for pd, row in rows.items() if row[0] == 0]
    for (p, d), row in rows.items():
        shared = sum(p in pd for pd in eligible) > 1 or sum(d in pd for pd in eligible) > 1
        row[3] = shared
        if shared and row[0] == 0 and mult["shared_event_policy"] == "reject":
            row[0] |= 1 << 11
    return rows
