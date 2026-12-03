"""Independent DAY4 oracle comparison and strict decoded GUI/CLI parity."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import uproot

from ibd_analysis.jobs.access import open_result

from .oracle import digest

ROOT = Path(__file__).resolve().parents[2]
BASE = Path("/home/sgwon/MD/results/ibd/gui/S07")
SCIENCE = (
    "exposure",
    "backgrounds",
    "blocks",
    "uncertainty",
    "shift_normalizations",
    "opportunity_s2",
    "rate_weighted_opportunities",
    "geometric_alpha",
    "alpha_uncertainty",
    "alpha_total_uncertainty",
    "alpha_model_systematic_uncertainty",
)


def read(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def science_result(value):
    value = json.loads(json.dumps(value))
    # The sidecar records the distinct cache directory. Its own verified SHA
    # consequently differs; this is provenance, not a statistical tolerance.
    for bg in value["backgrounds"]:
        bg.pop("artifact", None)
    return value


def strict_parity(a, b):
    av, bv = open_result(a), open_result(b)
    assert av["manifest"] == bv["manifest"]
    assert science_result(av["result"]) == science_result(bv["result"])
    for key in SCIENCE:
        assert av["background"][key] == bv["background"][key], key
    assert sha(a / "candidates.parquet") == sha(b / "candidates.parquet")
    assert read(a / "index.json")["key"] == read(b / "index.json")["key"]
    return dict(
        first=str(a),
        second=str(b),
        result_exact=True,
        science_exact=True,
        candidate_bytes_exact=True,
        float_tolerance=0,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suffix", default="verified")
    args = parser.parse_args()
    started = time.monotonic()
    whole = BASE / f"all58_cli_{args.suffix}"
    gui = BASE / f"all58_gui_{args.suffix}"
    continuous = BASE / f"part01_cli_{args.suffix}"
    resumed = BASE / f"part01_gui_{args.suffix}_resumed"
    oracle = read(ROOT / "docs/validation/S07_day4_oracle.json")
    result, bg, manifest = (
        read(whole / name) for name in ("result.json", "background.json", "manifest.json")
    )
    parity = [strict_parity(whole, gui), strict_parity(continuous, resumed)]
    ids = pq.read_table(whole / "candidates.parquet", columns=["pair_id"])["pair_id"].to_pylist()
    assert len(set(ids)) == len(ids) == sum(p["accepted"] for p in oracle["parts"])
    expected_ids, reports, reverse_changes = [], [], 0
    for i, (ref, source, seg) in enumerate(
        zip(oracle["parts"], manifest["files"], manifest["segments"], strict=True)
    ):
        a, b = whole / f"segments/{i:03d}", gui / f"segments/{i:03d}"
        assert source["part"] == ref["part"] and seg["file_sha256"] == ref["sha256"]
        with np.load(BASE / f"oracle/part{ref['part']:02d}.npz") as expected:
            rows, accepted_ids = expected["pairs"], expected["accepted_ids"].tolist()
        diagnostic = pq.read_table(a / "selection/diagnostic_pairs.parquet")
        for column, k in (
            ("prompt_entry", 0),
            ("delayed_entry", 1),
            ("failed_mask", 2),
            ("context", 4),
        ):
            np.testing.assert_array_equal(diagnostic[column].to_numpy(), rows[:, k])
        assert diagnostic["multiplicity_extra_count"].to_pylist() == [
            int(x[3]) if x[4] == 0 else None for x in rows
        ]
        selection = read(a / "selection/selection.json")
        for actual, expected in zip(selection["cutflow"][3:], ref["pair_cutflow"], strict=True):
            assert {k: actual[k] for k in expected} == expected
        records = selection["cutflow"][:3]
        assert records[0]["rejected"] == ref["tag_true"] and records[0]["unknown"] == 0
        assert records[1]["passed"] == ref["main_pass"]
        assert records[2]["passed"] == ref["entries"]
        assert selection == read(b / "selection/selection.json")
        assert diagnostic.equals(pq.read_table(b / "selection/diagnostic_pairs.parquet"))
        part_table = pq.read_table(a / "selection/candidates.parquet")
        assert part_table["pair_id"].to_pylist() == accepted_ids
        expected_ids.extend(accepted_ids)
        # Every candidate's raw TTT/Q and literal-contract source ID are checked.
        with uproot.open(source["input_fingerprint"]["path"]) as root:
            raw = root["phys_tree;2"].arrays(
                ["SyncTime_TTT", "Charge_CH0", "Charge_CH1"], library="np"
            )
        t = (raw["SyncTime_TTT"] - raw["SyncTime_TTT"][0]).astype(np.int64) * 8
        q = raw["Charge_CH0"] + raw["Charge_CH1"]
        for candidate in part_table.to_pylist():
            for role in ("prompt", "delayed"):
                src = candidate[role]
                entry = src["entry_index"]
                assert src["file_sha256"] == ref["sha256"]
                assert src["source_id"] == "event:v1:" + digest(
                    ["source-event", 1, ref["sha256"], "phys_tree", 2, entry]
                )
                assert candidate[f"{role}_local_ns"] == int(t[entry])
                assert candidate[f"{role}_qsum_adc_sample"] == float(q[entry])
                assert candidate[f"{role}_energy"]["unit"] == "ADC_sample"
            assert (
                candidate["dt_ns"] == candidate["delayed_local_ns"] - candidate["prompt_local_ns"]
            )
        # Compare decoded feature rows across genuinely different ROOT chunk sizes.
        bindings = [read(path / "binding.json") for path in (a, b)]
        features = [pq.read_table(Path(x["feature_cache"]) / "records.parquet") for x in bindings]
        assert features[0].column_names == features[1].column_names
        for name in features[0].column_names:
            np.testing.assert_array_equal(
                features[0][name].to_numpy(), features[1][name].to_numpy()
            )
        abg = read(a / "background/controls/segment.json")
        bbg = read(b / "background/controls/segment.json")
        for key in ("summary", "exposure", "blocks"):
            assert abg[key] == bbg[key]
        for key, integer in (
            ("elapsed_observed_s", ref["elapsed_ns"]),
            ("observed_veto_excluded_s", ref["veto_union_ns"]),
            ("analysis_exposure_s", ref["analysis_exposure_ns"]),
        ):
            assert round(abg["exposure"][key] * 1e9) == integer
        for name in abg["artifacts"]:
            ta, tb = [
                pq.read_table(path / f"background/controls/{name}.parquet") for path in (a, b)
            ]
            assert ta.equals(tb, check_metadata=False)
        if args.suffix == "verified":
            before = pq.read_table(
                BASE / f"all58_cli_final/segments/{i:03d}/background/controls/reverse.parquet"
            )
            after = pq.read_table(a / "background/controls/reverse.parquet")
            for name in before.column_names:
                if name in ("base_failed_mask", "failed_mask"):
                    old = before[name].to_numpy()
                    swapped = (
                        (old & np.uint16(4095 - 8 - 16)) | ((old & 8) << 1) | ((old & 16) >> 1)
                    )
                    np.testing.assert_array_equal(after[name].to_numpy(), swapped)
                    if name == "failed_mask":
                        reverse_changes += int((swapped != old).sum())
                else:
                    assert before[name].equals(after[name]), name
        if i == 0:
            alone = continuous / "segments/000"
            assert part_table.equals(pq.read_table(continuous / "candidates.parquet"))
            assert selection == read(alone / "selection/selection.json")
            single_bg = read(alone / "background/controls/segment.json")
            for key in ("summary", "exposure", "blocks"):
                assert abg[key] == single_bg[key]
        reports.append(
            dict(
                part=ref["part"],
                rows=len(rows),
                accepted=len(accepted_ids),
                masks_cutflow_ids_source_exact=True,
                chunk_features_controls_exact=True,
            )
        )
        print(json.dumps(reports[-1]), flush=True)
    assert ids == expected_ids
    for key, field in (
        ("elapsed_observed_s", "elapsed_ns"),
        ("observed_veto_excluded_s", "veto_union_ns"),
        ("analysis_exposure_s", "analysis_exposure_ns"),
    ):
        assert round(result["exposure"][key] * 1e9) == sum(p[field] for p in oracle["parts"])
    assert result["exposure"]["daq_live_time_s"] is None
    assert all(b["status"] == "unvalidated" for b in result["backgrounds"])
    # Atomic publication and source provenance also checked by the public reopen path.
    assert result["status"] == "complete" and read(whole / "index.json")["complete"]
    if args.suffix == "verified":
        previous = read(BASE / "all58_cli_final/result.json")
        assert sha(whole / "candidates.parquet") == sha(BASE / "all58_cli_final/candidates.parquet")
        for key in ("exposure", "backgrounds", "cutflow"):
            assert science_result(result)[key] == science_result(previous)[key]
    report = dict(
        status="pass",
        suffix=args.suffix,
        parity=parity,
        parts=reports,
        total_records=sum(p["entries"] for p in oracle["parts"]),
        diagnostic_pairs=sum(p["generated"] for p in oracle["parts"]),
        candidate_count=len(ids),
        candidate_sha256=sha(whole / "candidates.parquet"),
        reverse_diagnostic_rows_corrected=reverse_changes,
        standalone_subset_exact=True,
        integer_tolerance=0,
        same_backend_float_tolerance=0,
        result={
            k: result[k]
            for k in ("config_hash", "manifest_hash", "code_revision", "exposure", "backgrounds")
        },
        execution_id=read(whole / "index.json")["key"],
        seconds=time.monotonic() - started,
    )
    (ROOT / f"docs/validation/S07_day4_comparison_{args.suffix}.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
