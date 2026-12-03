#!/usr/bin/env python3
"""One-time migration audit against the frozen 2026-10-07 truck/source analysis.

No fitting or input mutation. Requires explicit paths to the historical artifacts.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from ibd_analysis.features.pulse import extract_pulses, source_response
from ibd_analysis.io.cache import sha256_file
from ibd_analysis.jobs.access import open_result, pair_details
from ibd_analysis.jobs.truck import truck_profile


def compare_field(result, old, pulse_cache, capture):
    value = open_result(result)
    files = {f["file_id"]: f for f in value["manifest"]["files"]}
    inventory = {r["file"]: r for r in json.loads((capture / "inventory.json").read_text())}
    actual = pq.read_table(result / "candidates.parquet").to_pylist()
    rows = []
    for binding_path in sorted((result / "segments").glob("*/binding.json")):
        binding = json.loads(binding_path.read_text())
        seg = binding["provenance"]["segment"]
        source = files[seg["file_id"]]
        stem = Path(source["input_fingerprint"]["path"]).stem
        reference = inventory[stem + ".root"]
        assert source["input_fingerprint"]["sha256"] == reference["root_sha256"]
        wave = {}
        paths = (
            [old / (stem + ".npz"), pulse_cache / ("wave_" + stem + ".npz")]
            if reference["reused"]
            else [capture / "cache" / (stem + ".npz")]
        )
        for path in paths:
            with np.load(path, allow_pickle=False) as data:
                wave.update({k: data[k] for k in data.files})
        table = pq.read_table(Path(binding["feature_cache"]) / "records.parquet")
        a = {k: table[k].to_numpy() for k in table.column_names}
        q = wave["q220"].astype(float)
        charge = np.sqrt(np.maximum(q[:, 0], 0) * np.maximum(q[:, 1], 0))
        good = wave["good220"] & (q > 0).all(1)
        with np.errstate(divide="ignore", invalid="ignore"):
            psd = (1 - wave["q40"].astype(float) / q).mean(1)
        np.testing.assert_array_equal(a["charge_adc_sample"], charge)
        np.testing.assert_array_equal(a["main_pass"], good)
        np.testing.assert_array_equal(a["psd_mean"][good], psd[good])
        previous = pq.read_table(
            capture / "gamma_capture_candidates.parquet", filters=[("file", "=", stem + ".root")]
        ).to_pylist()
        old_pairs = {(r["prompt_entry"], r["delayed_entry"]) for r in previous}
        new_pairs = {
            (r["prompt"]["entry_index"], r["delayed"]["entry_index"])
            for r in actual
            if r["prompt"]["file_id"] == source["file_id"]
        }
        # Historical 60s block edges differ from the integrated full-segment selector.
        # Record differences rather than silently forcing parity by changing cuts.
        rows.append(
            dict(
                file=stem + ".root",
                records=len(charge),
                main_quality_count=int(good.sum()),
                charge_all_records_exact=True,
                psd_quality_records_exact=True,
                main_quality_exact=True,
                old_count=len(old_pairs),
                new_count=len(new_pairs),
                common=len(old_pairs & new_pairs),
                new_only=sorted(new_pairs - old_pairs),
                old_only=sorted(old_pairs - new_pairs),
            )
        )
    if actual:
        details = pair_details(result, actual[0]["pair_id"])
        assert all(
            d["lookup"]["kind"] == "root_waveform" and d["lookup"]["status"] == "available"
            for d in details
        )
    return rows


def compare_sources(raw_directory, cache):
    stems = dict(
        background="without_PE_background_run001",
        Cs="without_PE_Cs137_10min_run002",
        Ba133="without_PE_Ba133_10min_run006",
        Co60="without_PE_Co60_10min_run007",
        AmBe="without_PE_AmBe_10min_run008",
        Cf="without_PE_Cf_10min_run009",
    )
    model = truck_profile().psd
    reports = []
    for name, stem in stems.items():
        raw = raw_directory / (stem + ".dat")
        meta = json.loads((raw_directory / (stem + ".dat.run.json")).read_text())
        # Verify every source byte, even though pulse comparisons sample three blocks.
        assert sha256_file(raw) == meta["raw_output_sha256"]
        length = meta["hardware"]["record_length"]
        mask = meta["hardware"]["record_mask"]
        dtype = np.dtype(
            [
                ("ttt", "<u8"),
                ("id", "<u4"),
                ("length", "<u4"),
                ("mask", "<u2"),
                ("pattern", "<u2"),
                ("counter", "<u4"),
                ("wave", "<u2", (mask.bit_count(), length)),
            ]
        )
        assert dtype.itemsize == meta["raw_event_bytes"]
        records = np.memmap(raw, dtype=dtype, mode="r")
        assert len(records) == meta["recorded_events"]
        with np.load(cache / (name + ".npz"), allow_pickle=False) as old:
            indices = np.unique(
                np.concatenate(
                    [
                        np.arange(start, min(start + 4096, len(records)))
                        for start in (0, len(records) // 2, max(0, len(records) - 4096))
                    ]
                )
            )
            pulse = extract_pulses(records["wave"][indices, :2])
            assert np.array_equal(records["ttt"][indices], old["ttt"][indices])
            np.testing.assert_array_equal(pulse["q220"], old["q220"][indices])
            q = old["q220"][indices].astype(float)
            good = old["good220"][indices] & (q > 0).all(1)
            np.testing.assert_array_equal(pulse["q40"][good], old["q40"][indices][good])
            changed = (pulse["q40"] != old["q40"][indices]).any(1)
            # The old Q40 helper repeated edge samples outside the waveform. The
            # integrated DSP zeroes unavailable samples and rejects clipped gates.
            assert not np.any(changed & pulse["gate_valid"].all(1))
            invalid_gate_differences = int(changed.sum())
            with np.errstate(divide="ignore", invalid="ignore"):
                psd = (1 - old["q40"][indices].astype(float) / q).mean(1)
            np.testing.assert_array_equal(pulse["psd_mean"][good], psd[good])
            score, gamma, selected = source_response(pulse["charge"], pulse["psd_mean"], model)
        reports.append(
            dict(
                source=name,
                total_records=len(records),
                raw_sha256_verified=True,
                compared_waveforms=len(indices),
                q220_exact=True,
                q40_quality_records_exact=True,
                q40_invalid_gate_difference_count=invalid_gate_differences,
                psd_quality_records_exact=True,
                sampled_gamma_count=int((good & gamma).sum()),
                sampled_delayed_role_count=int((good & selected).sum()),
            )
        )
        print(name, len(indices), "waveforms match", flush=True)
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "result",
        "old-truck-cache",
        "pulse-cache",
        "capture",
        "source-directory",
        "output",
    ):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    output = dict(
        field=compare_field(args.result, args.old_truck_cache, args.pulse_cache, args.capture),
        sources=compare_sources(args.source_directory, args.pulse_cache),
        interpretation="Migration parity; not IBD physics efficiency validation",
    )
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(output["field"], indent=2))


if __name__ == "__main__":
    main()
