"""Read all DAY4 ROOT files directly with Uproot; independent integer checks."""

import hashlib
import json
import math
import resource
import time
from pathlib import Path

import numpy as np
import uproot

from ibd_analysis.contracts import DatasetManifest
from ibd_analysis.jobs.spec import RunSpec, code_snapshot

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path("/home/sgwon/MD/results/ibd/gui/S07")


def main():
    started = time.monotonic()
    manifest = DatasetManifest.read_json(ROOT / "docs/handoff/S01_artifacts/manifest.json")
    known = {f.input_fingerprint.path: f for f in manifest.files}
    paths = sorted(Path("/home/sgwon/MD/data/field_test/DAY4").glob("*_prod.root"))
    assert set(map(str, paths)) == set(known)
    reports = []
    previous = None
    resets = 0
    for path in paths:
        source = known[str(path)]
        with path.open("rb") as handle:
            sha = hashlib.file_digest(handle, "sha256").hexdigest()
        assert sha == source.input_fingerprint.sha256
        with uproot.open(path) as root:
            tree = root["phys_tree;2"]
            cycles = sorted(
                int(k.split(";")[-1]) for k in root.keys() if k.startswith("phys_tree;")
            )
            assert cycles == [1, 2]
            assert len(tree.keys()) == 46
            assert tree.num_entries == source.entry_count
            metadata_text, config_text = str(root["RunMetadata"]), str(root["RunConfigExact"])
            assert hashlib.sha256(metadata_text.encode()).hexdigest() == str(
                root["RunMetadataSha256"]
            )
            assert hashlib.sha256(config_text.encode()).hexdigest() == str(root["RunConfigSha256"])
            meta = json.loads(metadata_text)
            hw = meta["hardware"]
            expected = dict(
                trigger_time_tag_raw_lsb_ns=8,
                trigger_time_tag_observable_resolution_ns=16,
                adc_sample_period_ns=2,
                waveform_dsp_schema=3,
                dsp_charge_window_pre_ns=20,
                dsp_charge_window_post_ns=40,
                dsp_charge_window_samples=30,
                dsp_short_charge_semantics="alias_of_charge",
                dsp_pulse_time_semantics="polarity_corrected_peak_sample",
                self_trigger_mask=3,
                pair_logic="AND",
                global_trigger_mask_readback=1,
                record_mask=15,
                record_length=1030,
                dead_time_measurement_available=False,
            )
            assert all(hw[k] == v for k, v in expected.items())
            assert root["TriggerTimeTagRawLsb_ns"].member("fVal") == 8
            assert root["TriggerTimeTagObservableResolution_ns"].member("fVal") == 16
            a = tree.arrays(
                ["SyncTime_TTT", "EventID", "BoardEventCounter", "ChannelMask", "RecordLength"],
                library="np",
            )
            t = a["SyncTime_TTT"]
            first, last = int(t[0]), int(t[-1])
            # Compare BEFORE unsigned subtraction. Count time differences as integers.
            assert np.all(t[1:] > t[:-1])
            diff = t[1:] - t[:-1]
            assert np.array_equal(a["EventID"], np.arange(len(t)))
            assert np.all((np.diff(a["BoardEventCounter"].astype(np.int64)) % 2**24) == 1)
            assert np.all(a["ChannelMask"] == 15) and np.all(a["RecordLength"] == 1030)
            elapsed = (last - first) * 8
            assert math.isclose(
                root["RealTime_sec"].member("fVal"), elapsed / 1e9, rel_tol=0, abs_tol=1e-8
            )
            assert np.gcd.reduce(diff) == 2
            if previous is not None:
                resets += first < previous
            previous = last
            segment = next(s for s in manifest.segments if s.file_id == source.file_id)
            assert (first, last, elapsed) == (
                segment.first_ttt,
                segment.last_ttt,
                segment.elapsed_ns,
            )
            raw = str(root["ResolvedRawInputPath"])
            assert not Path(raw).exists()
            reports.append(
                dict(
                    part=source.part,
                    path=str(path),
                    sha256=sha,
                    tree="phys_tree;2",
                    entries=len(t),
                    first_ttt=first,
                    last_ttt=last,
                    elapsed_ns=elapsed,
                    gcd_counts=int(np.gcd.reduce(diff)),
                    metadata=expected,
                    producer_sha256=str(root["ExecutableSha256"]),
                    producer_commit=str(root["ExecutableGitCommit"]),
                    raw_path=raw,
                    raw_exists=False,
                )
            )
    entries = sum(r["entries"] for r in reports)
    elapsed = sum(r["elapsed_ns"] for r in reports)
    assert (
        len(reports) == 58 and entries == 31336798 and resets == 57 and elapsed == 208743099596752
    )
    report = dict(
        status="pass",
        files=reports,
        count=58,
        entries=entries,
        resets=resets,
        elapsed_ns=elapsed,
        elapsed_s=elapsed / 1e9,
        expected=dict(count=58, entries=31336798, resets=57, elapsed_ns=208743099596752),
        integer_tolerance=0,
        metadata_elapsed_tolerance_s=1e-8,
        manifest_hash=manifest.fingerprint(),
        seconds=time.monotonic() - started,
        peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
    )
    (ROOT / "docs/validation/S07_day4_inventory.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    OUTPUT.mkdir(parents=True, exist_ok=True)
    inputs = OUTPUT / "inputs"
    inputs.mkdir(exist_ok=False)
    old = RunSpec.read_json("/home/sgwon/MD/results/ibd/gui/S06/inputs_release/job_all58.json")
    # Explicitly preserve the frozen exploratory config; no legacy count matching.
    spec = old.validated_replace(
        manifest=manifest,
        code=code_snapshot(),
        scalar_cache=None,
        reuse_s04=None,
        cache_directory=str(ROOT / "cache/S07/cold100000"),
        chunk_entries=100000,
    )
    for name, value in (
        ("all58", spec),
        ("part01", spec.validated_replace(parts=(1,))),
        (
            "all58_chunk65537",
            spec.validated_replace(
                chunk_entries=65537, cache_directory=str(ROOT / "cache/S07/cold65537")
            ),
        ),
        (
            "part01_chunk65537",
            spec.validated_replace(
                parts=(1,),
                chunk_entries=65537,
                cache_directory=str(ROOT / "cache/S07/part01_cold65537"),
            ),
        ),
    ):
        (inputs / f"job_{name}.json").write_text(value.to_json() + "\n")
    (inputs / "config.json").write_text(spec.config.to_json() + "\n")
    (inputs / "background_config.json").write_text(spec.background.to_json() + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "files"}))


if __name__ == "__main__":
    main()
