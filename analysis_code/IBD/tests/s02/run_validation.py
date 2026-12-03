"""Read-only S02 DAY4 validation. Uses S00 batches, independent of unfinished S01 readers.

This is a validation adapter, not a replacement ingestion/manifest implementation.
"""

import argparse
import json
import resource
import time
from pathlib import Path

import numpy as np
import uproot

from ibd_analysis.contracts import (
    AnalysisConfig,
    ColumnBatch,
    FileFingerprint,
    Segment,
    SourceFile,
    file_id,
    segment_id,
)
from ibd_analysis.contracts.api import SCALAR_DTYPES
from ibd_analysis.features import AcquisitionSettings, FeatureBuilder, record_from_batch
from ibd_analysis.features.dq import DQAccumulator
from ibd_analysis.io.legacy import LegacyInputs, LegacyTagCache, artifact_for, iter_candidates
from ibd_analysis.io.raw import WaveformProvider, file_sha256, file_stamp

ROOT = Path(__file__).resolve().parents[2]
OLD = Path("/home/sgwon/MD/data/field_test/analysis_20260909")
DATA = OLD.parent
PROBS = [0, 0.01, 0.1, 0.5, 0.9, 0.99, 1]


def source_from_audit(row):
    path = Path(row["file"])
    stamp = file_stamp(path)
    sha = file_sha256(path)
    assert stamp == file_stamp(path)
    return SourceFile(
        input_fingerprint=FileFingerprint(
            path=str(path),
            size_bytes=stamp[2],
            mtime_ns=stamp[3],
            verification="full_sha256",
            sha256=sha,
        ),
        file_id=file_id(sha),
        part=int(path.stem.split("part")[1][:2]),
        run_number=1,
        tree_cycle=2,
        available_tree_cycles=(1, 2),
        entry_count=row["scan"]["entries"],
        branches=row["schema"],
        producer_revision=row["strings"]["ExecutableGitCommit"],
        config_snapshot=row["strings"]["RunConfigExact"],
        embedded_config_sha256=row["strings"]["RunConfigSha256"],
        config_hash_verification="verified",
        resolved_raw_path=row["strings"]["ResolvedRawInputPath"],
    )


def segment_from_audit(source, row):
    first, last = row["scan"]["first_ttt"], row["scan"]["last_ttt"]
    return Segment(
        segment_id=segment_id(
            source.input_fingerprint.sha256, "phys_tree", 2, 0, source.entry_count
        ),
        file_sha256=source.input_fingerprint.sha256,
        file_id=source.file_id,
        tree_cycle=2,
        entry_start=0,
        entry_stop=source.entry_count,
        first_ttt=first,
        last_ttt=last,
        elapsed_ns=(last - first) * 8,
        boundary_reason="dataset_start" if source.part == 1 else "part_restart",
    )


def batches(source, segment, chunk=100_000):
    with uproot.open(source.input_fingerprint.path) as file:
        tree = file[f"{source.tree_name};{source.tree_cycle}"]
        names = [key for key in SCALAR_DTYPES if key not in ("entry_index", "local_ns")]
        for start in range(0, source.entry_count, chunk):
            stop = min(start + chunk, source.entry_count)
            a = tree.arrays(names, entry_start=start, entry_stop=stop, library="np")
            assert np.all(a["SyncTime_TTT"] >= segment.first_ttt)
            a["entry_index"] = np.arange(start, stop, dtype=np.int64)
            a["local_ns"] = ((a["SyncTime_TTT"] - np.uint64(segment.first_ttt)) * 8).astype(
                np.int64
            )
            yield ColumnBatch(
                segment,
                start,
                stop,
                {key: np.asarray(a[key], dtype=dtype) for key, dtype in SCALAR_DTYPES.items()},
            )


def feature_validation(source, segment, row, config, builder):
    counts = [
        dict(
            short_charge_unequal=0,
            nonfinite=0,
            charge_nonpositive=0,
            negative_peak_time=0,
            height_gt30=0,
            height_gt123=0,
            height_gt500=0,
            low_rail_proxy=0,
        )
        for _ in range(4)
    ]
    samples = [
        {key: [] for key in ("Charge", "PulseHeight", "Baseline", "PulseStart_T0")}
        for _ in range(4)
    ]
    qc_counts = {}
    dq = DQAccumulator(builder, config)
    outputs = []
    for batch in batches(source, segment):
        a = batch.columns
        result = builder.build_batch(batch, config)
        dq.update(batch)
        for value, count in zip(
            *np.unique(result.columns["main_quality_mask"], return_counts=True), strict=True
        ):
            qc_counts[str(value)] = qc_counts.get(str(value), 0) + int(count)
        # Save small selected points for cross-chunk parity, not all features.
        positions = np.flatnonzero(a["entry_index"] % 10007 == 0)
        outputs.extend(
            (
                int(a["entry_index"][i]),
                {
                    k: result.columns[k][i].item()
                    for k in ("qsum_adc_sample", "main_quality_mask", "signal_ch2", "signal_ch3")
                },
            )
            for i in positions
        )
        sampled = a["entry_index"] % 101 == 0
        for ch in range(4):
            q, s, h, b, p = [
                a[f"{key}_CH{ch}"]
                for key in ("Charge", "ShortCharge", "PulseHeight", "Baseline", "PulseStart_T0")
            ]
            checks = dict(
                short_charge_unequal=s != q,
                nonfinite=~np.isfinite(np.stack([q, s, h, b, p])).all(axis=0),
                charge_nonpositive=q <= 0,
                negative_peak_time=p < 0,
                height_gt30=h > 30,
                height_gt123=h > 123,
                height_gt500=h > 500,
                low_rail_proxy=b - h <= 1,
            )
            for name, mask in checks.items():
                counts[ch][name] += int(mask.sum())
            for key in samples[ch]:
                samples[ch][key].append(a[f"{key}_CH{ch}"][sampled])
    compared = 0
    for ch in range(4):
        expected = row["scan"]["feature_scan"]["channels"][ch]
        for key, actual in counts[ch].items():
            assert actual == expected[key], (source.part, ch, key, actual, expected[key])
            compared += 1
        for key, label in [
            ("Charge", "charge"),
            ("PulseHeight", "height"),
            ("Baseline", "baseline"),
            ("PulseStart_T0", "peak_time"),
        ]:
            quantiles = np.quantile(np.concatenate(samples[ch][key]), PROBS, method="lower")
            np.testing.assert_allclose(
                quantiles, expected[f"{label}_quantiles"], atol=1e-6, rtol=1e-10
            )
            counts[ch][f"{label}_quantiles"] = quantiles.tolist()
            compared += 7
    by_entry = dict(outputs)
    matched = 0
    for batch in batches(source, segment, 65537):
        result = builder.build_batch(batch, config)
        for i in np.flatnonzero(batch.columns["entry_index"] % 10007 == 0):
            entry = int(batch.columns["entry_index"][i])
            assert by_entry[entry] == {k: result.columns[k][i].item() for k in by_entry[entry]}
            matched += 1
    return dict(
        part=source.part,
        entries=source.entry_count,
        channels=counts,
        inspection_checks=compared,
        chunk_parity_sampled_records=matched,
        main_quality_mask_counts=qc_counts,
        dq=dq.snapshot(),
    )


def waveform_validation(source, segment, acquisition):
    path = OLD / f"audit/day4_part{source.part:02d}_raw_validation.npz"
    with np.load(path, allow_pickle=False) as cache:
        entries = cache["entry"]
    chosen_rows = np.linspace(0, len(entries) - 1, 8, dtype=int)
    chosen = {int(entries[i]): int(i) for i in chosen_rows}
    records = {}
    for batch in batches(source, segment):
        for entry in chosen:
            if batch.entry_start <= entry < batch.entry_stop:
                record = record_from_batch(batch, entry - batch.entry_start, run_number=1)
                records[record.source.source_id] = record
    provider = WaveformProvider(records.__getitem__, (source,), acquisition)
    absent = provider.locate(next(iter(records)))
    assert absent.status == "missing"
    provider.register_cache(
        artifact_for(path, rows=len(entries)),
        tuple(records.values()),
        entries=[chosen[r.source.entry_index] for r in records.values()],
        historical_source_sha256=source.input_fingerprint.sha256,
    )
    verified = []
    for source_id, record in records.items():
        lookup = provider.locate(source_id)
        assert lookup.status == "available", lookup.reason
        assert provider.read(lookup).shape == (4, 1030)
        verified.append(
            {
                "entry": record.source.entry_index,
                "source_id": source_id,
                "lookup_id": lookup.lookup_id,
            }
        )
    return dict(
        part=source.part,
        cache_sha256=file_sha256(path),
        stored_rows=len(entries),
        verified_selected_waveforms=verified,
        missing_raw_path_pass=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "docs/handoff/S02_validation.json")
    args = parser.parse_args()
    started = time.monotonic()
    audit = json.loads((ROOT / "docs/inspection/day4_inventory.json").read_text())["files"]
    sources = [source_from_audit(row) for row in audit]
    segments = [segment_from_audit(source, row) for source, row in zip(sources, audit, strict=True)]
    config = AnalysisConfig.read_json(ROOT / "tests/fixtures/s00/config.json").validated_replace(
        profile_name="S02_DAY4_scalar_diagnostics_30ADC",
        notes=("30 ADC is an exploratory diagnostic threshold, not a validated noise cut.",),
    )
    historical = LegacyInputs(
        artifact_for(OLD / "day4/input_metadata.json"),
        artifact_for(OLD / "audit/input_manifest.json"),
        sources,
        historical_data_root=DATA,
    )
    result = {
        "scope": "S02 only; no new candidate selection or complete RAW validation",
        "config": config.model_dump(mode="json"),
        "config_hash": config.fingerprint(),
        "source_files": [s.model_dump(mode="json") for s in sources],
        "features": [],
        "legacy_tags": [],
        "waveforms": [],
    }
    for source, segment, row in zip(sources, segments, audit, strict=True):
        acquisition = AcquisitionSettings.from_metadata(
            parameters=row["parameters"],
            strings=row["strings"],
            hardware=row["run_metadata"]["hardware"],
        )
        builder = FeatureBuilder(acquisition)
        if source.part in (1, 29, 58):
            result["features"].append(feature_validation(source, segment, row, config, builder))
        if source.part in (1, 15, 30, 45, 58):
            result["waveforms"].append(waveform_validation(source, segment, acquisition))
        stem = Path(source.input_fingerprint.path).stem
        cache_base = OLD / "day4/coincident_veto/tag_cache"
        cache = LegacyTagCache(
            artifact_for(cache_base / (stem + ".npz"), rows=source.entry_count),
            artifact_for(cache_base / (stem + ".json")),
            historical,
            source,
            batches(source, segment),
            channel_csv=artifact_for(cache_base / (stem + "_new_channel_tags.csv")),
        )
        result["legacy_tags"].append(
            {
                "part": source.part,
                "rows": source.entry_count,
                "tag30": int(cache.arrays["tag30"].sum()),
                "tag123": int(cache.arrays["tag123"].sum()),
                "ch2_tag123": int(cache.channels123[2].sum()),
                "ch3_tag123": int(cache.channels123[3].sum()),
                "dependency_hash": cache.dependency_hash,
                "raw_revalidated": cache.raw_revalidated,
            }
        )
        print(
            f"part {source.part:02d}: source hash, legacy rows/TTT and ch2/ch3 30/123 verified",
            flush=True,
        )
    result["legacy_tag30_total"] = sum(r["tag30"] for r in result["legacy_tags"])
    assert result["legacy_tag30_total"] == 7_465_631
    candidate_artifact = artifact_for(
        OLD / "day4/coincident_veto/veto200_forward_candidates_npe.npz", rows=235987
    )
    definition_path = OLD / "day4/coincident_veto/selection_definitions.json"
    definition = (
        "Historical veto200 forward: main Q>0,height>=123 ADC,no rail,|dt_peak|<=20ns,"
        "valid peak/gate; Qp[2000,60000),Qd[10000,100000) ADC_sample; |asym|<1; "
        "dt[10000,200000)ns; since_tag>200000ns; prompt at least 11ms before part end; "
        "all pairs, isolated column is descriptive; NPE nominal gain=1e7. "
        "Definition artifact SHA256=" + file_sha256(definition_path)
    )
    count = 0
    chosen = []
    for candidate in iter_candidates(
        candidate_artifact, historical, selection_definition=definition
    ):
        if count % 10007 == 0:
            chosen.append(candidate)
        count += 1
    assert count == 235987
    for candidate in chosen:
        source = historical.sources[candidate.prompt.file_sha256]
        with uproot.open(source.input_fingerprint.path) as file:
            tree = file["phys_tree;2"]
            p = tree["SyncTime_TTT"].array(
                entry_start=candidate.prompt.entry_index,
                entry_stop=candidate.prompt.entry_index + 1,
                library="np",
            )[0]
            d = tree["SyncTime_TTT"].array(
                entry_start=candidate.delayed.entry_index,
                entry_stop=candidate.delayed.entry_index + 1,
                library="np",
            )[0]
            assert (int(d) - int(p)) * 8 == candidate.dt_ns
    result["legacy_candidates"] = {
        "rows_imported": count,
        "sampled_ttt_matches": len(chosen),
        "artifact_sha256": candidate_artifact.sha256,
        "selection_definition": definition,
        "sample_pairs": [
            dict(
                pair_id=c.pair_id,
                prompt=c.prompt.model_dump(),
                delayed=c.delayed.model_dump(),
                dt_ns=c.dt_ns,
            )
            for c in chosen
        ],
    }
    result["raw_paths_present"] = sum(Path(s.resolved_raw_path).is_file() for s in sources)
    result["runtime_s"] = time.monotonic() - started
    result["peak_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    result["status"] = "passed"
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(
        json.dumps(
            {k: result[k] for k in ("status", "legacy_tag30_total", "runtime_s", "peak_rss_mib")}
        )
    )


if __name__ == "__main__":
    main()
