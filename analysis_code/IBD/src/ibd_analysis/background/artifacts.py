"""Read verified S03 caches and write S04-only typed artifacts (no job orchestration)."""

import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ibd_analysis.contracts import AnalysisConfig, content_hash
from ibd_analysis.contracts.api import PULSE_DTYPES
from ibd_analysis.io.cache import scalar_dependencies, sha256_file
from ibd_analysis.selection.inputs import VERSION as SELECTOR_VERSION

COLUMNS = (
    "entry_index",
    "local_ns",
    "SyncTime_TTT",
    "qsum_adc_sample",
    "energy_value",
    "energy_status",
    "energy_calibration_index",
    "main_quality_mask",
    "signal_ch2",
    "signal_ch3",
    "main_pass",
    "calibration_pass",
)


def prepared_columns(prepared):
    return {
        key: (
            prepared.main_pass
            if key == "main_pass"
            else prepared.calibration_pass
            if key == "calibration_pass"
            else prepared.features.columns[key]
        )
        for key in (*COLUMNS, *(k for k in PULSE_DTYPES if k in prepared.features.columns))
    }


def load_selection_records(directory, *, source, segment, config):
    directory = Path(directory)
    report = json.loads((directory / "selection.json").read_text())
    inputs = json.loads((directory / "inputs.json").read_text())
    if not report.get("complete"):
        raise ValueError("incomplete S03 cache")
    if AnalysisConfig.read_json(directory / "config.json") != config:
        raise ValueError("stale selection cache config")
    for name in ("records.parquet", "pairs.parquet"):
        if sha256_file(directory / name) != report["artifacts"][name]:
            raise ValueError("S03 cache checksum mismatch")
    found = [p for p in inputs if p["segment"]["segment_id"] == segment.segment_id]
    if len(found) != 1:
        raise ValueError("missing or repeated segment provenance")
    prov = found[0]
    if (
        prov["segment"] != segment.model_dump(mode="json")
        or prov["config"] != config.model_dump(mode="json")
        or prov["selector_version"] != SELECTOR_VERSION
        or prov["scalar_dependency_hash"] != content_hash(scalar_dependencies(source, segment))
    ):
        raise ValueError("stale selection dependencies")
    stages = [s for s in report["stages"] if s["segment_id"] == segment.segment_id]
    if (
        len(stages) != 1
        or not stages[0]["complete"]
        or stages[0]["execution_id"] != content_hash(prov)
    ):
        raise ValueError("selection stage provenance mismatch")
    if sha256_file(source.input_fingerprint.path) != source.input_fingerprint.sha256:
        raise ValueError("source fingerprint changed")
    table = pq.read_table(
        directory / "records.parquet",
        columns=None,
        filters=[("segment_id", "=", segment.segment_id)],
        use_threads=False,
    )
    if len(table) != segment.entry_stop - segment.entry_start:
        raise ValueError("S03 record cache incomplete")
    return (
        {
            k: table[k].to_numpy()
            for k in (*COLUMNS, *(k for k in PULSE_DTYPES if k in table.column_names))
        },
        prov,
        {
            "kind": "verified_S03_selection_cache",
            "directory": str(directory.resolve()),
            "records_sha256": report["artifacts"]["records.parquet"],
            "inputs_sha256": sha256_file(directory / "inputs.json"),
            "source_sha256": source.input_fingerprint.sha256,
            "original_accepted_count": stages[0]["accepted_pairs"],
        },
    )


def write_segment(directory, result, *, provenance, input_evidence):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    artifacts = {}
    for name, columns in result.tables.items():
        path = directory / f"{name}.parquet"
        # All IDs reconstruct from the bound full file SHA/tree/cycle and int64 entry.
        metadata = {
            b"segment_id": result.summary["segment_id"].encode(),
            b"control_namespace": name.encode(),
            b"provenance_hash": content_hash(provenance).encode(),
        }
        encoded = dict(columns)
        encoded["raw_multiplicity_extra_count"] = columns["multiplicity_extra_count"]
        for key in ("multiplicity_extra_count", "shares_event"):
            encoded[key] = pa.array(columns[key], mask=columns["context"] != 0)
        table = pa.table(encoded).replace_schema_metadata(metadata)
        pq.write_table(table, path, compression="zstd")
        artifacts[name] = {
            "path": str(path.resolve()),
            "sha256": sha256_file(path),
            "rows": len(table),
        }
    report = {
        "summary": result.summary,
        "blocks": result.blocks,
        "exposure": result.exposure.model_dump(mode="json"),
        "artifacts": artifacts,
        "selection_provenance": provenance,
        "input_evidence": input_evidence,
        "complete": True,
    }
    write_json(directory / "segment.json", report)
    return artifacts


def write_json(path, value):
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("x") as handle:
        json.dump(
            value,
            handle,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
            default=lambda x: int(x) if isinstance(x, np.integer) else float(x),
        )
        handle.write("\n")
    temp.replace(path)


def control_source_refs(segment, row, *, namespace):
    """Recover immutable source IDs without treating a control as CandidatePair."""
    from ibd_analysis.contracts import SourceEventRef, candidate_pair_id

    refs = []
    for key in ("prompt_entry", "delayed_entry"):
        entry = int(row[key])
        if not segment.entry_start <= entry < segment.entry_stop:
            raise ValueError("control source is outside its bound segment")
        refs.append(
            SourceEventRef.create(
                segment.file_sha256, segment.tree_cycle, entry, tree_name=segment.tree_name
            )
        )
    pair_id = candidate_pair_id(refs[0].source_id, refs[1].source_id)
    return {
        "namespace": namespace,
        "source_pair_id": pair_id,
        "prompt": refs[0],
        "delayed": refs[1],
    }
