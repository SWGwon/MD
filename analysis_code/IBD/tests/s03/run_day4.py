"""Read-only real-data S03 validation/benchmark; not the S06 application CLI."""

import argparse
import json
import resource
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from ibd_analysis.contracts import DatasetManifest, EnergyWindow
from ibd_analysis.features import AcquisitionSettings, FeatureBuilder
from ibd_analysis.io.legacy import LegacyInputs, LegacyTagCache, artifact_for
from ibd_analysis.io.root import RootReader
from ibd_analysis.selection import SelectionStage, exploratory_profile, prepare_batch
from ibd_analysis.selection.artifacts import SelectionWriter, sha256_file
from ibd_analysis.selection.legacy import legacy_forward_profile, prepare_legacy_forward

ROOT = Path(__file__).resolve().parents[2]
OLD = Path("/home/sgwon/MD/data/field_test/analysis_20260909")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--parts", nargs="+", type=int, default=[1])
    parser.add_argument("--chunk", type=int, default=100000)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--legacy", action="store_true")
    parser.add_argument("--dt-max-ns", type=int, default=200000)
    args = parser.parse_args()
    started = time.monotonic()
    manifest = DatasetManifest.read_json(ROOT / "docs/handoff/S01_artifacts/manifest.json")
    sources = [s for s in manifest.files if s.part in args.parts]
    if sorted(s.part for s in sources) != sorted(set(args.parts)):
        raise ValueError("unknown part")
    config = (
        legacy_forward_profile()
        if args.legacy
        else exploratory_profile(
            prompt=EnergyWindow(low=2000, high=60000),
            delayed=EnergyWindow(low=10000, high=100000),
            main_like_window=EnergyWindow(low=2000, high=100000),
            threshold_ch2_adc=30,
            threshold_ch3_adc=30,
            threshold_basis="S03 fixed exploratory benchmark, not validated noise threshold",
            before_ns=200000,
            after_ns=200000,
            pre_ns=20000,
            post_ns=200000,
        ).validated_replace(dt_max_ns=args.dt_max_ns)
    )
    legacy_inputs = (
        LegacyInputs(
            artifact_for(OLD / "day4/input_metadata.json"),
            artifact_for(OLD / "audit/input_manifest.json"),
            sources,
            historical_data_root=OLD.parent,
        )
        if args.legacy
        else None
    )
    writer = SelectionWriter(args.output)
    (args.output / "config.json").write_text(config.to_json() + "\n")
    (args.output / "manifest.json").write_text(manifest.to_json() + "\n")
    reader = RootReader()
    stages = []
    timings = []
    expected_ids = set()
    expected_isolated = {}
    if args.legacy:
        with np.load(
            OLD / "day4/coincident_veto/veto200_forward_candidates_npe.npz", allow_pickle=False
        ) as f:
            old = f["candidates"]
        from ibd_analysis.contracts import candidate_pair_id

        for source in sources:
            fi = legacy_inputs.index_for_source(source)
            for row in old[old[:, 0] == fi]:
                p, d = (
                    legacy_inputs.resolve(fi, int(row[1])),
                    legacy_inputs.resolve(fi, int(row[2])),
                )
                pid = candidate_pair_id(p.source_id, d.source_id)
                expected_ids.add(pid)
                expected_isolated[pid] = bool(row[4])
    for source in sources:
        seg = next(s for s in manifest.segments if s.file_id == source.file_id)
        start = time.monotonic()
        meta = source.metadata
        acquisition = AcquisitionSettings.from_metadata(
            parameters=meta["parameters"],
            strings=meta["strings"],
            hardware=meta["run_metadata"]["hardware"],
        )
        cache = None
        if args.legacy:
            base = OLD / "day4/coincident_veto/tag_cache"
            stem = Path(source.input_fingerprint.path).stem
            cache = LegacyTagCache(
                artifact_for(base / (stem + ".npz"), rows=source.entry_count),
                artifact_for(base / (stem + ".json")),
                legacy_inputs,
                source,
                reader.iter_batches(
                    manifest, segment_ids=[seg.segment_id], chunk_entries=args.chunk
                ),
            )
        builder = FeatureBuilder(acquisition, legacy_signals=cache)
        stage = None
        for batch in reader.iter_batches(
            manifest, segment_ids=[seg.segment_id], chunk_entries=args.chunk
        ):
            prepared = (
                prepare_legacy_forward(batch, builder, source=source)
                if args.legacy
                else prepare_batch(batch, config, builder, source=source)
            )
            if stage is None:
                stage = SelectionStage(seg, config, prepared.provenance)
            writer.write_input(prepared)
            stage.feed(prepared)
            for block in stage.drain():
                writer.write_block(block)
        stage.require_complete()
        stages.append(stage)
        timings.append(
            {
                "part": source.part,
                "seconds": time.monotonic() - start,
                "records": source.entry_count,
                "generated_pairs": stage.pair_count,
                "accepted_pairs": stage.accepted_count,
                "input_sha256": source.input_fingerprint.sha256,
            }
        )
        print(json.dumps(timings[-1]), flush=True)
    writer.close(stages=stages)
    table = pq.read_table(
        args.output / "pairs.parquet",
        columns=["pair_id", "selection_state", "multiplicity_extra_count"],
    )
    rows = table.to_pylist()
    accepted = {r["pair_id"] for r in rows if r["selection_state"] == "accepted"}
    assert len({r["pair_id"] for r in rows}) == len(rows)
    comparison = None
    if args.legacy:
        comparison = {
            "expected_pairs": len(expected_ids),
            "actual_pairs": len(accepted),
            "missing_ids": sorted(expected_ids - accepted),
            "extra_ids": sorted(accepted - expected_ids),
        }
        assert accepted == expected_ids, comparison
        selected = {r["pair_id"]: r for r in rows if r["selection_state"] == "accepted"}
        assert all(
            (selected[pid]["multiplicity_extra_count"] == 0) == iso
            for pid, iso in expected_isolated.items()
        )
        comparison["isolated_annotation_match"] = True
    result = {
        "command": sys.argv,
        "manifest_hash": manifest.fingerprint(),
        "config_hash": config.fingerprint(),
        "elapsed_seconds": time.monotonic() - started,
        "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        "parts": timings,
        "generated_pairs": len(rows),
        "accepted_pairs": len(accepted),
        "accepted_id_sha256": __import__("hashlib")
        .sha256("\n".join(sorted(accepted)).encode())
        .hexdigest(),
        "all_id_sha256": __import__("hashlib")
        .sha256("\n".join(sorted(r["pair_id"] for r in rows)).encode())
        .hexdigest(),
        "legacy_comparison": comparison,
        "pair_artifact_sha256": sha256_file(args.output / "pairs.parquet"),
        "output": str(args.output.resolve()),
    }
    (args.output / "benchmark.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
