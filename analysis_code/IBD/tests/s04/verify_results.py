"""Independent S04 result audit and S03 cache regression, read-only inputs."""

import json
import math
import time
from pathlib import Path

import matplotlib
import numpy as np
import pyarrow.parquet as pq

from ibd_analysis.background import BackgroundConfig, analyze_segment, summarize
from ibd_analysis.background.artifacts import write_json
from ibd_analysis.background.diagnostics import rate_diagnostics
from ibd_analysis.contracts import BackgroundSummary, ExposureSummary
from ibd_analysis.io.cache import sha256_file
from tests.s03.verify_artifacts import NAMES, replay_current_selector
from tests.s04.support import poisson

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BASE = Path("/home/sgwon/MD/results/ibd/gui/S04")
S03 = BASE.parent / "S03"


def independent_union_ns(times, good, pre, post):
    # Independent endpoint sweep, not selection.veto or background.geometry.
    points = []
    for mu in times:
        for interval in good:
            lo = max(int(mu) - pre, interval["start_ns"])
            hi = min(int(mu) + post, interval["stop_ns"])
            if lo < hi:
                points.extend([(lo, 1), (hi, -1)])
    depth = 0
    previous = 0
    total = 0
    for coordinate, change in sorted(points):
        if depth > 0:
            total += coordinate - previous
        depth += change
        previous = coordinate
    return total


def source_records(report):
    evidence = report["input_evidence"]
    if "records_path" in evidence:
        return pq.read_table(evidence["records_path"], use_threads=False)
    return pq.read_table(
        Path(evidence["directory"]) / "records.parquet",
        use_threads=False,
        filters=[("segment_id", "=", report["summary"]["segment_id"])],
    )


def verify_dataset(directory):
    result = json.loads((directory / "background.json").read_text())
    ExposureSummary.model_validate(result["exposure"])
    for b in result["backgrounds"]:
        BackgroundSummary.model_validate(b)
    veto_total = 0
    row_total = 0
    pair_total = 0
    checks = []
    for s in result["segments"]:
        report = json.loads((directory / f"part{s['part']:02d}" / "segment.json").read_text())
        assert report["summary"] == s
        records = source_records(report)
        row_total += len(records)
        t = records["local_ns"].to_numpy()
        tag = (records["signal_ch2"].to_numpy() == 1) | (records["signal_ch3"].to_numpy() == 1)
        prov = report["selection_provenance"]
        cfg = prov["config"]
        union = independent_union_ns(
            t[tag], prov["segment"]["good_intervals"], cfg["veto"]["pre_ns"], cfg["veto"]["post_ns"]
        )
        assert math.isclose(
            union / 1e9, report["exposure"]["observed_veto_excluded_s"], abs_tol=1e-12
        )
        veto_total += union
        for name, artifact in report["artifacts"].items():
            assert sha256_file(artifact["path"]) == artifact["sha256"]
            table = pq.read_table(artifact["path"], use_threads=False)
            assert len(table) == artifact["rows"] == s["controls"][name]["generated_pairs"]
            accepted = table["accepted"].to_numpy()
            count = int(accepted.sum())
            assert count == s["controls"][name]["count"]
            assert not (table["boundary_rejected"].to_numpy() & accepted).any()
            assert (table["failed_mask"].to_numpy()[accepted] == 0).all()
            assert table["multiplicity_extra_count"].null_count == int(
                (table["context"].to_numpy() != 0).sum()
            )
            pe, de = table["prompt_entry"].to_numpy(), table["delayed_entry"].to_numpy()
            assert np.all(pe != de)
            assert np.all(pe >= prov["segment"]["entry_start"])
            assert np.all(de < prov["segment"]["entry_stop"])
            assert len(np.unique(np.column_stack([pe, de]), axis=0)) == len(table)
            pair_total += len(table)
        checks.append(
            {
                "part": s["part"],
                "records": len(records),
                "veto_union_ns": union,
                "control_tables": len(report["artifacts"]),
            }
        )
    top = bottom = 0.0
    for b in result["blocks"]:
        w = (b["prompt_singles"] * b["delayed_singles"] - b["overlapping_role_singles"]) / b[
            "clean_time_s"
        ] ** 2
        top += w * b["opportunity_s2"][0]
        bottom += w * sum(b["opportunity_s2"][1:])
    assert math.isclose(top / bottom, result["backgrounds"][0]["alpha"], rel_tol=1e-13)
    assert math.isclose(
        veto_total / 1e9, result["exposure"]["observed_veto_excluded_s"], abs_tol=1e-10
    )
    assert row_total == 31336798
    assert result["exposure"]["daq_live_time_s"] is None
    assert result["reactor_state"] == "unknown"
    return {
        "source_records": row_total,
        "control_pair_rows": pair_total,
        "veto_union_ns": veto_total,
        "alpha_independent_recalculation": top / bottom,
        "part_checks": checks,
        "background_sha256": sha256_file(directory / "background.json"),
    }


def synthetic_evidence():
    bg = BackgroundConfig(block_ns=10_000_000_000, bootstrap_replicates=400)
    trials = []
    for seed in range(256):
        a, s, c = poisson(seed, seconds=100, rate_p=150, rate_d=120)
        r = analyze_segment(a, s, c, bg)
        result = summarize([r], c, bg, provenance={"seed": seed})
        b = result["backgrounds"][0]
        expected = 150 * 120 * sum(x["opportunity_s2"][0] for x in r.blocks)
        trials.append(
            {
                "seed": seed,
                "forward": b["on_count"],
                "control": b["off_count"],
                "expected_accidental": expected,
                "alpha": b["alpha"],
                "excess": b["excess"],
                "variance": b["variance"],
            }
        )
    expected = sum(t["expected_accidental"] for t in trials)
    f = sum(t["forward"] for t in trials)
    variance = float(np.var([t["excess"] for t in trials], ddof=1))
    bootstrap = float(np.mean([t["variance"] for t in trials]))
    assert abs(f - expected) < 4 * math.sqrt(expected)
    assert 0.75 < bootstrap / variance < 1.3
    a, s, c = poisson(932, seconds=200, rate_p=100, rate_d=80, injected=600)
    r = analyze_segment(a, s, c, bg)
    injection = summarize([r], c, bg, provenance={"seed": 932})["backgrounds"][0]
    assert abs(injection["excess"] - 600) < 4 * math.sqrt(injection["variance"])
    return {
        "trials": trials,
        "known_accidental_sum": expected,
        "observed_forward_sum": f,
        "mean_excess": float(np.mean([t["excess"] for t in trials])),
        "independent_ensemble_excess_variance": variance,
        "mean_joint_bootstrap_variance": bootstrap,
        "bootstrap_to_ensemble_ratio": bootstrap / variance,
        "injected_pairs": 600,
        "injection_recovery": injection,
    }


def scans_and_plot(result):
    rows = []
    for name in (
        "ch2_20_parts01_29_58",
        "ch2_40_parts01_29_58",
        "ch2_60_parts01_29_58",
        "allow_main_rail_parts01_29_58",
        "block30_parts01_29_58",
        "block120_parts01_29_58",
    ):
        r = json.loads((BASE / name / "background.json").read_text())
        rows.append(
            {
                "name": name,
                "config_hash": r["config_hash"],
                "background_config_hash": r["background_config_hash"],
                "background": r["backgrounds"][0],
                "alpha_uncertainty": r["alpha_uncertainty"],
                "parts": [
                    {**s, "rate_diagnostics": d}
                    for s, d in zip(r["segments"], rate_diagnostics(r["blocks"]), strict=True)
                ],
            }
        )
    diag = rate_diagnostics(result["blocks"])
    fig, axes = plt.subplots(3, 1, figsize=(11, 9), sharex=True, layout="constrained")
    parts = [s["part"] for s in result["segments"]]
    axes[0].plot(parts, [d["record_rate_per_elapsed_s"] for d in diag], ".-")
    axes[0].set_ylabel("Recorded events / elapsed s")
    axes[1].plot(parts, [d["ch2_signal_fraction"] for d in diag], ".-", label="CH2 >= 30 ADC")
    axes[1].plot(parts, [d["ch3_signal_fraction"] for d in diag], ".-", label="CH3 >= 30 ADC")
    axes[1].set_ylabel("Observed signal fraction")
    axes[1].legend()
    for i, s in enumerate(result["segments"]):
        blocks = [b for b in result["blocks"] if b["segment_id"] == s["segment_id"]]
        top = sum(b["rate_weighted_opportunities"][0] for b in blocks)
        bottom = sum(sum(b["rate_weighted_opportunities"][1:]) for b in blocks)
        alpha = top / bottom
        f = s["controls"]["forward"]["count"]
        c = sum(
            s["controls"][f"shift_{v}"]["count"] for v in result["background_config"]["shifts_ns"]
        )
        axes[2].plot(parts[i], f - alpha * c, ".", color="C3")
    axes[2].axhline(0, color="black", lw=0.8)
    axes[2].set_ylabel("Signed excess count\nUNVALIDATED acceptance")
    axes[2].set_xlabel("DAY4 part (independent time segments)")
    fig.suptitle("Observed-stream diagnostics; reactor unknown; DAQ live time unknown")
    fig.savefig(ROOT / "docs/handoff/S04_rates.png", dpi=150)
    plt.close(fig)
    return {"scans": rows, "day4_rate_diagnostics": diag}


def main():
    start = time.monotonic()
    directory = BASE / "day4_final"
    actual = verify_dataset(directory)
    replay = []
    for name in NAMES:
        path = S03 / name
        pairs = pq.read_table(path / "pairs.parquet")
        prov = json.loads((path / "inputs.json").read_text())
        replay.append({"name": name, "replayed_pairs": replay_current_selector(path, pairs, prov)})
        print("S03 replay", name, flush=True)
    result = json.loads((directory / "background.json").read_text())
    # First all-data pass and final input-cache replay agree exactly in science results.
    previous = json.loads((BASE / "day4_all/background.json").read_text())
    for key in (
        "backgrounds",
        "exposure",
        "opportunity_s2",
        "rate_weighted_opportunities",
        "alpha_uncertainty",
        "uncertainty",
        "blocks",
    ):
        assert previous[key] == result[key], key
    evidence = {
        "day4": actual,
        "S03_cache_replays": replay,
        "synthetic": synthetic_evidence(),
        "sensitivity": scans_and_plot(result),
        "all_data_replay_science_equal": True,
        "seconds": time.monotonic() - start,
    }
    write_json(ROOT / "docs/handoff/S04_validation_final.json", evidence)
    print(
        json.dumps(
            {
                "verified_records": actual["source_records"],
                "verified_pair_rows": actual["control_pair_rows"],
                "seconds": evidence["seconds"],
            }
        )
    )


if __name__ == "__main__":
    main()
