"""Full provenance-matched legacy F/ID check and independent R/off-time audit.

The product supports legacy FORWARD selection only. Reverse and off-time here
are a read-only S07 reconstruction of the documented historical definitions.
"""

import hashlib
import json
import resource
import time
from pathlib import Path

import numpy as np
import uproot

from ibd_analysis.background.artifacts import prepared_columns
from ibd_analysis.background.core import finish_graph, pair_indices
from ibd_analysis.contracts import ColumnBatch, DatasetManifest
from ibd_analysis.features import AcquisitionSettings, FeatureBuilder
from ibd_analysis.io.legacy import LegacyInputs, LegacyTagCache, artifact_for
from ibd_analysis.selection.legacy import POLICY, legacy_forward_profile, prepare_legacy_forward
from ibd_analysis.selection.pairs import PairEvaluator
from ibd_analysis.selection.veto import tag_codes

from .oracle import pair_id

ROOT = Path(__file__).resolve().parents[2]
OLD = Path("/home/sgwon/MD/data/field_test/analysis_20260909")
OUTPUT = Path("/home/sgwon/MD/results/ibd/gui/S07/legacy")


def main():
    started = time.monotonic()
    manifest = DatasetManifest.read_json(ROOT / "docs/handoff/S01_artifacts/manifest.json")
    cfg = legacy_forward_profile()
    inputs = LegacyInputs(
        artifact_for(OLD / "day4/input_metadata.json"),
        artifact_for(OLD / "audit/input_manifest.json"),
        manifest.files,
        historical_data_root=OLD.parent,
    )
    old_path = OLD / "day4/coincident_veto/veto200_forward_candidates_npe.npz"
    with np.load(old_path, allow_pickle=False) as f:
        old = f["candidates"]
    assert old.shape == (235987, 11) and np.isfinite(old).all()
    assert np.array_equal(old[:, :5], old[:, :5].astype(np.int64))
    OUTPUT.mkdir(parents=True, exist_ok=False)
    reports = []
    for source, seg in zip(manifest.files, manifest.segments, strict=True):
        tick = time.monotonic()
        with uproot.open(source.input_fingerprint.path) as root:
            a = root["phys_tree;2"].arrays(
                ["EventID", "SyncTime_TTT", "ChannelMask", "RecordLength", "BoardEventCounter"]
                + [
                    f"{b}_CH{ch}"
                    for ch in range(4)
                    for b in ("Charge", "ShortCharge", "PulseHeight", "Baseline", "PulseStart_T0")
                ],
                library="np",
            )
            meta = json.loads(str(root["RunMetadata"]))
        a["EventID"] = a["EventID"].astype(np.uint64)
        a["local_ns"] = (a["SyncTime_TTT"] - a["SyncTime_TTT"][0]).astype(np.int64) * 8
        a["entry_index"] = np.arange(len(a["local_ns"]), dtype=np.int64)
        raw = ColumnBatch(seg, 0, source.entry_count, a)
        base = OLD / "day4/coincident_veto/tag_cache" / Path(source.input_fingerprint.path).stem
        cache = LegacyTagCache(
            artifact_for(base.with_suffix(".npz"), rows=source.entry_count),
            artifact_for(base.with_suffix(".json")),
            inputs,
            source,
            [raw],
        )
        acq = AcquisitionSettings.from_metadata(
            parameters=source.metadata["parameters"],
            strings=source.metadata["strings"],
            hardware=meta["hardware"],
        )
        prepared = prepare_legacy_forward(
            raw, FeatureBuilder(acq, legacy_signals=cache), source=source
        )
        records = prepared_columns(prepared)
        records["tag"] = tag_codes(records["signal_ch2"], records["signal_ch3"])
        ev = PairEvaluator(records, seg, cfg, policy=POLICY)
        p, d = pair_indices(records["local_ns"], cfg)
        _, mask, ctx, extra = ev.evaluate_indices(p, d)
        mask, _ = finish_graph(mask, p, d, len(records["local_ns"]), cfg)
        actual = {
            (int(x), int(y)): int(z)
            for x, y, z in zip(p[mask == 0], d[mask == 0], extra[mask == 0], strict=True)
        }
        fi = inputs.index_for_source(source)
        expected_rows = old[old[:, 0] == fi]
        expected = {(int(r[1]), int(r[2])): bool(r[4]) for r in expected_rows}
        assert set(actual) == set(expected), (
            source.part,
            len(actual),
            len(expected),
            set(actual) ^ set(expected),
        )
        assert all((n == 0) == expected[pd] for pd, n in actual.items())
        # Independent reference uses original source coordinates for ALL controls;
        # no shifted veto/isolated policy from the new profile is imported.
        t = a["local_ns"]
        q0, q1 = a["Charge_CH0"], a["Charge_CH1"]
        q = q0 + q1
        good = np.isfinite(q) & (q0 > 0) & (q1 > 0) & (np.abs((q0 - q1) / q) < 1)
        peak_min = 2 * meta["hardware"]["dsp_baseline_samples"] + 20
        for ch in (0, 1):
            h, b, peak = a[f"PulseHeight_CH{ch}"], a[f"Baseline_CH{ch}"], a[f"PulseStart_T0_CH{ch}"]
            good &= (h >= 123) & (b - h > 1) & (peak >= peak_min) & (peak <= 2020)
        good &= np.abs(a["PulseStart_T0_CH0"] - a["PulseStart_T0_CH1"]) <= 20
        tags = cache.arrays["tag30"]
        assert np.array_equal(tags, cache.arrays["ch2_tag30"] | cache.arrays["ch3_tag30"])
        mu = t[tags]
        preceding = np.searchsorted(mu, t, side="right") - 1
        no_recent = (preceding < 0) | (t - mu[np.maximum(0, preceding)] > 200000)
        prompt = np.flatnonzero(
            good & no_recent & (q >= 2000) & (q < 60000) & (t >= 11000000) & (t <= t[-1] - 11000000)
        )
        delayed = np.flatnonzero(good & no_recent & (q >= 10000) & (q < 100000))
        pt, dt = t[prompt], t[delayed]
        lo = np.searchsorted(dt, pt + 10000, side="left")
        hi = np.searchsorted(dt, pt + 200000, side="left")
        forward = {
            (int(x), int(y))
            for x, left_bound, h in zip(prompt, lo, hi, strict=True)
            for y in delayed[left_bound:h]
        }
        assert forward == set(actual)
        reverse = int(
            (
                np.searchsorted(dt, pt - 10000, side="right")
                - np.searchsorted(dt, pt - 200000, side="right")
            ).sum()
        )
        off_forward = []
        off_reverse = []
        for k in range(1, 11):
            off_forward.append(
                int(
                    (
                        np.searchsorted(dt, pt + k * 1000000 + 200000, side="left")
                        - np.searchsorted(dt, pt + k * 1000000 + 10000, side="left")
                    ).sum()
                )
            )
            off_reverse.append(
                int(
                    (
                        np.searchsorted(dt, pt - k * 1000000 - 10000, side="right")
                        - np.searchsorted(dt, pt - k * 1000000 - 200000, side="right")
                    ).sum()
                )
            )
        # IDs are calculated independently of the production ID helper, then
        # compared through full ordered source coordinates, not row positions.
        ids = sorted(pair_id(seg.file_sha256, x, y) for x, y in actual)
        assert len(set(ids)) == len(ids)
        np.savez_compressed(
            OUTPUT / f"part{source.part:02d}.npz",
            source_pairs=np.array(sorted(actual), dtype=np.int64),
            source_pair_ids=np.array(ids),
        )
        reports.append(
            dict(
                part=source.part,
                file_index=fi,
                source_sha256=seg.file_sha256,
                tag30=int(tags.sum()),
                forward=len(actual),
                reverse=reverse,
                off_forward=off_forward,
                off_reverse=off_reverse,
                isolated_annotation=sum(expected.values()),
                all_forward_source_ids_match=True,
                pair_id_sha256=hashlib.sha256("\n".join(ids).encode()).hexdigest(),
                legacy_dependency=cache.dependency_hash,
                tag_artifact=cache.artifact.model_dump(mode="json"),
                raw_revalidated=cache.raw_revalidated,
                seconds=time.monotonic() - tick,
            )
        )
        print(json.dumps({k: v for k, v in reports[-1].items() if k != "tag_artifact"}), flush=True)
    totals = dict(
        tag30=sum(r["tag30"] for r in reports),
        forward=sum(r["forward"] for r in reports),
        reverse=sum(r["reverse"] for r in reports),
        off_forward_sum=sum(sum(r["off_forward"]) for r in reports),
        isolated=sum(r["isolated_annotation"] for r in reports),
    )
    totals["A"] = totals["off_forward_sum"] / 10
    assert totals == dict(
        tag30=7465631,
        forward=235987,
        reverse=231903,
        off_forward_sum=1603162,
        isolated=182241,
        A=160316.2,
    ), totals
    report = dict(
        status="pass",
        parts=reports,
        totals=totals,
        config=cfg.model_dump(mode="json"),
        config_hash=cfg.fingerprint(),
        historical_candidate_artifact=artifact_for(old_path).model_dump(mode="json"),
        raw_revalidation="not_run_missing_full_RAW",
        product_scope="legacy forward only; R/off reconstructed independently for S07",
        reverse_off_source_id_comparison="not_run_no_historical_row_tables",
        seconds=time.monotonic() - started,
        peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
    )
    (ROOT / "docs/validation/S07_day4_legacy.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
