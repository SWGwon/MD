"""Bind an actual new-profile candidate to a historical two-sided waveform."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import uproot

from ibd_analysis.contracts import DatasetManifest, SourceEventRef
from ibd_analysis.io.legacy import artifact_for
from ibd_analysis.jobs.access import WaveformBinding, WaveformLinks

from .oracle import pair_id

ROOT = Path(__file__).resolve().parents[2]
BASE = Path("/home/sgwon/MD/results/ibd/gui/S07")
OLD = Path("/home/sgwon/MD/data/field_test/analysis_20260909")


def main():
    manifest = DatasetManifest.read_json(ROOT / "docs/handoff/S01_artifacts/manifest.json")
    source = manifest.files[0]
    with np.load(BASE / "oracle/part01.npz") as f:
        accepted = {tuple(map(int, row[:2])) for row in f["pairs"] if row[2] == 0}
    path = OLD / "audit/day4_candidate_raw_sample.npz"
    artifact = artifact_for(path, rows=400)
    with np.load(path, allow_pickle=False) as f:
        candidates = f["candidates"]
        matches = [
            i for i, r in enumerate(candidates) if r[0] == 2 and (int(r[1]), int(r[2])) in accepted
        ]
        row = matches[0]
        candidate = candidates[row]
        wave = f["waveform"][row].copy()
    entries = tuple(int(v) for v in candidate[1:3])
    old_manifest = json.loads((OLD / "day4/input_metadata.json").read_text())
    historical = json.loads((OLD / "audit/input_manifest.json").read_text())
    historical_row = next(r for r in historical if r["file"] == old_manifest[2]["file"])
    assert historical_row["sha256"] == source.input_fingerprint.sha256
    comparisons = []
    ttt = []
    with uproot.open(source.input_fingerprint.path) as root:
        tree = root["phys_tree;2"]
        assert json.loads(str(root["RunMetadata"]))["hardware"]["dsp_baseline_samples"] == 411
        for side, entry in enumerate(entries):
            a = tree.arrays(entry_start=entry, entry_stop=entry + 1, library="np")
            ttt.append(int(a["SyncTime_TTT"][0]))
            for ch in range(4):
                samples = list(map(int, wave[side, ch]))
                baseline = sum(samples[:411]) / 411
                peak = samples.index(min(samples))
                charge = math.fsum(
                    baseline - samples[j]
                    for j in range(max(0, peak - 10), min(len(samples), peak + 20))
                )
                expected = dict(
                    Baseline=baseline,
                    Charge=charge,
                    ShortCharge=charge,
                    PulseHeight=baseline - samples[peak],
                    PulseStart_T0=peak * 2,
                )
                for field, value in expected.items():
                    measured = float(a[f"{field}_CH{ch}"][0])
                    assert math.isclose(measured, value, abs_tol=1e-7, rel_tol=1e-12)
                    comparisons.append(
                        dict(
                            side=side,
                            entry=entry,
                            channel=ch,
                            field=field,
                            root=measured,
                            independent=value,
                            difference=measured - value,
                        )
                    )
    assert (ttt[1] - ttt[0]) * 8 == int(candidate[3])
    links = WaveformLinks(
        caches=tuple(
            WaveformBinding(
                source=SourceEventRef.create(source.input_fingerprint.sha256, 2, entry),
                artifact=artifact,
                row=row,
                side=side,
            )
            for side, entry in enumerate(entries)
        )
    )
    binding = BASE / "inputs_final/candidate_waveforms.json"
    binding.write_text(links.to_json() + "\n")
    report = dict(
        status="pass",
        part=1,
        entries=entries,
        pair_id=pair_id(source.input_fingerprint.sha256, *entries),
        source_sha256=source.input_fingerprint.sha256,
        cache=artifact.model_dump(mode="json"),
        cache_row=row,
        shape=list(wave.shape),
        sample_sha256=hashlib.sha256(wave.tobytes()).hexdigest(),
        comparisons=comparisons,
        tolerance=dict(atol=1e-7, rtol=1e-12),
        raw_header_revalidated=False,
        binding=str(binding),
    )
    (ROOT / "docs/validation/S07_candidate_waveform.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps({k: v for k, v in report.items() if k != "comparisons"}))


if __name__ == "__main__":
    main()
