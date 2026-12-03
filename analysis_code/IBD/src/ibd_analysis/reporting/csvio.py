"""Lossless, streaming CSV companion to the canonical nested Parquet table."""

import base64
import csv
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

NULL = r"\N"


def flatten(table):
    while any(pa.types.is_struct(f.type) for f in table.schema):
        table = table.flatten()
    return table


def encode(value):
    if value is None:
        return NULL
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        return "\\" + value if value.startswith("\\") else value
    return repr(value)


def decode(value, dtype):
    if value == NULL:
        return None
    if pa.types.is_string(dtype) or pa.types.is_large_string(dtype):
        return value[1:] if value.startswith("\\\\") else value
    if pa.types.is_boolean(dtype):
        if value not in ("true", "false"):
            raise ValueError("invalid CSV boolean")
        return value == "true"
    if pa.types.is_integer(dtype):
        return int(value)
    if pa.types.is_floating(dtype):
        return float(value)
    if pa.types.is_null(dtype):
        raise ValueError("non-null value in null CSV column")
    raise ValueError(f"unsupported CSV type {dtype}")


def write_candidates(parquet, csv_path, schema_path):
    source = pq.ParquetFile(parquet)
    flat_schema = flatten(pa.Table.from_batches([], schema=source.schema_arrow)).schema
    sidecar = {
        "version": "s08-csv-1",
        "null": NULL,
        "string_escape": "one extra leading backslash if string starts with backslash",
        "integer_encoding": "exact decimal; never import IDs/times via floating point",
        "float_encoding": "Python repr; exact binary64 round trip",
        "struct_encoding": "dot-separated child paths; nested canonical schema in Parquet",
        "arrow_schema_base64": base64.b64encode(flat_schema.serialize()).decode(),
        "fields": [
            {"name": f.name, "type": str(f.type), "nullable": f.nullable} for f in flat_schema
        ],
        "units": {
            "*_local_ns": "integer ns relative to segment.first_ttt; no cross-part clock",
            "dt_ns": "integer delayed_local_ns - prompt_local_ns; dt_min ≤ dt < dt_max",
            "*_since_observed_muon_ns": "integer ns; null = unknown/no observed prior tag",
            "*_qsum_adc_sample": "signed main ch0+ch1 ADC_sample; "
            "compatibility field; native profile: -20..+40 ns; waveform profile: -20..+200 ns. "
            "Waveform selection/plots use *_energy.value = geometric charge, not this sum",
            "*_energy.value": "see paired .unit, .status, .calibration_id, .reason",
            "*.entry_index": "zero-based source ROOT entry, not EventID",
            "*_mask": "integer bitmask; see reasons.json",
        },
        "timing": "TTT 8 ns/count, observable resolution 16 ns; PulseStart_T0 is peak index",
    }
    Path(schema_path).write_text(json.dumps(sidecar, ensure_ascii=False, indent=2) + "\n")
    count = 0
    with Path(csv_path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(flat_schema.names)
        for batch in source.iter_batches(batch_size=8192):
            table = flatten(pa.Table.from_batches([batch]))
            writer.writerows(zip(*(map(encode, col.to_pylist()) for col in table.columns)))
            count += table.num_rows
    return count


def verify_candidates(parquet, csv_path, schema_path):
    sidecar = json.loads(Path(schema_path).read_text())
    schema = pa.ipc.read_schema(pa.BufferReader(base64.b64decode(sidecar["arrow_schema_base64"])))
    count = 0
    with Path(csv_path).open(newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream)
        if next(reader) != schema.names:
            raise ValueError("CSV header differs from schema")
        for batch in pq.ParquetFile(parquet).iter_batches(batch_size=8192):
            expected = flatten(pa.Table.from_batches([batch]))
            if expected.schema != schema:
                raise ValueError("CSV schema differs from Parquet")
            columns = [[] for _ in schema]
            for _ in range(batch.num_rows):
                row = next(reader, None)
                if row is None or len(row) != len(schema):
                    raise ValueError(f"CSV row shape mismatch at {count}")
                for col, field, value in zip(columns, schema, row, strict=True):
                    col.append(decode(value, field.type))
                count += 1
            restored = pa.Table.from_arrays(
                [pa.array(col, type=f.type) for col, f in zip(columns, schema, strict=True)],
                schema=schema,
            )
            if not expected.equals(restored):
                raise ValueError(f"CSV values differ in batch ending at {count}")
        if next(reader, None) is not None:
            raise ValueError("CSV has extra rows")
    return count
