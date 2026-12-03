"""Explicit per-segment carry, future halo, cutflow and resumable stage state."""

import hashlib
import json
import os
from pathlib import Path

import numpy as np

from ibd_analysis.contracts import AnalysisConfig, CutFlag, CutflowRow, Segment, content_hash
from ibd_analysis.contracts.api import PULSE_DTYPES
from ibd_analysis.timebase import contains

from .inputs import VERSION
from .pairs import CUT_ORDER, PairEvaluator
from .veto import intersect_gti, tag_codes

KEEP_COLUMNS = (
    "entry_index",
    "local_ns",
    "SyncTime_TTT",
    "signal_ch2",
    "signal_ch3",
    "qsum_adc_sample",
    "energy_value",
    "energy_status",
    "energy_calibration_index",
)


class SelectionStage:
    """A single complete Segment, consumed exactly once in contiguous entry order.

    feed -> exhaust drain -> checkpoint or next feed. No hidden process globals.
    drain yields compact PairBlocks; callers own writing/acknowledging output.
    S06 must commit output offsets and this checkpoint together.
    """

    def __init__(self, segment, config, provenance):
        self.segment, self.config = segment, config
        self.provenance = json.loads(json.dumps(provenance))
        if (
            self.provenance.get("config") != config.model_dump(mode="json")
            or self.provenance.get("segment") != segment.model_dump(mode="json")
            or self.provenance.get("selector_version") != VERSION
        ):
            raise ValueError("selection provenance/config/segment/version mismatch")
        if config.veto.mode == "recorded_pulse_or":
            raise ValueError("validated recorded_pulse_or algorithm is unavailable")
        if config.veto.mode == "legacy_inband_veto" and not provenance.get("legacy_artifact"):
            raise ValueError("legacy selection needs verified S02 artifact provenance")
        policy = provenance.get("selection_policy")
        if policy is not None:
            from .legacy import POLICY, legacy_forward_profile

            if policy != POLICY or config != legacy_forward_profile():
                raise ValueError("unsupported or mismatched compatibility policy")
        self.execution_id = content_hash(self.provenance)
        m, v = config.multiplicity, config.veto
        self.halo_ns = 2 * config.dt_max_ns + max(
            m.before_prompt_ns, m.after_delayed_ns, v.pre_ns, v.post_ns
        )
        if segment.elapsed_ns + self.halo_ns + 1 > np.iinfo(np.int64).max:
            raise ValueError("selection time plus halo exceeds int64; reduce unsupported window")
        self.next_entry = self.core_entry = segment.entry_start
        self.last_muon = self.last_t = None
        self.buffer = {}
        self.busy = False
        self.closed = False
        self.flow = np.zeros((len(CUT_ORDER), 4), dtype=np.int64)
        self.fail_counts = np.zeros(len(CUT_ORDER), dtype=np.int64)
        self.record_counts = dict(
            source=0,
            tag_true=0,
            tag_false=0,
            tag_unknown=0,
            main_pass=0,
            calibration_pass=0,
            main_failed_tag_true=0,
            ch2_only=0,
            ch3_only=0,
            stream_unknown=0,
        )
        self.raw_union = []
        self.max_buffer_records = 0
        self.pair_count = self.accepted_count = 0

    def feed(self, prepared):
        if self.busy or self.closed:
            raise ValueError("exhaust drain before feeding; completed stages cannot be reused")
        batch = prepared.features
        if prepared.execution_id != self.execution_id or batch.segment != self.segment:
            raise ValueError("stale selection dependencies or different segment")
        if batch.entry_start != self.next_entry:
            raise ValueError("source entry gap, duplicate or out-of-order chunk")
        a = batch.columns
        t, ttt = a["local_ns"], a["SyncTime_TTT"]
        if (
            np.any(ttt < self.segment.first_ttt)
            or np.any(ttt > self.segment.last_ttt)
            or np.any(ttt[1:] < ttt[:-1])
            or (self.last_t is not None and int(t[0]) < self.last_t)
            or not np.array_equal(
                t, ((ttt - np.uint64(self.segment.first_ttt)) * np.uint64(8)).astype(np.int64)
            )
            or np.any(t > self.segment.elapsed_ns)
        ):
            raise ValueError("invalid integer TTT/local time; split reset in S01")
        if batch.entry_start == self.segment.entry_start and int(t[0]) != 0:
            raise ValueError("segment first record is missing")
        if batch.entry_stop == self.segment.entry_stop and int(t[-1]) != self.segment.elapsed_ns:
            raise ValueError("segment final record is missing")
        if np.any(a["energy_calibration_index"] >= len(self.config.calibrations)):
            raise ValueError("energy calibration index is outside config")
        # Tags are generated from every row before any main/energy filtering.
        tag = tag_codes(a["signal_ch2"], a["signal_ch3"])
        last = np.maximum.accumulate(
            np.where(tag == 1, t, self.last_muon if self.last_muon is not None else -1)
        )
        since = np.where(last >= 0, t - np.maximum(last, 0), -1)
        if last[-1] >= 0:
            self.last_muon = int(last[-1])
        additions = {key: a[key] for key in (*KEEP_COLUMNS, *(k for k in PULSE_DTYPES if k in a))}
        additions.update(
            tag=tag,
            since_muon=since,
            main_pass=prepared.main_pass,
            calibration_pass=prepared.calibration_pass,
        )
        self.buffer = {
            key: np.concatenate((self.buffer[key], value)) if key in self.buffer else value.copy()
            for key, value in additions.items()
        }
        self.max_buffer_records = max(self.max_buffer_records, len(self.buffer["local_ns"]))
        c = self.record_counts
        c["source"] += len(t)
        for value, name in enumerate(("tag_false", "tag_true", "tag_unknown")):
            c[name] += int(np.count_nonzero(tag == value))
        c["main_pass"] += int(prepared.main_pass.sum())
        c["calibration_pass"] += int(prepared.calibration_pass.sum())
        c["main_failed_tag_true"] += int(np.count_nonzero(~prepared.main_pass & (tag == 1)))
        c["ch2_only"] += int(np.count_nonzero((a["signal_ch2"] == 1) & (a["signal_ch3"] != 1)))
        c["ch3_only"] += int(np.count_nonzero((a["signal_ch3"] == 1) & (a["signal_ch2"] != 1)))
        c["stream_unknown"] += int(contains(self.segment.stream_unknown_intervals, t).sum())
        if self.config.veto.pre_ns + self.config.veto.post_ns:
            for mu in t[tag == 1]:
                lo = max(0, int(mu) - self.config.veto.pre_ns)
                hi = min(self.segment.elapsed_ns, int(mu) + self.config.veto.post_ns)
                if lo >= hi:
                    continue
                if self.raw_union and lo <= self.raw_union[-1][1]:
                    self.raw_union[-1][1] = max(self.raw_union[-1][1], hi)
                else:
                    self.raw_union.append([lo, hi])
        self.next_entry, self.last_t = batch.entry_stop, int(t[-1])

    def drain(self):
        if self.busy:
            raise ValueError("drain already active")
        if self.closed or not self.buffer:
            return
        final = self.next_entry == self.segment.entry_stop
        t = self.buffer["local_ns"]
        if final:
            stop = self.next_entry
        else:
            ready = int(np.searchsorted(t, self.last_t - self.halo_ns, side="left"))
            stop = int(self.buffer["entry_index"][ready]) if ready < len(t) else self.next_entry
        if stop <= self.core_entry:
            return
        self.busy = True
        try:
            evaluator = PairEvaluator(
                self.buffer,
                self.segment,
                self.config,
                policy=self.provenance.get("selection_policy"),
            )
            for block in evaluator.blocks(self.core_entry, stop):
                self._count(block)
                # Advancing before yield defines an acknowledged block boundary.
                self.core_entry = int(self.buffer["entry_index"][block.prompt_index]) + 1
                yield block
            self.core_entry = stop
            if final:
                self.buffer = {}
                self.closed = True
            else:
                next_time = int(t[np.searchsorted(self.buffer["entry_index"], stop)])
                keep = int(np.searchsorted(t, next_time - self.halo_ns, side="left"))
                self.buffer = {key: value[keep:].copy() for key, value in self.buffer.items()}
        finally:
            self.busy = False

    def _count(self, block):
        mask = block.failed_mask
        self.pair_count += len(block)
        self.accepted_count += int(np.count_nonzero(mask == 0))
        live = np.ones(len(block), dtype=bool)
        for i, bit in enumerate(CUT_ORDER):
            failed = (mask & int(bit)) != 0
            self.fail_counts[i] += int(failed.sum())
            entered = int(live.sum())
            reject = live & failed
            unknown = (
                reject
                if bit in (CutFlag.VETO_UNKNOWN, CutFlag.CONTEXT_TRUNCATED)
                else np.zeros(len(mask), dtype=bool)
            )
            self.flow[i] += (
                entered,
                int((live & ~failed).sum()),
                int((reject & ~unknown).sum()),
                int(unknown.sum()),
            )
            live &= ~failed

    @property
    def cutflow(self):
        c = self.record_counts
        rows = [
            CutflowRow(
                stage="records.tag_state",
                population="records",
                entered=c["source"],
                passed=c["tag_false"],
                rejected=c["tag_true"],
                unknown=c["tag_unknown"],
            )
        ]
        for key in ("main_pass", "calibration_pass"):
            rows.append(
                CutflowRow(
                    stage=f"records.{key}",
                    population="records",
                    entered=c["source"],
                    passed=c[key],
                    rejected=c["source"] - c[key],
                    unknown=0,
                )
            )
        rows.extend(
            CutflowRow(
                stage=f"pairs.{bit.name.lower()}",
                population="pairs",
                **dict(
                    zip(("entered", "passed", "rejected", "unknown"), map(int, row), strict=True)
                ),
            )
            for bit, row in zip(CUT_ORDER, self.flow, strict=True)
        )
        return tuple(rows)

    def require_complete(self):
        if not self.closed or self.next_entry != self.segment.entry_stop:
            raise ValueError("selection is incomplete: missing source rows or unconsumed drain")

    @property
    def union(self):
        return [[i.start_ns, i.stop_ns] for i in intersect_gti(self.raw_union, self.segment)]

    def summary(self):
        return dict(
            selector_version=VERSION,
            execution_id=self.execution_id,
            segment_id=self.segment.segment_id,
            complete=self.closed,
            source_records=self.record_counts,
            generated_pairs=self.pair_count,
            accepted_pairs=self.accepted_count,
            halo_ns=self.halo_ns,
            max_buffer_records=self.max_buffer_records,
            cutflow=[r.model_dump(mode="json") for r in self.cutflow],
            failed_bit_counts={
                bit.name: int(v) for bit, v in zip(CUT_ORDER, self.fail_counts, strict=True)
            },
            observed_veto_intervals_ns=self.union,
            history_scope="observed_muon_tags",
            complete_muon_history="unavailable: no independent veto trigger",
            daq_live_time_s=None,
        )

    def checkpoint(self, path):
        """Atomic stage-only NPZ. Caller must couple durable output offsets (S06)."""
        if self.busy:
            raise ValueError("checkpoint requires an exhausted or closed drain")
        meta = {
            k: getattr(self, k)
            for k in (
                "provenance",
                "next_entry",
                "core_entry",
                "last_muon",
                "last_t",
                "closed",
                "record_counts",
                "raw_union",
                "max_buffer_records",
                "pair_count",
                "accepted_count",
            )
        }
        arrays = self.buffer | {"_flow": self.flow, "_fail_counts": self.fail_counts}
        meta["array_hashes"] = {k: _array_hash(v) for k, v in arrays.items()}
        meta["state_hash"] = content_hash(meta)
        path = Path(path)
        temporary = path.with_name(path.name + ".tmp")
        with temporary.open("wb") as handle:
            np.savez_compressed(handle, _meta=np.array(json.dumps(meta)), **arrays)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)

    @classmethod
    def restore(cls, path, *, expected_provenance):
        with np.load(path, allow_pickle=False) as stored:
            meta = json.loads(str(stored["_meta"].item()))
            arrays = {k: stored[k].copy() for k in stored.files if k != "_meta"}
        state_hash = meta.pop("state_hash", None)
        if state_hash != content_hash(meta):
            raise ValueError("checkpoint metadata integrity mismatch")
        if content_hash(meta["provenance"]) != content_hash(expected_provenance):
            raise ValueError("stale checkpoint feature/settings/gain/source/config dependencies")
        if {k: _array_hash(v) for k, v in arrays.items()} != meta.pop("array_hashes"):
            raise ValueError("checkpoint array integrity mismatch")
        prov = meta["provenance"]
        stage = cls(
            Segment.model_validate(prov["segment"]),
            AnalysisConfig.model_validate(prov["config"]),
            prov,
        )
        for key, value in meta.items():
            setattr(stage, key, value)
        stage.flow, stage.fail_counts = arrays.pop("_flow"), arrays.pop("_fail_counts")
        stage.buffer = arrays
        return stage


def _array_hash(value):
    return hashlib.sha256(
        str(value.dtype).encode() + str(value.shape).encode() + value.tobytes()
    ).hexdigest()


def select_batches(prepared_batches):
    """Convenience iterator. Starts and seals a distinct stage at every segment."""
    stage = None
    completed = set()
    for prepared in prepared_batches:
        if stage is None or stage.segment != prepared.features.segment:
            if stage is not None:
                stage.require_complete()
                completed.add(stage.segment.segment_id)
            if prepared.features.segment.segment_id in completed:
                raise ValueError("segment repeated")
            stage = SelectionStage(
                prepared.features.segment,
                AnalysisConfig.model_validate(prepared.provenance["config"]),
                prepared.provenance,
            )
        stage.feed(prepared)
        yield from stage.drain()
    if stage is not None:
        stage.require_complete()
