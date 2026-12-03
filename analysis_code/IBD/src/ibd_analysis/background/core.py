"""Observed forward/shift/reverse/muon controls using the S03 evaluator."""

from dataclasses import dataclass

import numpy as np

from ibd_analysis.contracts import BackgroundSummary, CutFlag, ExposureSummary, content_hash
from ibd_analysis.selection.pairs import CUT_ORDER, PairEvaluator
from ibd_analysis.selection.veto import tag_codes

from .diagnostics import rate_diagnostics
from .geometry import clip, duration, intervals, observed_geometry, opportunities, subtract
from .models import VERSION, BackgroundConfig
from .statistics import joint_bootstrap


@dataclass
class SegmentBackground:
    summary: dict
    exposure: ExposureSummary
    blocks: list[dict]
    tables: dict[str, dict[str, np.ndarray]]


def pair_indices(t, cfg, shift=0):
    lo = np.searchsorted(t, t + shift + cfg.dt_min_ns, side="left")
    hi = np.searchsorted(t, t + shift + cfg.dt_max_ns, side="left")
    if shift == 0:
        lo = np.maximum(lo, np.arange(len(t)) + 1)
    lengths = np.maximum(hi - lo, 0)
    p = np.repeat(np.arange(len(t)), lengths)
    d = (
        np.repeat(lo, lengths)
        + np.arange(len(p))
        - np.repeat(np.cumsum(lengths) - lengths, lengths)
    )
    keep = p != d
    return p[keep], d[keep]


def finish_graph(mask, p, d, n, cfg, *, membership=None):
    mask = mask.copy()
    valid = mask == 0
    if membership is not None:
        valid &= membership
    degree = np.bincount(np.r_[p[valid], d[valid]], minlength=n)
    shared = (degree[p] > 1) | (degree[d] > 1)
    if cfg.multiplicity.shared_event_policy == "reject":
        mask[valid & shared] |= int(CutFlag.SHARED_EVENT)
    return mask, shared


def cutflow(mask):
    alive = np.ones(len(mask), dtype=bool)
    out = []
    for bit in CUT_ORDER:
        failed = (mask & int(bit)) != 0
        out.append(
            {
                "stage": bit.name,
                "entered": int(alive.sum()),
                "rejected": int((alive & failed).sum()),
                "passed": int((alive & ~failed).sum()),
                "all_failure_count": int(failed.sum()),
            }
        )
        alive &= ~failed
    return out


def analyze_segment(records, segment, config, background=None):
    """Consume complete, provenance-verified S03 compact records for ONE segment.

    Use load_selection_records / prepared_columns for validation and provenance.
    Source arrays are not mutated. Memory is bounded by one segment plus temporal
    pairs; callers persist/release each segment before moving to the next.
    """
    bg = background or BackgroundConfig()
    if config.purpose != "exploratory" or config.veto.mode != "recorded_peak_or":
        raise ValueError("S04 v1 supports explicit exploratory recorded_peak_or inputs only")
    if min(map(abs, bg.shifts_ns)) <= config.dt_max_ns:
        raise ValueError("shifts must lie outside the forward coincidence window")
    a = dict(records)
    t = a["local_ns"]
    n = len(t)
    if (
        n != segment.entry_stop - segment.entry_start
        or n == 0
        or t.dtype != np.dtype("int64")
        or t[0] != 0
        or t[-1] != segment.elapsed_ns
        or np.any(np.diff(t) < 0)
        or not np.array_equal(a["entry_index"], np.arange(segment.entry_start, segment.entry_stop))
    ):
        raise ValueError("complete ordered source segment required")
    if not np.array_equal(
        t, ((a["SyncTime_TTT"] - np.uint64(segment.first_ttt)) * np.uint64(8)).astype(np.int64)
    ):
        raise ValueError("TTT and local time mismatch")
    if segment.elapsed_ns + bg.block_ns + max(map(abs, bg.shifts_ns)) > 2**63 - 1:
        raise ValueError("unsupported int64 time range")
    a["tag"] = tag_codes(a["signal_ch2"], a["signal_ch3"])
    ev = PairEvaluator(a, segment, config)
    good, clean, exposure = observed_geometry(ev)
    # Explicit stream damage is a hard context boundary in every control.
    covered = subtract(good, intervals(segment.stream_unknown_intervals))
    blocks = []
    for start, stop in covered:
        for lo in range(int(start), int(stop), bg.block_ns):
            hi = min(lo + bg.block_ns, int(stop))
            blocks.append({"segment_id": segment.segment_id, "start_ns": lo, "stop_ns": hi})
    starts = np.array([b["start_ns"] for b in blocks], dtype=np.int64)
    stops = np.array([b["stop_ns"] for b in blocks], dtype=np.int64)
    block_id = np.searchsorted(starts, t, side="right") - 1
    if len(blocks):
        block_id[(block_id < 0) | (t >= stops[np.maximum(block_id, 0)])] = -1
    # S03 energy, calibration, QC, original observed veto and tag decisions reused.
    eligible = (
        ev.good
        & a["main_pass"]
        & a["calibration_pass"]
        & (a["tag"] == 0)
        & ~ev.veto
        & ~ev.veto_unknown
        & (block_id >= 0)
    )
    tables, diagnostics = {}, {}
    all_counts = np.zeros((len(blocks), 1 + len(bg.shifts_ns)), dtype=np.int64)
    full_forward = None
    left, right = ev.context_margins()

    def evaluate(name, evaluator, shift=0, mode="ordinary"):
        nonlocal full_forward
        p, d = pair_indices(t, config, shift)
        moved = t[d] - shift
        _, base_mask, context, extra = evaluator.evaluate_indices(
            p, d, delayed_ns=moved if shift else None
        )
        if mode == "reverse":
            # The evaluator's chronological roles are exchanged in reverse.
            # Failure labels must follow the prompt/delayed source fields saved below.
            for pbit, dbit in (
                (CutFlag.PROMPT_RANGE, CutFlag.DELAYED_RANGE),
                (CutFlag.PROMPT_PSD, CutFlag.DELAYED_PSD),
            ):
                prompt_failed = (base_mask & int(pbit)) != 0
                delayed_failed = (base_mask & int(dbit)) != 0
                base_mask &= np.uint16(65535 ^ int(pbit | dbit))
                base_mask[prompt_failed] |= int(dbit)
                base_mask[delayed_failed] |= int(pbit)
        raw_mask, _ = finish_graph(base_mask, p, d, n, config)
        if name == "forward":
            full_forward = int((raw_mask == 0).sum())
        effective = base_mask.copy()
        if mode == "muon_tagged":
            effective &= np.uint16(
                65535 ^ int(CutFlag.SAME_RECORD_TAG | CutFlag.OBSERVED_VETO_WINDOW)
            )
            membership = (a["tag"][p] == 1) | (a["tag"][d] == 1)
        elif mode == "post_muon":
            effective &= np.uint16(65535 ^ int(CutFlag.OBSERVED_VETO_WINDOW))
            tags = t[a["tag"] == 1]
            idx = np.searchsorted(tags, t[p], side="right") - 1
            since = t[p] - tags[np.maximum(idx, 0)] if len(tags) else np.zeros(len(p))
            membership = (idx >= 0) & (since >= bg.post_muon_min_ns) & (since < bg.post_muon_max_ns)
        else:
            membership = np.ones(len(p), dtype=bool)
        bid = block_id[p]
        boundary = np.ones(len(p), dtype=bool)
        if len(blocks):
            safe = np.maximum(bid, 0)
            # Source and target delayed, full mapped pair context, same GTI/block.
            boundary = (
                (bid < 0)
                | (block_id[d] != bid)
                | (t[p] - left < starts[safe])
                | (moved + right > stops[safe])
                | (moved < starts[safe])
                | (moved >= stops[safe])
            )
            if shift:
                boundary |= (t[d] - config.veto.post_ns < starts[safe]) | (
                    t[d] + config.veto.pre_ns + 1 > stops[safe]
                )
        # Diagnostic membership is separate from S03 cuts; exclude before graph.
        effective[boundary] |= int(CutFlag.CONTEXT_TRUNCATED)
        final, shared = finish_graph(effective, p, d, n, config, membership=membership)
        accepted = (final == 0) & membership
        diagnostic_before_mult = (
            effective & np.uint16(65535 ^ int(CutFlag.MULTIPLICITY | CutFlag.SHARED_EVENT))
        ) == 0
        diagnostic_before_mult &= membership
        count = int(accepted.sum())
        role_p, role_d = (d, p) if mode == "reverse" else (p, d)
        tables[name] = {
            "prompt_entry": a["entry_index"][role_p],
            "delayed_entry": a["entry_index"][role_d],
            "prompt_source_ns": t[role_p],
            "delayed_source_ns": t[role_d],
            "early_ns": t[p],
            "late_view_ns": moved,
            "signed_source_dt_ns": t[role_d] - t[role_p],
            "view_dt_ns": moved - t[p],
            "base_failed_mask": base_mask,
            "failed_mask": final,
            "base_context": context,
            "context": np.where(boundary, 2, context).astype(np.uint8),
            "multiplicity_extra_count": extra,
            "shares_event": shared,
            "block_index": bid,
            "boundary_rejected": boundary,
            "control_membership": membership,
            "accepted": accepted,
        }
        used, multiplicities = np.unique(np.r_[p[accepted], d[accepted]], return_counts=True)
        diagnostics[name] = {
            "count": count,
            "generated_pairs": len(p),
            "shift_ns": shift,
            "before_multiplicity_shared_count": int(diagnostic_before_mult.sum()),
            "empirical_multiplicity_shared_fraction": count / int(diagnostic_before_mult.sum())
            if diagnostic_before_mult.any()
            else None,
            "acceptance_interpretation": "descriptive fraction; not an efficiency correction",
            "boundary_rejected_pairs": int(boundary.sum()),
            "membership_pairs": int(membership.sum()),
            "unique_selected_events": len(used),
            "reused_events_within_control": int((multiplicities > 1).sum()),
            "base_cutflow": cutflow(base_mask),
            "effective_cutflow": cutflow(final[membership]),
        }
        block_counts = np.bincount(bid[accepted], minlength=len(blocks))
        return block_counts, np.r_[p[accepted], d[accepted]]

    all_counts[:, 0], used_forward = evaluate("forward", ev)
    used_shift = []
    for k, shift in enumerate(bg.shifts_ns):
        all_counts[:, k + 1], used = evaluate(f"shift_{shift}", ev, shift)
        used_shift.append(np.unique(used))
    rev_cfg = config.validated_replace(prompt=config.delayed, delayed=config.prompt)
    reverse_records = dict(a)
    if config.psd_enabled:
        reverse_records["prompt_psd_pass"] = a["delayed_psd_pass"]
        reverse_records["delayed_psd_pass"] = a["prompt_psd_pass"]
    diagnostic_counts = {}
    diagnostic_counts["reverse"], _ = evaluate(
        "reverse", PairEvaluator(reverse_records, segment, rev_cfg), mode="reverse"
    )
    diagnostic_counts["muon_tagged"], _ = evaluate("muon_tagged", ev, mode="muon_tagged")
    diagnostic_counts["post_muon"], _ = evaluate("post_muon", ev, mode="post_muon")
    for i, block in enumerate(blocks):
        lo, hi = block["start_ns"], block["stop_ns"]
        obs = clip(clean, lo, hi)
        length = duration(obs)
        inblock = eligible & (block_id == i)
        nprompt = int((inblock & ev.prompt_ok).sum())
        ndelayed = int((inblock & ev.delayed_ok).sum())
        q = opportunities(clean, lo, hi, ev, bg.shifts_ns)
        overlap = int((inblock & ev.prompt_ok & ev.delayed_ok).sum())
        # Factorial product excludes using a source as both singles in the rate fit.
        weight = (nprompt * ndelayed - overlap) / length**2 if length else 0.0
        block.update(
            counts=all_counts[i].tolist(),
            diagnostic_counts={k: int(v[i]) for k, v in diagnostic_counts.items()},
            overlapping_role_singles=overlap,
            rate_product_per_s2=weight,
            opportunity_s2=q.tolist(),
            rate_weighted_opportunities=(weight * q).tolist(),
            clean_time_s=length,
            prompt_singles=nprompt,
            delayed_singles=ndelayed,
            record_count=int((block_id == i).sum()),
            tag_count=int(((block_id == i) & (a["tag"] == 1)).sum()),
            ch2_signal_count=int(((block_id == i) & (a["signal_ch2"] == 1)).sum()),
            ch3_signal_count=int(((block_id == i) & (a["signal_ch3"] == 1)).sum()),
            main_failed_count=int(((block_id == i) & ~a["main_pass"]).sum()),
        )
    reuse = [[int(np.intersect1d(x, y).size) for y in used_shift] for x in used_shift]
    return SegmentBackground(
        summary={
            "version": VERSION,
            "segment_id": segment.segment_id,
            "full_s03_forward_count": full_forward,
            "matched_forward_count": diagnostics["forward"]["count"],
            "controls": diagnostics,
            "shift_order_ns": list(bg.shifts_ns),
            "shared_unique_events_between_shifts": reuse,
            "forward_shared_events_with_shifts": [
                int(np.intersect1d(used_forward, x).size) for x in used_shift
            ],
            "reactor_state": "unknown",
            "source_records": n,
        },
        exposure=exposure,
        blocks=blocks,
        tables=tables,
    )


def summarize(segments, config, background, *, provenance):
    """Common summaries plus S04 sidecar; no complete AnalysisResult/GUI job ownership."""
    if not segments:
        raise ValueError("at least one complete segment is required")
    ids = [s.summary["segment_id"] for s in segments]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate segment in aggregate")
    blocks = [b for s in segments for b in s.blocks]
    counts = (
        np.sum([b["counts"] for b in blocks], axis=0)
        if blocks
        else np.zeros(1 + len(background.shifts_ns), dtype=int)
    )
    weighted = (
        np.sum([b["rate_weighted_opportunities"] for b in blocks], axis=0)
        if blocks
        else (np.zeros(1 + len(background.shifts_ns)))
    )
    geometric = (
        np.sum([b["opportunity_s2"] for b in blocks], axis=0)
        if blocks
        else (np.zeros(1 + len(background.shifts_ns)))
    )
    alpha = float(weighted[0] / weighted[1:].sum()) if weighted[1:].sum() else None
    uncertainty = joint_bootstrap(
        blocks, replicates=background.bootstrap_replicates, seed=background.seed
    )
    reasons = [
        "within-block singles stationarity and source/target recording acceptance unverified",
        "source-veto conditioning and correlated singles may bias accidental model",
        "continuous opportunity omits unmeasured trigger/busy and short-dt acceptance",
    ]
    if config.final_selection == "isolated" or config.multiplicity.shared_event_policy == "reject":
        reasons.append("isolated on/off multiplicity and shared-event acceptance ratio unvalidated")
    else:
        reasons.append("finite multiplicity selection acceptance, if active, is not corrected")
    f, c = int(counts[0]), int(counts[1:].sum())
    cov = uncertainty.get("covariance")
    summaries = [
        BackgroundSummary(
            control="off_time",
            status="unvalidated",
            on_count=f,
            off_count=c,
            alpha=alpha,
            alpha_definition=(
                "sum_b r_prompt,b*r_delayed,b*Q_forward,b / "
                "sum_b r_prompt,b*r_delayed,b*sum_shift Q_shift,b; "
                "Q integrates source/target GTI, block, context, observed veto geometry"
            ),
            excess=f - alpha * c if alpha is not None else None,
            variance=uncertainty.get("variance"),
            uncertainty_method=uncertainty.get("method", uncertainty.get("reason")),
            shared_event_covariance=cov[0][1] if cov is not None else None,
            acceptance_evidence=tuple(reasons),
        )
    ]
    for name in ("reverse", "muon_tagged", "post_muon"):
        count = sum(s.summary["controls"][name]["count"] for s in segments)
        summaries.append(
            BackgroundSummary(
                control=name,
                status="unvalidated",
                on_count=f,
                off_count=count,
                alpha_definition="diagnostic correlated control; no justified subtraction alpha",
                uncertainty_method=(
                    "no subtraction variance; joint per-block off-time uncertainty only"
                ),
                acceptance_evidence=(
                    "Same S03 evaluator; explicit role/veto relaxation in S04 sidecar",
                ),
            )
        )
    exposure = ExposureSummary(
        segment_ids=tuple(ids),
        **{
            key: sum(getattr(s.exposure, key) for s in segments)
            for key in (
                "elapsed_observed_s",
                "good_time_s",
                "observed_veto_excluded_s",
                "analysis_exposure_s",
            )
        },
        analysis_exposure_definition=segments[0].exposure.analysis_exposure_definition,
        pair_acceptance=segments[0].exposure.pair_acceptance,
    )
    result = {
        "background_version": VERSION,
        "complete": True,
        "result_label": "accidental-subtracted correlated excess (unvalidated)",
        "reactor_state": "unknown",
        "config": config.model_dump(mode="json"),
        "background_config": background.model_dump(mode="json"),
        "provenance": provenance,
        "config_hash": config.fingerprint(),
        "background_config_hash": background.fingerprint(),
        "segments": [s.summary for s in segments],
        "blocks": blocks,
        "exposure": exposure.model_dump(mode="json"),
        "backgrounds": [s.model_dump(mode="json") for s in summaries],
        "alpha_uncertainty": uncertainty.get("alpha_uncertainty"),
        "alpha_total_uncertainty": None,
        "alpha_model_systematic_uncertainty": None,
        "stability_diagnostics": rate_diagnostics(blocks),
        "alpha_uncertainty_scope": "joint block statistical variability; model systematics unknown",
        "geometric_alpha": float(geometric[0] / geometric[1:].sum())
        if geometric[1:].sum()
        else None,
        "opportunity_order": ["forward"] + [f"shift_{s}" for s in background.shifts_ns],
        "opportunity_s2": geometric.tolist(),
        "geometric_acceptance_denominator_s2": exposure.good_time_s
        * (config.dt_max_ns - config.dt_min_ns)
        / 1e9,
        "geometric_forward_fraction": float(
            geometric[0] / (exposure.good_time_s * (config.dt_max_ns - config.dt_min_ns) / 1e9)
        )
        if exposure.good_time_s
        else None,
        "control_exposure_definitions": {
            "off_time": "Q(s²) includes observed veto at source and shifted endpoints",
            "reverse": "same geometric opportunity as forward; energy roles swapped",
            "muon_tagged": "GTI/block/context plus tag membership; time denominator unknown",
            "post_muon": "GTI/block/context plus post-tag membership; efficiency unknown",
        },
        "rate_weighted_opportunities": weighted.tolist(),
        "rate_product_definition": "(N_prompt*N_delayed-N_overlap)/clean_time_s² per block",
        "shift_normalizations": [
            dict(
                shift_ns=shift,
                on_count=f,
                off_count=int(counts[i + 1]),
                alpha=float(weighted[0] / weighted[i + 1]) if weighted[i + 1] else None,
                opportunity_s2=float(geometric[i + 1]),
                **uncertainty.get("per_shift", [{}] * len(background.shifts_ns))[i],
            )
            for i, shift in enumerate(background.shifts_ns)
        ],
        "uncertainty": uncertainty,
        "unvalidated_reasons": reasons,
    }
    result["execution_id"] = content_hash(
        {
            "version": VERSION,
            "config": result["config"],
            "background": result["background_config"],
            "provenance": provenance,
        }
    )
    return result
