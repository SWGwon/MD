import json
import multiprocessing as mp
import subprocess
import sys
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from ibd_analysis.jobs.access import open_result
from ibd_analysis.jobs.pipeline import run_pipeline, work_path

from .oracle import pair_id


def test_finalization_cancel_resume_and_independent_ids(spec, tmp_path):
    cancel = mp.get_context("spawn").Event()
    out = tmp_path / "cancelled_finalization"

    def progress(state):
        if state["stage"] == "finalizing":
            cancel.set()

    state = run_pipeline(spec, out, cancel=cancel, progress=progress)
    assert state["state"] == "cancelled"
    assert not out.exists() and not (work_path(out) / "result.json").exists()
    with pytest.raises(ValueError, match="partial"):
        open_result(work_path(out))
    run_pipeline(spec, out, resume=True)
    expected = {
        pair_id(source.input_fingerprint.sha256, p, d)
        for source in spec.manifest.files
        for p, d in ((1, 2), (9, 10))
    }
    assert (
        set(pq.read_table(out / "candidates.parquet", columns=["pair_id"])["pair_id"].to_pylist())
        == expected
    )
    continuous = tmp_path / "continuous"
    run_pipeline(spec, continuous)
    assert (continuous / "candidates.parquet").read_bytes() == (
        out / "candidates.parquet"
    ).read_bytes()
    a, b = open_result(out), open_result(continuous)
    assert a["result"] == b["result"]
    assert a["background"] == b["background"]


def test_empty_gti_has_zero_exposure_not_full_span_fallback(spec, tmp_path):
    manifest = spec.manifest.validated_replace(
        segments=tuple(s.validated_replace(good_intervals=()) for s in spec.manifest.segments)
    )
    cfg = spec.validated_replace(manifest=manifest)
    out = tmp_path / "zero_gti"
    run_pipeline(cfg, out)
    result = open_result(out)["result"]
    assert result["candidate_count"] == 0
    assert result["exposure"]["elapsed_observed_s"] == 2
    assert result["exposure"]["analysis_exposure_s"] == result["exposure"]["good_time_s"] == 0
    assert result["exposure"]["daq_live_time_s"] is None
    assert result["backgrounds"][0]["alpha"] is None
    assert result["backgrounds"][0]["excess"] is None
    assert result["backgrounds"][0]["status"] == "unvalidated"


def test_changed_threshold_invalidates_cache_and_checkpoint(spec, tmp_path):
    before = tmp_path / "before"
    run_pipeline(spec, before)
    original_index = (before / "index.json").read_bytes()
    changed = spec.validated_replace(
        config=spec.config.validated_replace(
            veto=spec.config.veto.validated_replace(ch2_threshold_adc=70)
        )
    )
    after = tmp_path / "after"
    run_pipeline(changed, after)
    a = json.loads((before / "segments/000/binding.json").read_text())
    b = json.loads((after / "segments/000/binding.json").read_text())
    assert all(a["keys"][key] != b["keys"][key] for key in ("features", "selection", "background"))
    assert (before / "index.json").read_bytes() == original_index
    assert open_result(before)["result"]["candidate_count"] == 4
    assert open_result(after)["result"]["candidate_count"] == 6
    cancel = mp.get_context("spawn").Event()
    cancel.set()
    out = tmp_path / "partial"
    run_pipeline(spec, out, cancel=cancel)
    with pytest.raises(ValueError, match="stale checkpoint"):
        run_pipeline(changed, out, resume=True)


@pytest.mark.parametrize(
    "payload",
    (
        '{"profile_name":"a","profile_name":"b"}',
        '{"dt_min_ns":NaN}',
        '{"main_channels":[2,3]}',
        "[]",
    ),
)
def test_false_positive_cli_input_fails_without_result(tmp_path, payload):
    path = tmp_path / "invalid.json"
    path.write_text(payload)
    p = subprocess.run(
        [sys.executable, "-m", "ibd_analysis.cli", "validate-config", str(path)],
        text=True,
        capture_output=True,
        timeout=15,
    )
    assert p.returncode == 2 and not p.stdout
    assert "error" in p.stderr
    assert sorted(p.name for p in Path(tmp_path).iterdir()) == ["invalid.json"]
