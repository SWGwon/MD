"""S01 real-data verification/benchmark, run with the S00 .venv Python.

Writes only the caller's S01 output directory. Each invocation is a fresh process
so ru_maxrss is attributable to the named phase (including this verification code).
Source files, prior inspection JSON and previous analyses are read-only inputs.
"""

import argparse
import hashlib
import json
import platform
import resource
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

from ibd_analysis.contracts import SCALAR_DTYPES, DatasetManifest, canonical_json, source_event_id
from ibd_analysis.io.cache import ScalarCache, atomic_json, sha256_file
from ibd_analysis.io.manifest import ManifestBuilder
from ibd_analysis.io.root import RootReader

BASE = Path(__file__).resolve().parents[2]
DATA = Path("/home/sgwon/MD/data/field_test/DAY4")


def compare_inventory(manifest, report):
    old = json.loads((BASE / "docs/inspection/day4_inventory.json").read_text())
    old_by_path = {f["file"]: f for f in old["files"]}
    comparisons = []
    normalized_types = {
        "UInt_t": "uint32_t",
        "ULong64_t": "uint64_t",
        "UShort_t": "uint16_t",
        "Double_t": "double",
    }
    for source in manifest.files:
        ref = old_by_path[source.input_fingerprint.path]
        scan = source.metadata["s01_timing"]
        checks = {
            "size": source.input_fingerprint.size_bytes == ref["size_bytes"],
            "mtime": source.input_fingerprint.mtime_ns == ref["mtime_ns"],
            "all_branch_types": source.branches
            == {k: normalized_types[v] for k, v in ref["schema"].items()},
            "tree_cycles": list(source.available_tree_cycles) == sorted(ref["tree_cycles"]),
            "all_parameters": source.metadata["parameters"] == ref["parameters"],
            "all_original_strings": {k: source.metadata["strings"][k] for k in ref["strings"]}
            == ref["strings"],
            "run_metadata": source.metadata["run_metadata"] == ref["run_metadata"],
        }
        for key in (
            "entries",
            "first_ttt",
            "last_ttt",
            "ttt_decreases",
            "ttt_equal",
            "event_id_nonconsecutive",
            "counter_nonconsecutive_mod24",
            "read_errors",
            "channel_masks",
            "record_lengths",
        ):
            checks[key] = scan[key] == ref["scan"][key]
        checks["all_adjacent_dt_bins"] = all(
            scan["adjacent_dt_lt_ns"][str(int(float(k) * 1000))] == v
            for k, v in ref["scan"]["adjacent_dt_lt_us"].items()
        )
        assert all(checks.values()), (source.part, checks)
        comparisons.append({"part": source.part, "checks": checks})
    if len(manifest.files) == 58:
        assert report["total_entries"] == 31_336_798
        assert report["total_bytes"] == 2_740_790_142
        assert report["boundary_ttt_decreases"] == 57
        assert len(manifest.segments) == 58
        assert report["elapsed_ns"] == 208_743_099_596_752
        assert abs(report["elapsed_ns"] / 1e9 - old["summary"]["sum_elapsed_sec"]) < 1e-9
        assert report["interpart_wall_gaps_s"] == old["summary"]["interpart_wall_gaps_sec"]
    return comparisons


def inventory(args):
    paths = sorted(DATA.glob("*_prod.root"))
    if args.part:
        paths = [p for p in paths if f"part{args.part:02d}_" in p.name]
    builder = ManifestBuilder(
        chunk_entries=args.chunk,
        progress=lambda r: print(f"inventory part{r['part']:02d}: {r['status']}", flush=True),
    )
    started = perf_counter()
    manifest = builder.build(paths)
    elapsed = perf_counter() - started
    comparisons = compare_inventory(manifest, builder.report)
    if not args.part:
        target = args.output / "manifest.json"
        if target.exists():
            assert DatasetManifest.read_json(target).fingerprint() == manifest.fingerprint()
        else:
            atomic_json(target, manifest.model_dump(mode="json"))
    return {
        "inventory_wall_s": elapsed,
        "entries_per_s": builder.report["total_entries"] / elapsed,
        "manifest_sha256": manifest.fingerprint(),
        "inventory": builder.report,
        "inspection_comparison": comparisons,
    }


def scalar(args):
    manifest = DatasetManifest.read_json(args.output / "manifest.json")
    by_file = {f.file_id: f for f in manifest.files}
    segments = [
        s for s in manifest.segments if not args.part or by_file[s.file_id].part == args.part
    ]
    cache = ScalarCache(args.output / "scalar_cache") if args.mode != "root" else None
    if args.mode == "cache":
        assert all(cache.has(by_file[s.file_id], s) for s in segments), (
            "cache verification requires all selected caches"
        )
    if args.mode == "cache-fill":
        assert not any(cache.has(by_file[s.file_id], s) for s in segments), (
            "cache-fill benchmark requires empty selected cache keys"
        )
    reader = RootReader(cache=cache)
    iterator = reader.iter_batches(
        manifest, segment_ids=[s.segment_id for s in segments], chunk_entries=args.chunk
    )
    results, read_wall, verify_wall, batches = {}, 0.0, 0.0, 0
    started = perf_counter()
    while True:
        before = perf_counter()
        try:
            batch = next(iterator)
        except StopIteration:
            read_wall += perf_counter() - before
            break
        read_wall += perf_counter() - before
        before = perf_counter()
        segment = batch.segment
        source = by_file[segment.file_id]
        if segment.segment_id not in results:
            results[segment.segment_id] = {
                "part": source.part,
                "rows": 0,
                "columns": {k: hashlib.sha256() for k in SCALAR_DTYPES},
                "source_ids": hashlib.sha256(),
            }
        item = results[segment.segment_id]
        item["rows"] += batch.entry_stop - batch.entry_start
        for key, values in batch.columns.items():
            item["columns"][key].update(
                values.astype(np.dtype(SCALAR_DTYPES[key]).newbyteorder("<"), copy=False).tobytes()
            )
        # Hash every actual canonical source ID, without materializing an ID array.
        prefix = (
            canonical_json(
                ["source-event", 1, segment.file_sha256, segment.tree_name, segment.tree_cycle]
            )[:-1]
            + ","
        )
        seed = hashlib.sha256(prefix.encode())
        for entry in range(batch.entry_start, batch.entry_stop):
            digest = seed.copy()
            digest.update(f"{entry}]".encode("ascii"))
            source_id = "event:v1:" + digest.hexdigest()
            item["source_ids"].update(source_id.encode("ascii"))
            if entry in (batch.entry_start, batch.entry_stop - 1):
                assert source_id == source_event_id(
                    segment.file_sha256, segment.tree_name, segment.tree_cycle, entry
                )
        assert (
            int(batch.columns["local_ns"][0])
            == (int(batch.columns["SyncTime_TTT"][0]) - segment.first_ttt) * 8
        )
        assert (
            int(batch.columns["local_ns"][-1])
            == (int(batch.columns["SyncTime_TTT"][-1]) - segment.first_ttt) * 8
        )
        batches += 1
        verify_wall += perf_counter() - before
        if batch.entry_stop == segment.entry_stop:
            print(f"{args.mode} part{source.part:02d}: {item['rows']} rows verified", flush=True)
    total = perf_counter() - started
    for item in results.values():
        item["columns"] = {k: v.hexdigest() for k, v in item["columns"].items()}
        item["source_ids"] = item["source_ids"].hexdigest()
    assert sum(i["rows"] for i in results.values()) == sum(
        s.entry_stop - s.entry_start for s in segments
    )
    baseline = args.output / "scalar_root_all_chunk100000.json"
    if baseline.exists():
        reference = json.loads(baseline.read_text())["segments"]
        assert all(reference[sid] == item for sid, item in results.items()), (
            "ROOT/cache/chunk parity mismatch"
        )
    return {
        "manifest_sha256": manifest.fingerprint(),
        "read_wall_s": read_wall,
        "verification_wall_s": verify_wall,
        "total_wall_s": total,
        "batches": batches,
        "entries": sum(i["rows"] for i in results.values()),
        "read_entries_per_s": sum(i["rows"] for i in results.values()) / read_wall,
        "segments": results,
        "parity_baseline": str(baseline) if baseline.exists() else None,
        "verification_scope": "every scalar byte/dtype/row and every canonical source ID; "
        "per-segment stream SHA256",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("inventory", "scalar"))
    parser.add_argument("--mode", choices=("root", "cache-fill", "cache"), default="root")
    parser.add_argument("--part", type=int)
    parser.add_argument("--chunk", type=int, default=100_000)
    parser.add_argument("--output", type=Path, default=BASE / "docs/handoff/S01_artifacts")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    mode = args.mode if args.phase == "scalar" else "timing"
    scope = "part" + str(args.part) if args.part else "all"
    name = f"{args.phase}_{mode}_{scope}_chunk{args.chunk}.json"
    result = inventory(args) if args.phase == "inventory" else scalar(args)
    result.update(
        status="pass",
        phase=args.phase,
        mode=args.mode,
        part=args.part,
        chunk_entries=args.chunk,
        peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
        python=sys.version,
        platform=platform.platform(),
        command=sys.argv,
        script_sha256=sha256_file(__file__),
    )
    atomic_json(args.output / name, result)
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k not in ("inventory", "inspection_comparison", "segments")
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
