"""Bounded ordered-pair search and simultaneous shared-event evaluation."""

from dataclasses import dataclass

import numpy as np

from ibd_analysis.contracts import (
    AnalysisConfig,
    CandidatePair,
    CutFlag,
    MeasuredEnergy,
    Segment,
    SourceEventRef,
    candidate_pair_id,
)
from ibd_analysis.timebase import contains, normalize_intervals

from .veto import CONTEXT_NAMES, TAG_NAMES, window_membership

ALL_CUTS = (1 << 12) - 1
CUT_ORDER = tuple(CutFlag)


@dataclass(frozen=True)
class PairBlock:
    """One prompt's ordered temporal pairs. No K-sized matrix/list is materialized."""

    segment: Segment
    config: AnalysisConfig
    records: dict
    prompt_index: int
    delayed_indices: np.ndarray
    failed_mask: np.ndarray
    context: np.ndarray
    multiplicity_extra_count: np.ndarray
    shares_event: np.ndarray

    def __len__(self):
        return len(self.delayed_indices)

    def iter_candidates(self):
        a, seg, cfg = self.records, self.segment, self.config
        p = self.prompt_index
        refs = {}
        energies = {}

        def ref(i):
            if i not in refs:
                refs[i] = SourceEventRef.create(
                    seg.file_sha256,
                    seg.tree_cycle,
                    int(a["entry_index"][i]),
                    tree_name=seg.tree_name,
                )
            return refs[i]

        def finite(v):
            return float(v) if np.isfinite(v) else None

        def energy(i):
            if i not in energies:
                status = ("valid", "invalid", "unavailable", "uncalibrated")[
                    int(a["energy_status"][i])
                ]
                index = int(a["energy_calibration_index"][i])
                energies[i] = MeasuredEnergy(
                    value=finite(a["energy_value"][i])
                    if status not in ("unavailable", "uncalibrated")
                    else None,
                    unit=cfg.prompt.unit,
                    status=status,
                    calibration_id=cfg.calibrations[index].calibration_id if index >= 0 else None,
                    reason=None if status == "valid" else "S02 main quality or calibration invalid",
                )
            return energies[i]

        for k, j in enumerate(self.delayed_indices):
            d = int(j)
            fail = int(self.failed_mask[k])
            yield CandidatePair(
                pair_id=candidate_pair_id(ref(p).source_id, ref(d).source_id),
                segment_id=seg.segment_id,
                prompt=ref(p),
                delayed=ref(d),
                prompt_local_ns=int(a["local_ns"][p]),
                delayed_local_ns=int(a["local_ns"][d]),
                dt_ns=int(a["local_ns"][d]) - int(a["local_ns"][p]),
                prompt_qsum_adc_sample=finite(a["qsum_adc_sample"][p]),
                delayed_qsum_adc_sample=finite(a["qsum_adc_sample"][d]),
                prompt_energy=energy(p),
                delayed_energy=energy(d),
                prompt_tag=TAG_NAMES[int(a["tag"][p])],
                delayed_tag=TAG_NAMES[int(a["tag"][d])],
                prompt_since_observed_muon_ns=int(a["since_muon"][p])
                if a["since_muon"][p] >= 0
                else None,
                delayed_since_observed_muon_ns=int(a["since_muon"][d])
                if a["since_muon"][d] >= 0
                else None,
                context=CONTEXT_NAMES[int(self.context[k])],
                multiplicity_extra_count=int(self.multiplicity_extra_count[k])
                if self.context[k] == 0
                else None,
                shares_event=bool(self.shares_event[k]) if self.context[k] == 0 else None,
                evaluated_mask=(1 << 14) - 1 if cfg.psd_enabled else ALL_CUTS,
                failed_mask=fail,
                selection_state="rejected" if fail else "accepted",
                config_hash=cfg.fingerprint(),
            )


class PairEvaluator:
    def __init__(self, records, segment, config, *, policy=None):
        self.policy = policy
        self.a, self.segment, self.config = records, segment, config
        self.t = records["local_ns"]
        self.n = len(self.t)
        a, t, cfg = records, self.t, config
        self.good = contains(segment.good_intervals, t)
        gti = normalize_intervals(segment.good_intervals)
        self.starts = np.array([v.start_ns for v in gti], dtype=np.int64)
        self.stops = np.array([v.stop_ns for v in gti], dtype=np.int64)
        self.unknown_starts = np.array(
            [v.start_ns for v in segment.stream_unknown_intervals], dtype=np.int64
        )
        self.unknown_stops = np.array(
            [v.stop_ns for v in segment.stream_unknown_intervals], dtype=np.int64
        )
        self.veto = window_membership(t, t[a["tag"] == 1], cfg.veto.pre_ns, cfg.veto.post_ns)
        self.veto_unknown = (a["tag"] == 2) | window_membership(
            t, t[a["tag"] == 2], cfg.veto.pre_ns, cfg.veto.post_ns
        )
        self.energy_valid = a["energy_status"] == 0
        self.prompt_range_ok = (
            self.energy_valid
            & (a["energy_value"] >= cfg.prompt.low)
            & (a["energy_value"] < cfg.prompt.high)
        )
        self.delayed_range_ok = (
            self.energy_valid
            & (a["energy_value"] >= cfg.delayed.low)
            & (a["energy_value"] < cfg.delayed.high)
        )
        self.prompt_psd_ok = np.ones(self.n, bool)
        self.delayed_psd_ok = np.ones(self.n, bool)
        if cfg.psd_enabled:
            # Missing PSD columns must fail closed; scalar alias is never a fallback.
            self.prompt_psd_ok = a["prompt_psd_pass"]
            self.delayed_psd_ok = a["delayed_psd_pass"]
        self.prompt_ok = self.prompt_range_ok & self.prompt_psd_ok
        self.delayed_ok = self.delayed_range_ok & self.delayed_psd_ok
        mult = cfg.multiplicity
        self.population = np.ones(self.n, dtype=bool)
        if mult.population == "main_like":
            window = mult.main_like_window
            self.population = (
                a["main_pass"]
                & self.energy_valid
                & (a["energy_value"] >= window.low)
                & (a["energy_value"] < window.high)
            )
        self.prefix = np.r_[np.int64(0), np.cumsum(self.population, dtype=np.int64)]
        self.lo = np.maximum(
            np.arange(self.n) + 1, np.searchsorted(t, t + cfg.dt_min_ns, side="left")
        )
        self.hi = np.searchsorted(t, t + cfg.dt_max_ns, side="left")
        self.active = np.flatnonzero(self.hi > self.lo)

    def evaluate(self, p):
        return self.evaluate_indices(p, np.arange(self.lo[p], self.hi[p]))

    def context_margins(self):
        """Public S03 context geometry, also used for S04 opportunity integration."""
        m, v, cfg = self.config.multiplicity, self.config.veto, self.config
        left = max(m.before_prompt_ns, v.post_ns)
        right = max(m.after_delayed_ns, v.pre_ns + 1)
        if m.shared_event_policy == "reject":
            left, right = max(left, cfg.dt_max_ns), max(right, cfg.dt_max_ns)
        return left, right

    def evaluate_indices(self, p, d, *, delayed_ns=None):
        """Evaluate supplied source indices using the SAME forward cut definitions.

        S04 may displace the delayed coordinate; source QC/range/tag and original
        veto/unknown survive. The original delayed is removed from the local
        multiplicity population, then its displaced copy is a pair member (not
        an extra). Other source records/history remain at their recorded times.
        Caller owns ordered dt enumeration, same-GTI shift coverage, and the
        simultaneous pre-shared graph. This method does not emit CandidatePair.
        """
        cfg, a, t = self.config, self.a, self.t
        p, d = np.broadcast_arrays(np.asarray(p), np.asarray(d))
        tp, td = t[p], t[d] if delayed_ns is None else np.asarray(delayed_ns)
        mult, veto = cfg.multiplicity, cfg.veto
        left = np.minimum(tp - mult.before_prompt_ns, tp - veto.post_ns)
        # A tag exactly at td+pre vetoes td (the veto interval starts inclusively).
        # Its observation must therefore fit inside the half-open context as well.
        right = td + max(mult.after_delayed_ns, veto.pre_ns + 1)
        if mult.shared_event_policy == "reject":
            left = np.minimum(left, tp - cfg.dt_max_ns)
            right = np.maximum(right, td + cfg.dt_max_ns)
        if self.policy == "legacy_forward_20260909":
            left = np.minimum(left, tp - 11_000_000)
            right = np.maximum(right, tp + 11_000_000)
        truncated = np.ones(len(d), dtype=bool)
        if len(self.starts):
            gi = np.searchsorted(self.starts, left, side="right") - 1
            truncated = (gi < 0) | (right > self.stops[np.maximum(gi, 0)])
        unknown = self.veto_unknown[p] | self.veto_unknown[d]
        endpoint_veto = self.veto[p] | self.veto[d]
        if delayed_ns is not None:
            endpoint_veto |= window_membership(td, t[a["tag"] == 1], veto.pre_ns, veto.post_ns)
            unknown |= window_membership(td, t[a["tag"] == 2], veto.pre_ns, veto.post_ns)
        if len(self.unknown_starts):
            # [left,right) overlaps any explicit stream damage interval.
            first = np.searchsorted(self.unknown_stops, left, side="right")
            unknown |= (first < len(self.unknown_starts)) & (
                self.unknown_starts[np.minimum(first, len(self.unknown_starts) - 1)] < right
            )
        context = np.where(truncated, 2, np.where(unknown, 1, 0)).astype(np.uint8)
        ml, mr = tp - mult.before_prompt_ns, td + mult.after_delayed_ns
        extra = (
            self.prefix[np.searchsorted(t, mr, side="left")]
            - self.prefix[np.searchsorted(t, ml, side="left")]
        )
        # Subtract a pair member only if it actually belongs to this half-open window.
        extra -= self.population[p] & (tp >= ml) & (tp < mr)
        extra -= self.population[d] & (t[d] >= ml) & (t[d] < mr)
        mask = np.zeros(len(d), dtype=np.uint16)
        failures = {
            CutFlag.INPUT_TIME: ~(self.good[p] & self.good[d]),
            CutFlag.MAIN_QUALITY: ~(a["main_pass"][p] & a["main_pass"][d]),
            CutFlag.CALIBRATION: ~(a["calibration_pass"][p] & a["calibration_pass"][d]),
            CutFlag.PROMPT_RANGE: ~self.prompt_range_ok[p],
            CutFlag.DELAYED_RANGE: ~self.delayed_range_ok[d],
            CutFlag.PROMPT_PSD: ~self.prompt_psd_ok[p],
            CutFlag.DELAYED_PSD: ~self.delayed_psd_ok[d],
            CutFlag.SAME_RECORD_TAG: (a["tag"][p] == 1) | (a["tag"][d] == 1),
            CutFlag.OBSERVED_VETO_WINDOW: endpoint_veto,
            CutFlag.VETO_UNKNOWN: unknown,
            CutFlag.CONTEXT_TRUNCATED: truncated,
            CutFlag.MULTIPLICITY: (extra > mult.max_extra_events) | (context != 0),
        }
        for bit, failure in failures.items():
            mask |= np.where(failure, int(bit), 0).astype(np.uint16)
        return d, mask, context, extra

    def blocks(self, core_start, core_stop):
        # Graph consists of pairs that pass all cuts preceding SHARED_EVENT.
        degree = np.zeros(self.n, dtype=np.int64)
        for p in self.active:
            d, mask, _, _ = self.evaluate(p)
            eligible = d[mask == 0]
            degree[p] += len(eligible)
            degree[eligible] += 1
        entries = self.a["entry_index"]
        owned = self.active[
            (entries[self.active] >= core_start) & (entries[self.active] < core_stop)
        ]
        for p in owned:
            d, mask, context, extra = self.evaluate(p)
            shared = (degree[p] > 1) | (degree[d] > 1)
            # Only graph members have a shared-event rejection; diagnostic status for
            # earlier failures is still available without poisoning the graph.
            if self.config.multiplicity.shared_event_policy == "reject":
                mask |= np.where(shared & (mask == 0), int(CutFlag.SHARED_EVENT), 0).astype(
                    np.uint16
                )
            yield PairBlock(
                self.segment, self.config, self.a, int(p), d, mask, context, extra, shared
            )
