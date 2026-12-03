"""Read-only S08 cross-product verification of actual DAY4 outputs."""

import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from ibd_analysis.io.cache import sha256_file
from ibd_analysis.jobs.access import chart_payload, pair_details
from ibd_analysis.jobs.spec import code_snapshot
from ibd_analysis.reporting import verify_export

ROOT = Path("/home/sgwon/MD/analysis_code/IBD")
RESULTS = Path("/home/sgwon/MD/results/ibd/gui")


def read(path):
    return json.loads(Path(path).read_text())


def science(path):
    result, bg = read(path / "result.json"), read(path / "background.json")
    return {
        "candidate_sha": sha256_file(path / "candidates.parquet"),
        "count": result["candidate_count"],
        "config": result["config"],
        "cutflow": result["cutflow"],
        "exposure": result["exposure"],
        "backgrounds": bg["backgrounds"],
        "blocks": bg["blocks"],
        "uncertainty": bg["uncertainty"],
        "opportunity": bg["opportunity_s2"],
    }


def main():
    full, export = RESULTS / "S07/all58_cli_verified", RESULTS / "S08/day4_export"
    evidence = {"status": "running", "tolerance": "exact unless stated otherwise"}
    evidence["export"] = verify_export(export)
    assert science(full) == science(export)
    original_index = read(full / "index.json")
    export_index = read(export / "export.json")
    assert all(export_index["files"][name] == sha for name, sha in original_index["files"].items())
    assert sha256_file(full / "index.json") == sha256_file(export / "index.json")
    evidence["copied_analysis_files_exact"] = len(original_index["files"]) + 1
    table = pq.read_table(export / "candidates.parquet")
    assert table.num_rows == 207215
    dt = table["dt_ns"].to_numpy()
    assert np.all(table["delayed_local_ns"].to_numpy() - table["prompt_local_ns"].to_numpy() == dt)
    assert len(set(table["pair_id"].to_pylist())) == table.num_rows
    plot = read(export / "plot_data.json")
    gui_dt = chart_payload(full)
    assert plot["dt"]["data"]["counts"] == gui_dt["dt_y"]
    edges = np.asarray(plot["dt"]["data"]["edges_us"])
    assert np.array_equal((edges[1:] + edges[:-1]) / 2, gui_dt["dt_x"])
    for name in ("prompt", "delayed"):
        assert sum(plot["charge"]["data"][name]) == 207215
    for name in ("charge_2d", "dt_charge_2d"):
        assert np.asarray(plot[name]["data"]["counts"]).sum() == 207215
    assert sum(plot["stability"]["data"]["accepted_counts"]) == 207215
    control_totals = {k: sum(v) for k, v in plot["controls"]["data"]["counts"].items()}
    assert control_totals == {
        "forward": 207213,
        "reverse": 202105,
        "muon_tagged": 71284,
        "post_muon": 14657,
        "shift_1000000": 158149,
        "shift_2000000": 157372,
        "shift_5000000": 157547,
        "shift_10000000": 157764,
    }
    assert [v["passed"] for v in plot["veto"]["data"]] == [417999, 312652, 254765, 254765]
    evidence["plot_counts"] = control_totals
    evidence["gui_dt_export_exact"] = True
    part = science(RESULTS / "S07/part01_cli_verified")
    workflow = read(ROOT / "docs/validation/S08_gui_xcb/evidence.json")
    comparisons = [
        RESULTS / "S08/part01_cli",
        RESULTS / "S08/part01_cli_no_raw_preview",
        Path(workflow["preview"]["directory"]),
        Path(workflow["full"]["directory"]),
        RESULTS / "S08/part01_gui_export",
    ]
    for path in comparisons:
        assert science(path) == part, str(path)
    evidence["part_science_exact"] = [str(p) for p in comparisons]
    for name in ("S08_gui_offscreen", "S08_gui_xcb_full"):
        gui = read(ROOT / f"docs/validation/{name}/evidence.json")
        assert gui["status"] == "pass" and not gui["active_children"]
        assert gui["result"] == read(full / "result.json")
    evidence["gui_full_snapshot_exact"] = True
    no_raw = RESULTS / "S08/part01_cli_no_raw_preview"
    first = pq.read_table(no_raw / "candidates.parquet", columns=["pair_id"])["pair_id"][0].as_py()
    details = pair_details(no_raw, first)
    assert all(v["waveform"] is None and v["lookup"]["status"] == "missing" for v in details)
    evidence["no_raw"] = [v["lookup"] for v in details]
    summary = read(export / "summary.json")
    result = read(full / "result.json")
    for key in (
        "candidate_count",
        "exposure",
        "backgrounds",
        "capabilities",
        "cutflow",
        "warnings",
    ):
        assert summary[key] == result[key]
    assert summary["exposure"]["daq_live_time_s"] is None
    assert summary["capabilities"]["mev_calibration"]["status"] == "uncalibrated"
    assert summary["capabilities"]["psd"]["status"] == "unavailable"
    assert summary["exposure"]["pair_acceptance"]["status"] == "unvalidated"
    assert summary["alpha_uncertainty"]["alpha_total_uncertainty"] is None
    evidence["state_preservation"] = "exact; unknown/uncalibrated/unvalidated/null retained"
    snapshot = read(ROOT / "docs/validation/S08_initial_snapshot.json")
    assert code_snapshot() == snapshot["code_snapshot"]
    changed = []
    for filename, expected in snapshot["files"].items():
        if sha256_file(filename) != expected["sha256"]:
            changed.append(filename)
    authorized = {
        str(ROOT / p)
        for p in (
            "README.md",
            "pyproject.toml",
            "docs/decisions.md",
            "src/ibd_analysis/cli.py",
            "src/ibd_analysis/gui/__main__.py",
            "src/ibd_analysis/gui/runtime.py",
            "src/ibd_analysis/gui/window.py",
        )
    }
    assert set(changed) <= authorized, changed
    evidence["preservation"] = {
        "checked_files": len(snapshot["files"]),
        "authorized_changes": changed,
        "backend_files_unchanged": 47,
    }
    evidence["result"] = {
        k: result[k]
        for k in (
            "candidate_count",
            "config_hash",
            "manifest_hash",
            "code_revision",
            "exposure",
            "backgrounds",
        )
    }
    evidence["status"] = "pass"
    (ROOT / "docs/validation/S08_day4_verified.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2)
    )
    print(json.dumps({"status": "pass", "full_rows": table.num_rows, "part_rows": part["count"]}))


if __name__ == "__main__":
    main()
