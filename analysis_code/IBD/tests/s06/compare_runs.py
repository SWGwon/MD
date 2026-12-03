"""Reproducible integration parity, not S07 independent physics acceptance."""

import argparse
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from ibd_analysis.io.cache import atomic_json, sha256_file
from ibd_analysis.jobs.access import open_result, pair_details
from ibd_analysis.jobs.rows import CandidateStore
from ibd_analysis.jobs.storage import read_json


def numeric_equal(a, b, path="root", *, errors):
    if isinstance(a, dict):
        if not isinstance(b, dict) or set(a) != set(b):
            errors.append(path + ": keys")
            return
        for key in a:
            numeric_equal(a[key], b[key], path + "." + key, errors=errors)
    elif isinstance(a, list):
        if not isinstance(b, list) or len(a) != len(b):
            errors.append(path + ": length")
            return
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            numeric_equal(x, y, f"{path}[{i}]", errors=errors)
    elif isinstance(a, float):
        if not isinstance(b, (float, int)) or not np.isclose(a, b, rtol=1e-12, atol=1e-9):
            errors.append(f"{path}: {a} != {b}")
    elif a != b:
        errors.append(f"{path}: {a!r} != {b!r}")


def compare(first, second):
    a, b = open_result(first), open_result(second)
    assert a["manifest"] == b["manifest"]
    assert a["spec"]["config"] == b["spec"]["config"]
    ids_a = pq.read_table(Path(first) / "candidates.parquet", columns=["pair_id"])[
        "pair_id"
    ].to_pylist()
    ids_b = pq.read_table(Path(second) / "candidates.parquet", columns=["pair_id"])[
        "pair_id"
    ].to_pylist()
    assert len(ids_a) == len(set(ids_a)) and len(ids_b) == len(set(ids_b))
    assert set(ids_a) == set(ids_b)
    assert a["result"]["cutflow"] == b["result"]["cutflow"]
    errors = []
    for key in ("exposure", "backgrounds", "blocks", "uncertainty", "shift_normalizations"):
        numeric_equal(a["background"][key], b["background"][key], key, errors=errors)
    assert not errors, errors[:10]
    return {
        "first": str(first),
        "second": str(second),
        "manifest_and_config_exact": True,
        "execution_identity_equal": read_json(Path(first) / "index.json")["key"]
        == read_json(Path(second) / "index.json")["key"],
        "candidate_ids": len(ids_a),
        "candidate_order_equal": ids_a == ids_b,
        "parquet_bytes_equal": sha256_file(Path(first) / "candidates.parquet")
        == sha256_file(Path(second) / "candidates.parquet"),
        "cutflow_exact": True,
        "science_equal": True,
        "science_bitwise_json_equal": all(
            a["background"][key] == b["background"][key]
            for key in ("exposure", "backgrounds", "blocks", "uncertainty", "shift_normalizations")
        ),
        "float_tolerance": {
            "rtol": 1e-12,
            "atol": 1e-9,
            "reason": "same float64 backend/order/seed; reduction roundoff only "
            "(seconds/counts/covariance); integers/IDs/cutflow exact",
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    value = compare(args.first, args.second)
    result = read_json(args.first / "result.json")
    store = CandidateStore(args.first / "candidates.sqlite", result["candidate_count"])
    value["details"] = []
    if store.row_count():
        for row in sorted({0, store.row_count() // 2, store.row_count() - 1}):
            pair = store.get_rows(row, 1)[0]
            cards = pair_details(args.first, pair.pair_id)
            value["details"].append(
                {
                    "pair_id": pair.pair_id,
                    "prompt_entry": pair.prompt.entry_index,
                    "delayed_entry": pair.delayed.entry_index,
                    "lookup_states": [c["lookup"]["status"] for c in cards],
                }
            )
    atomic_json(args.report, value)
    print(value)


if __name__ == "__main__":
    main()
