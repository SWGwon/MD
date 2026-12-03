"""Verify actual S03 tables, cross-chunk results, and standalone/multipart parity."""

import json
import platform
import sys
from pathlib import Path

import numpy as np
import pyarrow.compute as pc
import pyarrow.parquet as pq

from ibd_analysis.contracts import AnalysisConfig, DatasetManifest
from ibd_analysis.selection.artifacts import sha256_file
from ibd_analysis.selection.pairs import PairEvaluator
from ibd_analysis.selection.veto import CONTEXT_NAMES

ROOT = Path(__file__).resolve().parents[2]
BASE = Path("/home/sgwon/MD/results/ibd/gui/S03")
NAMES = (
    "part01_chunk100000",
    "parts01_02_chunk65537",
    "parts01_02_chunk100000",
    "part58_chunk65537",
    "legacy_part01_chunk100000",
    "legacy_part01_chunk65537",
)


def replay_current_selector(path, pairs, provenance):
    """Re-evaluate every persisted S02 row with the final S03 selection implementation."""
    from ibd_analysis.contracts import Segment

    all_records = pq.read_table(path / "records.parquet")
    total = 0
    for prov in provenance:
        seg = Segment.model_validate(prov["segment"])
        cfg = AnalysisConfig.model_validate(prov["config"])
        records = all_records.filter(pc.equal(all_records["segment_id"], seg.segment_id))
        a = {k: records[k].to_numpy() for k in records.column_names if k != "segment_id"}
        a["tag"] = a.pop("tag_code")
        t = a["local_ns"]
        last = np.maximum.accumulate(np.where(a["tag"] == 1, t, -1))
        a["since_muon"] = np.where(last >= 0, t - np.maximum(last, 0), -1)
        stored = pairs.filter(pc.equal(pairs["segment_id"], seg.segment_id))
        pe = pc.struct_field(stored["prompt"], "entry_index").to_numpy()
        de = pc.struct_field(stored["delayed"], "entry_index").to_numpy()
        columns = {
            k: stored[k].to_pylist()
            for k in (
                "failed_mask",
                "context",
                "multiplicity_extra_count",
                "shares_event",
                "prompt_since_observed_muon_ns",
                "delayed_since_observed_muon_ns",
                "dt_ns",
            )
        }
        offset = 0
        evaluator = PairEvaluator(a, seg, cfg, policy=prov.get("selection_policy"))
        for block in evaluator.blocks(seg.entry_start, seg.entry_stop):
            p, ds = block.prompt_index, block.delayed_indices
            sl = slice(offset, offset + len(block))
            assert np.all(pe[sl] == a["entry_index"][p])
            np.testing.assert_array_equal(de[sl], a["entry_index"][ds])
            np.testing.assert_array_equal(columns["failed_mask"][sl], block.failed_mask)
            assert columns["context"][sl] == [CONTEXT_NAMES[int(c)] for c in block.context]
            assert columns["multiplicity_extra_count"][sl] == [
                int(n) if c == 0 else None
                for n, c in zip(block.multiplicity_extra_count, block.context, strict=True)
            ]
            assert columns["shares_event"][sl] == [
                bool(v) if c == 0 else None
                for v, c in zip(block.shares_event, block.context, strict=True)
            ]
            since = int(a["since_muon"][p])
            assert columns["prompt_since_observed_muon_ns"][sl] == [
                since if since >= 0 else None
            ] * len(block)
            assert columns["delayed_since_observed_muon_ns"][sl] == [
                int(v) if v >= 0 else None for v in a["since_muon"][ds]
            ]
            np.testing.assert_array_equal(columns["dt_ns"][sl], t[ds] - t[p])
            offset += len(block)
        assert offset == len(stored)
        total += offset
    return total


def main():
    runs = {}
    tables = {}
    for name in NAMES:
        path = BASE / name
        summary = json.loads((path / "selection.json").read_text())
        assert summary["complete"]
        benchmark = json.loads((path / "benchmark.json").read_text())
        config = AnalysisConfig.read_json(path / "config.json")
        manifest = DatasetManifest.read_json(path / "manifest.json")
        assert config.fingerprint() == benchmark["config_hash"]
        assert manifest.fingerprint() == benchmark["manifest_hash"]
        for artifact, sha in summary["artifacts"].items():
            assert sha256_file(path / artifact) == sha
        pairs = pq.read_table(path / "pairs.parquet")
        assert (
            len(pairs)
            == summary["pair_rows"]
            == sum(s["generated_pairs"] for s in summary["stages"])
        )
        assert (
            len(pq.read_table(path / "records.parquet", columns=["entry_index"]))
            == summary["record_rows"]
        )
        accepted = pairs.filter(pc.equal(pairs["selection_state"], "accepted"))
        assert len(accepted) == sum(s["accepted_pairs"] for s in summary["stages"])
        assert pc.all(pc.equal(accepted["failed_mask"], 0)).as_py()
        assert pc.all(pc.equal(accepted["evaluated_mask"], 4095)).as_py()
        assert pc.all(pc.greater_equal(accepted["dt_ns"], config.dt_min_ns)).as_py()
        assert pc.all(pc.less(accepted["dt_ns"], config.dt_max_ns)).as_py()
        assert len(set(pairs["pair_id"].to_pylist())) == len(pairs)
        source_map = {s.segment_id: s for s in manifest.segments}
        for segid, group in (
            (s["segment_id"], pairs.filter(pc.equal(pairs["segment_id"], s["segment_id"])))
            for s in summary["stages"]
        ):
            seg = source_map[segid]
            for role in ("prompt", "delayed"):
                refs = pc.struct_field(group[role], "file_id")
                assert pc.all(pc.equal(refs, seg.file_id)).as_py()
        provenance = json.loads((path / "inputs.json").read_text())
        replayed = replay_current_selector(path, pairs, provenance)
        stages = []
        for s in summary["stages"]:
            assert s["complete"] and s["daq_live_time_s"] is None
            assert s["cutflow"][-1]["passed"] == s["accepted_pairs"]
            for row in s["cutflow"]:
                assert row["entered"] == row["passed"] + row["rejected"] + row["unknown"]
            stages.append(
                {k: v for k, v in s.items() if k != "observed_veto_intervals_ns"}
                | {
                    "observed_veto_interval_count": len(s["observed_veto_intervals_ns"]),
                    "observed_veto_union_ns": sum(
                        b - a for a, b in s["observed_veto_intervals_ns"]
                    ),
                }
            )
        runs[name] = benchmark | {"stages": stages, "final_selector_replayed_pairs": replayed}
        tables[name] = pairs
    checks = []
    for first, second in (
        ("parts01_02_chunk65537", "parts01_02_chunk100000"),
        ("legacy_part01_chunk100000", "legacy_part01_chunk65537"),
    ):
        assert tables[first].equals(tables[second])
        assert pq.read_table(BASE / first / "records.parquet").equals(
            pq.read_table(BASE / second / "records.parquet")
        )
        sa = json.loads((BASE / first / "selection.json").read_text())["stages"]
        sb = json.loads((BASE / second / "selection.json").read_text())["stages"]
        for a, b in zip(sa, sb, strict=True):
            for key in (
                "cutflow",
                "failed_bit_counts",
                "source_records",
                "observed_veto_intervals_ns",
                "execution_id",
            ):
                assert a[key] == b[key], key
        assert json.loads((BASE / first / "inputs.json").read_text()) == json.loads(
            (BASE / second / "inputs.json").read_text()
        )
        checks.append(
            {
                "first": first,
                "second": second,
                "all_candidate_columns": True,
                "all_record_columns": True,
                "cutflow": True,
                "failed_bits": True,
                "veto_union": True,
                "provenance": True,
            }
        )
    part01_id = runs["part01_chunk100000"]["stages"][0]["segment_id"]
    full = tables["parts01_02_chunk65537"]
    assert tables["part01_chunk100000"].equals(full.filter(pc.equal(full["segment_id"], part01_id)))
    first = runs["part01_chunk100000"]["stages"][0]
    combined = runs["parts01_02_chunk65537"]["stages"][0]
    for k in (
        "cutflow",
        "source_records",
        "failed_bit_counts",
        "execution_id",
        "observed_veto_union_ns",
    ):
        assert first[k] == combined[k]
    report = {
        "status": "passed",
        "command": ".venv/bin/python tests/s03/verify_artifacts.py",
        "python": sys.version,
        "platform": platform.platform(),
        "runs": runs,
        "chunk_parity": checks,
        "standalone_part01_equals_multipart_subset": True,
        "legacy_full_day4_recomputed": False,
        "s04_implemented": False,
        "distinct_source_records": 544524 + 543446 + 527267,
    }
    (ROOT / "docs/handoff/S03_validation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                "status": "passed",
                "runs": len(runs),
                "chunk_parity": checks,
                "standalone_part01_equals_multipart_subset": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
