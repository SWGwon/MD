"""S04-only validation driver; does not install or implement S06 CLI/GUI commands."""

import argparse
import json
import resource
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ibd_analysis.background import BackgroundConfig, analyze_segment, summarize
from ibd_analysis.background.artifacts import (
    load_selection_records,
    prepared_columns,
    write_json,
    write_segment,
)
from ibd_analysis.contracts import AnalysisConfig, DatasetManifest
from ibd_analysis.features import AcquisitionSettings, FeatureBuilder
from ibd_analysis.io.cache import ScalarCache, sha256_file
from ibd_analysis.io.root import RootReader
from ibd_analysis.selection import prepare_batch

ROOT = Path(__file__).resolve().parents[2]
S03 = Path("/home/sgwon/MD/results/ibd/gui/S03")
CACHE = {
    1: S03 / "parts01_02_chunk100000",
    2: S03 / "parts01_02_chunk100000",
    58: S03 / "part58_chunk65537",
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--parts", nargs="+", type=int, default=list(range(1, 59)))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ch2", type=float, default=30)
    parser.add_argument("--block-seconds", type=int, default=60)
    parser.add_argument("--allow-main-rail", action="store_true")
    parser.add_argument("--reuse-records-from", type=Path)
    args = parser.parse_args()
    started = time.monotonic()
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = DatasetManifest.read_json(ROOT / "docs/handoff/S01_artifacts/manifest.json")
    cfg = AnalysisConfig.read_json(S03 / "parts01_02_chunk100000/config.json")
    baseline = args.ch2 == 30 and not args.allow_main_rail
    if not baseline:
        cfg = cfg.validated_replace(
            veto=cfg.veto.validated_replace(ch2_threshold_adc=args.ch2),
            quality=cfg.quality.validated_replace(reject_main_rail_proxy=not args.allow_main_rail),
        )
    bg = BackgroundConfig(block_ns=args.block_seconds * 1_000_000_000)
    reader = RootReader(cache=ScalarCache(ROOT / "cache/S01/day4_scalar"))
    segments, provenance, timings = [], [], []
    sources = [s for s in manifest.files if s.part in args.parts]
    if sorted(s.part for s in sources) != sorted(set(args.parts)):
        raise ValueError("unknown or duplicate parts")
    for source in sources:
        tick = time.monotonic()
        seg = next(s for s in manifest.segments if s.file_id == source.file_id)
        if baseline and source.part in CACHE:
            records, prov, evidence = load_selection_records(
                CACHE[source.part], source=source, segment=seg, config=cfg
            )
        elif args.reuse_records_from is not None:
            saved = json.loads(
                (args.reuse_records_from / f"part{source.part:02d}" / "segment.json").read_text()
            )
            prov = saved["selection_provenance"]
            if prov["config"] != cfg.model_dump(mode="json") or prov["segment"] != seg.model_dump(
                mode="json"
            ):
                raise ValueError("stale S04 reusable input configuration or segment")
            original = saved["input_evidence"]
            path = Path(original["records_path"])
            if sha256_file(path) != original["records_sha256"]:
                raise ValueError("S04 input cache checksum mismatch")
            if sha256_file(source.input_fingerprint.path) != source.input_fingerprint.sha256:
                raise ValueError("source changed")
            table = pq.read_table(path, use_threads=False)
            records = {k: table[k].to_numpy() for k in table.column_names}
            evidence = dict(
                original,
                kind="verified_S04_selection_input_reuse",
                reused_from=str(args.reuse_records_from.resolve()),
            )
        else:
            meta = source.metadata
            acquisition = AcquisitionSettings.from_metadata(
                parameters=meta["parameters"],
                strings=meta["strings"],
                hardware=meta["run_metadata"]["hardware"],
            )
            builder = FeatureBuilder(acquisition)
            columns = []
            for batch in reader.iter_batches(
                manifest, segment_ids=[seg.segment_id], chunk_entries=100000
            ):
                prepared = prepare_batch(batch, cfg, builder, source=source)
                columns.append(prepared_columns(prepared))
                prov = prepared.provenance
            records = {k: np.concatenate([c[k] for c in columns]) for k in columns[0]}
            del columns, prepared, batch
            # Persist the new selection inputs; future S04 reruns need no S02 preprocessing.
            path = args.output / f"part{source.part:02d}_records.parquet"
            pq.write_table(pa.table(records), path, compression="zstd")
            evidence = {
                "kind": "verified_S01_scalar_cache_then_S02_public_features",
                "records_path": str(path.resolve()),
                "records_sha256": sha256_file(path),
                "source_sha256": source.input_fingerprint.sha256,
            }
        result = analyze_segment(records, seg, cfg, bg)
        if "original_accepted_count" in evidence:
            assert result.summary["full_s03_forward_count"] == evidence["original_accepted_count"]
        result.summary["part"] = source.part
        write_segment(
            args.output / f"part{source.part:02d}", result, provenance=prov, input_evidence=evidence
        )
        result.tables = {}
        segments.append(result)
        provenance.append({"part": source.part, "selection": prov, "evidence": evidence})
        timings.append(
            {
                "part": source.part,
                "seconds": time.monotonic() - tick,
                "records": len(records["local_ns"]),
                "full_forward": result.summary["full_s03_forward_count"],
                "counts": {k: v["count"] for k, v in result.summary["controls"].items()},
            }
        )
        print(json.dumps(timings[-1]), flush=True)
        del records
    result = summarize(
        segments,
        cfg,
        bg,
        provenance={
            "manifest_hash": manifest.fingerprint(),
            "inputs": provenance,
            "command": sys.argv,
            "source_code_sha256": {
                str(p.relative_to(ROOT)): sha256_file(p)
                for base in ("background", "selection")
                for p in sorted((ROOT / "src/ibd_analysis" / base).glob("*.py"))
            },
        },
    )
    result["benchmark"] = {
        "seconds": time.monotonic() - started,
        "parts": timings,
        "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
    }
    write_json(args.output / "background.json", result)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "seconds": result["benchmark"]["seconds"],
                "backgrounds": result["backgrounds"],
                "exposure": result["exposure"],
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
