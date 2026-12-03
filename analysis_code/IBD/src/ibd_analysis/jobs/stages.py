"""Backend adapters. Every cut and control delegates to S02/S03/S04."""

from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ibd_analysis.background import analyze_segment
from ibd_analysis.background.artifacts import (
    COLUMNS,
    load_selection_records,
    prepared_columns,
    write_segment,
)
from ibd_analysis.background.core import cutflow, finish_graph, pair_indices
from ibd_analysis.contracts import CutFlag, CutflowRow
from ibd_analysis.contracts.api import PULSE_DTYPES
from ibd_analysis.io.cache import atomic_json
from ibd_analysis.selection import prepare_batch
from ibd_analysis.selection.artifacts import PAIR_SCHEMA
from ibd_analysis.selection.pairs import PairBlock, PairEvaluator
from ibd_analysis.selection.veto import tag_codes

from .storage import checked_file, inspect, read_json, seal, transaction


def _import_s04(spec, source, segment, provenance):
    if spec.reuse_s04 is None:
        return None
    path = Path(spec.reuse_s04) / f"part{source.part:02d}" / "segment.json"
    if not path.exists():
        return None
    saved = read_json(path)
    if saved["selection_provenance"] != provenance:
        return None  # Different settings are a cache miss, never implicit substitution.
    evidence = saved["input_evidence"]
    if "records_path" in evidence:
        checked_file(evidence["records_path"], evidence["records_sha256"])
        table = pq.read_table(evidence["records_path"], columns=list(COLUMNS), use_threads=False)
        records = {
            k: table[k].to_numpy()
            for k in (*COLUMNS, *(k for k in PULSE_DTYPES if k in table.column_names))
        }
    elif "directory" in evidence:
        records, prov, _ = load_selection_records(
            evidence["directory"],
            source=source,
            segment=segment,
            config=spec.config,
        )
        if prov != provenance:
            raise ValueError("S03 import feature/acquisition/gain dependency mismatch")
    else:
        raise ValueError("S04 input evidence is missing its records reference")
    return records, {"kind": "verified_S04_input_reuse", "report": str(path), **evidence}


def features_stage(spec, source, segment, builder, provenance, target, key, reader, check, emit):
    if target.exists():
        index = inspect(target, key)
        emit("features", message=f"part {source.part}: verified feature cache")
        return index
    with transaction(target) as temp:
        imported = _import_s04(spec, source, segment, provenance)
        if imported is not None:
            records, evidence = imported
            pq.write_table(pa.table(records), temp / "records.parquet", compression="zstd")
            check()
        else:
            evidence = {
                "kind": "S01_reader_S02_prepare_batch",
                "source_sha256": segment.file_sha256,
            }
            writer = None
            if spec.config.waveform is not None:
                builder.waveform_loader = lambda entries: reader.read_waveforms(source, entries)
            stream = reader.iter_batches(
                spec.manifest,
                segment_ids=[segment.segment_id],
                chunk_entries=min(spec.chunk_entries, 4096)
                if spec.config.waveform
                else spec.chunk_entries,
            )
            try:
                for batch in stream:
                    check()
                    prepared = prepare_batch(batch, spec.config, builder, source=source)
                    if prepared.provenance != provenance:
                        raise ValueError(
                            "feature builder returned different execution dependencies"
                        )
                    table = pa.table(prepared_columns(prepared))
                    if writer is None:
                        writer = pq.ParquetWriter(
                            temp / "records.parquet", table.schema, compression="zstd"
                        )
                    writer.write_table(table)
                    emit(
                        "features",
                        message=f"part {source.part}: {batch.entry_stop}/{segment.entry_stop}",
                    )
            finally:
                stream.close()
                if writer is not None:
                    writer.close()
        return seal(temp, key=key, metadata={"evidence": evidence, "provenance": provenance})


def read_records(path, segment):
    table = pq.read_table(path, use_threads=False)
    records = {
        k: table[k].to_numpy()
        for k in (*COLUMNS, *(k for k in PULSE_DTYPES if k in table.column_names))
    }
    # S04 validates integer TTT/ordered entries/endpoints before background; fail early too.
    if len(table) != segment.entry_stop - segment.entry_start:
        raise ValueError("incomplete feature records")
    if not np.array_equal(
        records["entry_index"], np.arange(segment.entry_start, segment.entry_stop)
    ):
        raise ValueError("feature source entries changed")
    t = records["local_ns"]
    if t[0] != 0 or t[-1] != segment.elapsed_ns or np.any(np.diff(t) < 0):
        raise ValueError("feature time bounds/order mismatch")
    expected = ((records["SyncTime_TTT"] - np.uint64(segment.first_ttt)) * np.uint64(8)).astype(
        np.int64
    )
    if not np.array_equal(t, expected):
        raise ValueError("feature TTT mismatch")
    return records


def selection_stage(spec, segment, records, provenance, target, key, check):
    if target.exists():
        return inspect(target, key)
    a = dict(records)
    a["tag"] = tag_codes(a["signal_ch2"], a["signal_ch3"])
    t = a["local_ns"]
    last = np.maximum.accumulate(np.where(a["tag"] == 1, t, -1))
    a["since_muon"] = np.where(last >= 0, t - np.maximum(last, 0), -1)
    evaluator = PairEvaluator(a, segment, spec.config)
    p, d = pair_indices(t, spec.config)
    _, mask, context, extra = evaluator.evaluate_indices(p, d)
    mask, shared = finish_graph(mask, p, d, len(t), spec.config)
    check()
    flow = []
    for name, passed, rejected, unknown in (
        ("tag_state", (a["tag"] == 0).sum(), (a["tag"] == 1).sum(), (a["tag"] == 2).sum()),
        ("main_pass", a["main_pass"].sum(), (~a["main_pass"]).sum(), 0),
        ("calibration_pass", a["calibration_pass"].sum(), (~a["calibration_pass"]).sum(), 0),
    ):
        flow.append(
            CutflowRow(
                stage=f"records.{name}",
                population="records",
                entered=len(t),
                passed=int(passed),
                rejected=int(rejected),
                unknown=int(unknown),
            )
        )
    for row in cutflow(mask):
        unknown = row["stage"] in (CutFlag.VETO_UNKNOWN.name, CutFlag.CONTEXT_TRUNCATED.name)
        flow.append(
            CutflowRow(
                stage="pairs." + row["stage"].lower(),
                population="pairs",
                entered=row["entered"],
                passed=row["passed"],
                rejected=0 if unknown else row["rejected"],
                unknown=row["rejected"] if unknown else 0,
            )
        )
    selected = np.flatnonzero(mask == 0)
    with transaction(target) as temp:
        pq.write_table(
            pa.table(
                {
                    "prompt_entry": a["entry_index"][p],
                    "delayed_entry": a["entry_index"][d],
                    "failed_mask": mask,
                    "context": context,
                    "multiplicity_extra_count": pa.array(extra, mask=context != 0),
                    "shares_event": pa.array(shared, mask=context != 0),
                }
            ),
            temp / "diagnostic_pairs.parquet",
            compression="zstd",
        )
        pending = []
        with pq.ParquetWriter(temp / "candidates.parquet", PAIR_SCHEMA, compression="zstd") as out:
            for k in selected:
                if len(pending) % 128 == 0:
                    check()
                block = PairBlock(
                    segment,
                    spec.config,
                    a,
                    int(p[k]),
                    d[k : k + 1],
                    mask[k : k + 1],
                    context[k : k + 1],
                    extra[k : k + 1],
                    shared[k : k + 1],
                )
                pending.extend(row.model_dump(mode="json") for row in block.iter_candidates())
                if len(pending) >= 1024:
                    out.write_table(pa.Table.from_pylist(pending, schema=PAIR_SCHEMA))
                    pending.clear()
            if pending:
                out.write_table(pa.Table.from_pylist(pending, schema=PAIR_SCHEMA))
        if spec.config.waveform is not None:
            from ibd_analysis.selection.pulse_diagnostics import pulse_diagnostics

            np.savez_compressed(
                temp / "pulse_diagnostics.npz", **pulse_diagnostics(a, segment, spec.config, p, d)
            )
        summary = {
            "candidate_count": len(selected),
            "generated_pairs": len(p),
            "cutflow": [r.model_dump(mode="json") for r in flow],
            "failed_bit_counts": {r["stage"]: r["all_failure_count"] for r in cutflow(mask)},
            "provenance": provenance,
        }
        atomic_json(temp / "selection.json", summary)
        return seal(temp, key=key, metadata=summary)


def background_stage(spec, segment, records, provenance, target, key, check):
    if target.exists():
        return inspect(target, key)
    result = analyze_segment(records, segment, spec.config, spec.background)
    check()
    with transaction(target) as temp:
        write_segment(
            temp / "controls",
            result,
            provenance=provenance,
            input_evidence={"kind": "S06_verified_features"},
        )
        # S04 writes absolute temporary paths. Persist portable references before publication.
        report = read_json(temp / "controls/segment.json")
        for name, ref in report["artifacts"].items():
            ref["path"] = name + ".parquet"
        atomic_json(temp / "controls/segment.json", report)
        return seal(temp, key=key, metadata={"summary": result.summary})
