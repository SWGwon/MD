"""Streaming S03 typed tables; full result publication/jobs remain S06/S08 owned."""

import hashlib
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from ibd_analysis.contracts.api import PULSE_DTYPES

from .veto import tag_codes

REF = pa.struct(
    [
        ("file_sha256", pa.string()),
        ("file_id", pa.string()),
        ("tree_name", pa.string()),
        ("tree_cycle", pa.int64()),
        ("entry_index", pa.int64()),
        ("source_id", pa.string()),
        ("schema_version", pa.string()),
    ]
)
ENERGY = pa.struct(
    [
        ("value", pa.float64()),
        ("unit", pa.string()),
        ("status", pa.string()),
        ("calibration_id", pa.string()),
        ("reason", pa.string()),
        ("schema_version", pa.string()),
    ]
)
PAIR_SCHEMA = pa.schema(
    [
        ("schema_version", pa.string()),
        ("pair_id", pa.string()),
        ("segment_id", pa.string()),
        ("prompt", REF),
        ("delayed", REF),
        ("prompt_local_ns", pa.int64()),
        ("delayed_local_ns", pa.int64()),
        ("dt_ns", pa.int64()),
        ("prompt_qsum_adc_sample", pa.float64()),
        ("delayed_qsum_adc_sample", pa.float64()),
        ("prompt_energy", ENERGY),
        ("delayed_energy", ENERGY),
        ("prompt_tag", pa.string()),
        ("delayed_tag", pa.string()),
        ("prompt_since_observed_muon_ns", pa.int64()),
        ("delayed_since_observed_muon_ns", pa.int64()),
        ("context", pa.string()),
        ("multiplicity_extra_count", pa.int64()),
        ("shares_event", pa.bool_()),
        ("evaluated_mask", pa.uint16()),
        ("failed_mask", pa.uint16()),
        ("selection_state", pa.string()),
        ("config_hash", pa.string()),
    ]
)


class SelectionWriter:
    """Bounded row buffering. Incomplete files are never labelled stage-complete."""

    def __init__(self, directory, *, buffer_rows=4096):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.pairs = pq.ParquetWriter(
            self.directory / "pairs.parquet", PAIR_SCHEMA, compression="zstd"
        )
        self.inputs = None
        self.pending = []
        self.buffer_rows = buffer_rows
        self.row_count = self.input_count = 0

    def write_input(self, prepared):
        a, seg = prepared.features.columns, prepared.features.segment
        n = prepared.features.entry_stop - prepared.features.entry_start
        keys = (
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
        )
        keys = (*keys, *(k for k in PULSE_DTYPES if k in a))
        table = pa.table(
            {
                "segment_id": pa.array([seg.segment_id] * n),
                **{k: pa.array(a[k]) for k in keys},
                "tag_code": pa.array(tag_codes(a["signal_ch2"], a["signal_ch3"])),
                "main_pass": pa.array(prepared.main_pass),
                "calibration_pass": pa.array(prepared.calibration_pass),
            }
        )
        if self.inputs is None:
            self.inputs = pq.ParquetWriter(
                self.directory / "records.parquet", table.schema, compression="zstd"
            )
        self.inputs.write_table(table)
        self.input_count += n

    def write_block(self, block):
        for row in block.iter_candidates():
            self.pending.append(row.model_dump(mode="json"))
            self.row_count += 1
            if len(self.pending) >= self.buffer_rows:
                self._flush()

    def _flush(self):
        if self.pending:
            self.pairs.write_table(pa.Table.from_pylist(self.pending, schema=PAIR_SCHEMA))
            self.pending.clear()

    def close(self, *, stages):
        self._flush()
        self.pairs.close()
        if self.inputs is not None:
            self.inputs.close()
        for stage in stages:
            stage.require_complete()
        if self.row_count != sum(s.pair_count for s in stages) or self.input_count != sum(
            s.record_counts["source"] for s in stages
        ):
            raise ValueError("written rows do not match completed stages")
        self._write_json("inputs.json", [s.provenance for s in stages])
        self._write_json(
            "selection.json",
            {
                "complete": True,
                "pair_rows": self.row_count,
                "record_rows": self.input_count,
                "stages": [s.summary() for s in stages],
                "artifacts": {
                    name: sha256_file(self.directory / name)
                    for name in ("pairs.parquet", "records.parquet")
                },
                "meaning": (
                    "S03 stage complete only; exposure/background/DAQ live time not evaluated"
                ),
            },
        )

    def _write_json(self, name, value):
        path = self.directory / name
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        temp.replace(path)


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()
