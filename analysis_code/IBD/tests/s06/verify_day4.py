"""S06 integration audit against stored predecessor evidence (S07 is separate)."""

import argparse
import platform
import re
from pathlib import Path

import pyarrow.parquet as pq
from compare_runs import compare, numeric_equal

from ibd_analysis.io.cache import atomic_json, sha256_file
from ibd_analysis.jobs.access import open_result
from ibd_analysis.jobs.storage import read_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    root = args.root
    checks = [
        compare(root / "part01_cli_final", root / "part01_resumed"),
        compare(root / "all58_gui_release", root / "all58_cli"),
        compare(root / "all58_gui", root / "all58_gui_release"),
        compare(root / "part01_cli_final", root / "preview01"),
    ]
    assert checks[0]["execution_identity_equal"] and checks[1]["execution_identity_equal"]
    preview = open_result(root / "preview01")
    assert preview["result"]["status"] == "preview"
    assert preview["metadata"]["full_dataset"] is False
    assert {f["part"] for f in preview["manifest"]["files"]} == {1}
    value = open_result(root / "all58_gui_release")
    bg = value["background"]
    previous = read_json("/home/sgwon/MD/results/ibd/gui/S04/day4_final/verified_background.json")
    errors = []
    fields = (
        "exposure",
        "backgrounds",
        "blocks",
        "uncertainty",
        "shift_normalizations",
        "opportunity_s2",
        "rate_weighted_opportunities",
        "geometric_alpha",
    )
    for field in fields:
        numeric_equal(bg[field], previous[field], field, errors=errors)
    assert not errors, errors[:10]
    manifest = value["manifest"]
    assert len(manifest["files"]) == len(manifest["segments"]) == 58
    assert sum(f["entry_count"] for f in manifest["files"]) == 31_336_798
    assert value["result"]["candidate_count"] == 207_215
    assert value["result"]["exposure"]["daq_live_time_s"] is None
    assert all(b["status"] == "unvalidated" for b in value["result"]["backgrounds"])
    sources_verified = []
    for source in manifest["files"]:
        ref = source["input_fingerprint"]
        path = Path(ref["path"])
        assert path.stat().st_size == ref["size_bytes"]
        assert path.stat().st_mtime_ns == ref["mtime_ns"]
        assert sha256_file(path) == ref["sha256"]
        sources_verified.append(source["part"])
    s03 = Path("/home/sgwon/MD/results/ibd/gui/S03")
    ids = pq.read_table(
        root / "all58_gui_release/candidates.parquet", columns=["pair_id", "segment_id"]
    )
    comparisons = []
    for directory in (s03 / "parts01_02_chunk100000", s03 / "part58_chunk65537"):
        old = pq.read_table(
            directory / "pairs.parquet",
            columns=["pair_id", "segment_id"],
            filters=[("selection_state", "=", "accepted")],
        )
        segment_ids = set(old["segment_id"].to_pylist())
        expected = set(old["pair_id"].to_pylist())
        actual = {row["pair_id"] for row in ids.to_pylist() if row["segment_id"] in segment_ids}
        assert expected == actual
        comparisons.append({"previous": str(directory), "ids_equal": len(expected)})
    project = Path(__file__).resolve().parents[2]
    protected = {}
    s04 = read_json(project / "docs/handoff/S04_verification.json")["file_sha256"]
    s00 = read_json(project / "docs/handoff/S00_verification.json")["source_and_environment_sha256"]
    before = read_json(project / "docs/handoff/S04_preservation_initial.json")
    for path, expected in {**s00, **before, **s04}.items():
        if (
            path == "src/ibd_analysis/cli.py"
            or path == "docs/decisions.md"
            or path.startswith("src/ibd_analysis/gui/")
        ):
            continue
        target = project / path
        assert target.is_file(), path
        actual = sha256_file(target)
        assert actual == expected, path
        protected[path] = actual
    simulation_refs = re.findall(
        r"\| `(simulation/[^`]+)` \| `([a-f0-9]{64})`",
        (project / "docs/inspection/geometry_audit.md").read_text(),
    )
    assert len(simulation_refs) == 4
    for path, expected in simulation_refs:
        assert sha256_file(Path("/home/sgwon/MD") / path) == expected
    report = {
        "scope": "S06 integration/parity and predecessor replay, not S07 physics validation",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "parity": checks,
        "actual_preview": {
            "parts": [1],
            "status": preview["result"]["status"],
            "metadata": preview["metadata"],
            "candidate_count": preview["result"]["candidate_count"],
        },
        "previous_S04_float_checks": list(fields),
        "previous_S04_exact_json_science": all(bg[k] == previous[k] for k in fields),
        "previous_S03_candidate_ids": comparisons,
        "day4_source_sha_size_mtime_verified": sources_verified,
        "protected_code_environment_files": protected,
        "simulation_reference_files_verified": dict(simulation_refs),
        "result": {
            k: value["result"][k]
            for k in ("candidate_count", "exposure", "backgrounds", "config_hash")
        },
        "benchmarks": {
            name: read_json(root / name / "benchmark.json")
            for name in (
                "part01_cli_final",
                "part01_resumed",
                "all58_gui",
                "all58_cli",
                "all58_gui_release",
            )
        },
        "desktop": {
            name: read_json(root / name / "smoke.json")
            for name in (
                "desktop_cancel_resume",
                "desktop_all58",
                "desktop_all58_release",
                "desktop_reopen",
                "desktop_reopen_final",
            )
        },
    }
    atomic_json(args.report, report)
    print(
        {
            "report": str(args.report),
            "all58_candidates": 207215,
            "S04_equal": True,
            "protected_files": len(protected),
        }
    )


if __name__ == "__main__":
    main()
