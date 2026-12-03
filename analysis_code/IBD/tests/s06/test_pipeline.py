import json
import multiprocessing as mp
import subprocess
import sys
import time
from pathlib import Path

import pytest

from ibd_analysis.features import FeatureSettings
from ibd_analysis.features.settings import SignalScope
from ibd_analysis.io.cache import sha256_file
from ibd_analysis.io.root import RootReader
from ibd_analysis.jobs.access import open_result, pair_details
from ibd_analysis.jobs.pipeline import run_pipeline, work_path
from ibd_analysis.jobs.rows import CandidateStore, prepare_query
from ibd_analysis.jobs.spec import input_provenance, make_builder, stage_keys
from ibd_analysis.jobs.storage import inspect, read_json
from ibd_analysis.jobs.worker import JobHandle
from ibd_analysis.selection import SelectionStage, prepare_batch


def science(output):
    result = read_json(Path(output) / "result.json")
    bg = read_json(Path(output) / "background.json")
    return {
        "cutflow": result["cutflow"],
        "count": result["candidate_count"],
        "exposure": result["exposure"],
        "backgrounds": bg["backgrounds"],
        "blocks": bg["blocks"],
        "uncertainty": bg["uncertainty"],
        "candidates_sha": sha256_file(Path(output) / "candidates.parquet"),
    }


def wait_job(handle, cancel_stage=None):
    deadline = time.monotonic() + 30
    states = []
    while time.monotonic() < deadline:
        for value in handle.poll():
            states.append(value)
            if value.get("stage") == cancel_stage:
                handle.cancel()
            if value.get("terminal"):
                return states
        time.sleep(0.01)
    raise AssertionError("worker timeout")


def test_pipeline_oracle_details_reopen_and_query(spec, tmp_path):
    out = tmp_path / "complete"
    state = run_pipeline(spec, out)
    assert state["state"] == "complete"
    saved = open_result(out)
    assert saved["result"]["candidate_count"] == 4
    store = CandidateStore(out / "candidates.sqlite", 4)
    actual = store.get_rows(0, 4)
    expected, flow = [], {}
    for segment in spec.manifest.segments:
        source = next(f for f in spec.manifest.files if f.file_id == segment.file_id)
        stage = None
        for batch in RootReader().iter_batches(
            spec.manifest, segment_ids=[segment.segment_id], chunk_entries=3
        ):
            prepared = prepare_batch(batch, spec.config, make_builder(spec, source), source=source)
            stage = stage or SelectionStage(segment, spec.config, prepared.provenance)
            stage.feed(prepared)
            expected.extend(
                row
                for b in stage.drain()
                for row in b.iter_candidates()
                if row.selection_state == "accepted"
            )
        stage.require_complete()
        for row in stage.cutflow:
            values = row.model_dump(mode="json")
            if row.stage not in flow:
                flow[row.stage] = values
            else:
                for key in ("entered", "passed", "rejected", "unknown"):
                    flow[row.stage][key] += values[key]
    assert actual == tuple(expected)
    assert saved["result"]["cutflow"] == list(flow.values())
    details = pair_details(out, actual[0].pair_id)
    assert [d["event"]["source"]["source_id"] for d in details] == [
        actual[0].prompt.source_id,
        actual[0].delayed.source_id,
    ]
    assert all(d["lookup"]["status"] == "missing" and d["waveform"] is None for d in details)
    query = prepare_query(
        out / "candidates.sqlite",
        tmp_path / "query.sqlite",
        {"text": actual[0].pair_id, "state": "accepted", "sort_key": "pair_id", "descending": True},
    )
    filtered = CandidateStore(query["database"], query["count"], query["ordering"])
    assert filtered.get_rows(0, 1) == (actual[0],)
    assert filtered.find_row(actual[0].pair_id) == 0
    assert saved["result"]["exposure"]["daq_live_time_s"] is None
    assert saved["result"]["backgrounds"][0]["status"] == "unvalidated"
    with pytest.raises(FileExistsError):
        run_pipeline(spec, out)


@pytest.mark.parametrize("stage", ["features", "selection", "background", "checkpoint", "summary"])
def test_cancel_resume_atomic_parity(spec, tmp_path, stage):
    cancel = mp.get_context("spawn").Event()
    out = tmp_path / "resume"

    def progress(state):
        if state["stage"] == stage:
            cancel.set()

    state = run_pipeline(spec, out, cancel=cancel, progress=progress)
    assert state["state"] == "cancelled"
    assert not out.exists() and not (work_path(out) / "result.json").exists()
    with pytest.raises(ValueError, match="partial"):
        open_result(work_path(out))
    run_pipeline(spec, out, resume=True)
    continuous = tmp_path / "continuous"
    run_pipeline(spec, continuous)
    assert science(out) == science(continuous)


def test_process_cli_reopen_and_failure(spec, tmp_path):
    path = tmp_path / "spec.json"
    path.write_text(spec.to_json())
    out = tmp_path / "cli"
    cmd = [
        sys.executable,
        "-m",
        "ibd_analysis.cli",
        "run",
        "--job",
        str(path),
        "--output",
        str(out),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr + result.stdout
    messages = [json.loads(line) for line in result.stdout.splitlines()]
    assert messages[-1]["state"] == "complete" and messages[-1]["terminal"]
    assert messages[-1]["worker_pid"] != __import__("os").getpid()
    opened = subprocess.run(
        [sys.executable, "-m", "ibd_analysis.cli", "open", str(out)], capture_output=True, text=True
    )
    assert opened.returncode == 0 and json.loads(opened.stdout)["candidate_count"] == 4
    missing = tmp_path / "badconfig.json"
    missing.write_text('{"not_config":1}')
    failure = subprocess.run(
        [sys.executable, "-m", "ibd_analysis.cli", "validate-config", str(missing)],
        capture_output=True,
        text=True,
    )
    assert failure.returncode == 2 and not failure.stdout


def test_dependency_layers_and_stale_checkpoint(spec, tmp_path):
    source, segment = spec.manifest.files[0], spec.manifest.segments[0]

    def keys(s):
        return stage_keys(s, input_provenance(s, source, segment, make_builder(s, source)))

    baseline = keys(spec)
    pair = spec.validated_replace(config=spec.config.validated_replace(dt_min_ns=6000))
    assert keys(pair)["features"] == baseline["features"]
    assert keys(pair)["selection"] != baseline["selection"]
    seed = spec.validated_replace(background=spec.background.validated_replace(seed=405))
    assert keys(seed) == baseline and seed.identity() != spec.identity()
    code = dict(spec.code)
    code["background/core.py"] = "b" * 64
    helper = spec.validated_replace(code=code)
    assert keys(helper)["features"] == baseline["features"]
    assert keys(helper)["selection"] != baseline["selection"]
    features = spec.validated_replace(
        features=FeatureSettings(
            signal_scopes=(
                SignalScope(
                    channel=2, segment_id=segment.segment_id, start_ns=0, stop_ns=1, reason="test"
                ),
            )
        )
    )
    assert all(keys(features)[k] != baseline[k] for k in baseline)
    cancel = mp.get_context("spawn").Event()
    cancel.set()
    run_pipeline(spec, tmp_path / "partial", cancel=cancel)
    with pytest.raises(ValueError, match="stale checkpoint"):
        run_pipeline(features, tmp_path / "partial", resume=True)


def test_cache_corruption_source_failure_partial_result(spec, tmp_path):
    out = tmp_path / "valid"
    run_pipeline(spec, out)
    candidate = out / "candidates.parquet"
    original = candidate.read_bytes()
    candidate.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    with pytest.raises(ValueError, match="checksum"):
        open_result(out)
    candidate.write_bytes(original)
    feature = next((Path(spec.cache_directory) / "features").glob("*/records.parquet"))
    feature.write_bytes(feature.read_bytes() + b"bad")
    value = open_result(out)
    assert any("cache unavailable/changed" in n for n in value["notices"])
    with pytest.raises(ValueError, match="checksum"):
        run_pipeline(spec, tmp_path / "badcache")
    assert read_json(work_path(tmp_path / "badcache") / "state.json")["state"] == "failed"
    source = Path(spec.manifest.files[0].input_fingerprint.path)
    original = source.read_bytes()
    source.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    assert any("source changed" in n for n in open_result(out)["notices"])
    source.unlink()
    with pytest.raises(OSError):
        run_pipeline(spec, tmp_path / "missing")
    assert not (tmp_path / "missing").exists()


def test_process_cancel_and_cleanup(spec, tmp_path):
    handle = JobHandle(spec, tmp_path / "cancel")
    states = wait_job(handle, "features")
    assert states[-1]["state"] == "cancelled"
    handle.close()
    assert handle.closed
    run_pipeline(spec, tmp_path / "cancel", resume=True)
    assert inspect(tmp_path / "cancel")["complete"]


def test_killed_worker_is_failed_and_recoverable(spec, tmp_path):
    handle = JobHandle(spec, tmp_path / "crashed")
    deadline = time.monotonic() + 10
    try:
        while time.monotonic() < deadline:
            if (work_path(handle.output) / "state.json").exists():
                handle.process.kill()
                handle.process.join(2)
                break
            time.sleep(0.002)
        states = wait_job(handle)
        assert states[-1]["state"] == "failed"
        assert read_json(work_path(handle.output) / "state.json")["state"] == "failed"
    finally:
        handle.close()
    assert not (tmp_path / "crashed").exists()
    run_pipeline(spec, tmp_path / "crashed", resume=True)
    assert open_result(tmp_path / "crashed")["result"]["status"] == "complete"


def test_algorithm_and_feature_cache_identity_rejects_changes(spec, tmp_path):
    code = dict(spec.code)
    code["selection/pairs.py"] = "a" * 64
    changed = spec.validated_replace(code=code)
    with pytest.raises(ValueError, match="algorithm/code changed"):
        run_pipeline(changed, tmp_path / "changed_code")


def test_preview_explicit_parts_and_chunk_parity(spec, tmp_path):
    first = spec.validated_replace(parts=(1,), mode="preview")
    run_pipeline(first, tmp_path / "preview")
    second = first.validated_replace(chunk_entries=7, cache_directory=str(tmp_path / "cache7"))
    run_pipeline(second, tmp_path / "chunk7")
    assert science(tmp_path / "preview") == science(tmp_path / "chunk7")
    assert open_result(tmp_path / "preview")["result"]["status"] == "preview"
    with pytest.raises(ValueError, match="explicit"):
        spec.validated_replace(parts=())


def test_saved_waveform_binding_available_mismatch_and_missing(spec, tmp_path):
    import numpy as np

    from ibd_analysis.contracts import ArtifactRef, SourceEventRef
    from ibd_analysis.jobs.access import WaveformBinding, WaveformLinks

    source = spec.manifest.files[0]
    ref = SourceEventRef.create(source.input_fingerprint.sha256, source.tree_cycle, 1)
    waveform = np.full((4, 1030), 1000, dtype=np.uint16)
    waveform[:2, 490:520] = 801
    waveform[:2, 500] = 800
    cache = tmp_path / "waveform.npz"
    np.savez_compressed(cache, waveform=waveform[None, ...])
    links = WaveformLinks(
        caches=(
            WaveformBinding(
                source=ref,
                artifact=ArtifactRef(
                    path=str(cache), sha256=sha256_file(cache), format="npz", rows=1
                ),
                row=0,
            ),
        )
    )
    path = tmp_path / "waveforms.json"
    path.write_text(links.to_json())
    job = spec.validated_replace(
        waveform_links=ArtifactRef(path=str(path), sha256=sha256_file(path), format="json")
    )
    out = tmp_path / "waveform_result"
    run_pipeline(job, out)
    assert open_result(out)["result"]["capabilities"]["waveforms"]["status"] == "partial"
    pair = CandidateStore(out / "candidates.sqlite", 4).get_rows(0, 1)[0]
    first, second = pair_details(out, pair.pair_id)
    assert first["lookup"]["status"] == "available"
    np.testing.assert_array_equal(first["waveform"], waveform)
    assert second["lookup"]["status"] == "missing"
    cache.write_bytes(cache.read_bytes() + b"changed")
    first, _ = pair_details(out, pair.pair_id)
    assert first["lookup"]["status"] == "mismatch" and first["waveform"] is None
    cache.unlink()
    first, _ = pair_details(out, pair.pair_id)
    assert first["event"]["source"] == ref.model_dump(mode="json")
    assert first["waveform"] is None
