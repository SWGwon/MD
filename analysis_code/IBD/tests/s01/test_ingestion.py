import hashlib
import json
import os
import shutil

import numpy as np
import pytest

from ibd_analysis.contracts import DatasetManifest, SourceEventRef, source_event_id
from ibd_analysis.io.cache import FileHashCache
from ibd_analysis.io.manifest import ManifestBuilder, ManifestBuildError, build_manifest
from ibd_analysis.io.root import RootReader
from ibd_analysis.io.root_metadata import RootInputError


def collect(reader, manifest, chunk, **kwargs):
    result = {}
    for batch in reader.iter_batches(manifest, chunk_entries=chunk, **kwargs):
        for key, value in batch.columns.items():
            result.setdefault(key, []).append(value)
    return {key: np.concatenate(value) for key, value in result.items()}


def test_latest_cycle_numeric_parts_exact_hashes_and_unknowns(root_factory):
    p10, _ = root_factory(10)
    p2, _ = root_factory(2)
    manifest = build_manifest([p10, p2])
    assert [f.part for f in manifest.files] == [2, 10]
    for source in manifest.files:
        assert source.tree_cycle == 2 and source.available_tree_cycles == (1, 2)
        assert source.entry_count == 6
        assert (
            source.input_fingerprint.sha256
            == hashlib.sha256(open(source.input_fingerprint.path, "rb").read()).hexdigest()
        )
        assert source.config_hash_verification == "verified"
        assert source.config_snapshot.endswith("\n\n")
        assert source.metadata["metadata_hash_verification"] == "verified"
    assert len(manifest.segments) == 2
    assert [s.boundary_reason for s in manifest.segments] == ["dataset_start", "part_restart"]
    assert manifest.segments[1].gap_before_wall_s == 7900
    assert all(
        s.daq_live_time_s is None and s.daq_live_time.status == "unknown" for s in manifest.segments
    )
    assert manifest.capabilities.waveforms.status == "unavailable"
    assert manifest.capabilities.psd.status == "unavailable"
    assert manifest.capabilities.mev_calibration.status == "uncalibrated"
    assert DatasetManifest.from_json(manifest.to_json()) == manifest
    assert "not supplied" in manifest.warnings[0]


@pytest.mark.parametrize("chunk", [1, 2, 3, 20])
def test_uint64_chunk_parity_source_ids_and_part_selection(root_factory, chunk):
    huge = 2**64 - 1000
    p1, arrays = root_factory(1, ttt=[huge + i * 2 for i in range(6)])
    p2, _ = root_factory(2)
    manifest = ManifestBuilder(chunk_entries=chunk).build([p2, p1])
    data = collect(RootReader(), manifest, chunk, segment_ids=[manifest.segments[0].segment_id])
    np.testing.assert_array_equal(data["SyncTime_TTT"], arrays["SyncTime_TTT"])
    assert data["local_ns"].tolist() == [0, 16, 32, 48, 64, 80]
    assert data["entry_index"].tolist() == list(range(6))
    file = manifest.files[0]
    ref = SourceEventRef.create(file.input_fingerprint.sha256, 2, 4)
    # Independent canonical serialization oracle, not a call back into ids.py.
    expected = (
        "event:v1:"
        + hashlib.sha256(
            json.dumps(
                ["source-event", 1, file.input_fingerprint.sha256, "phys_tree", 2, 4],
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
    )
    assert ref.source_id == expected
    record = RootReader().read_record(manifest, expected)
    assert record.ttt == huge + 8 and record.local_ns == 64 and record.event_id == 4
    assert RootReader().read_source(manifest, ref) == record
    assert (
        source_event_id(manifest.files[1].input_fingerprint.sha256, "phys_tree", 2, 4) != expected
    )


@pytest.mark.parametrize("chunk", [1, 2, 4, 100])
def test_reset_equal_counter_gap_all_entries_preserved(root_factory, chunk):
    p, _ = root_factory(
        ttt=[100, 102, 102, 2, 4, 20],
        overrides={
            "BoardEventCounter": np.array([0xFFFFFE, 0xFFFFFF, 0, 1, 2, 4], dtype=np.uint32)
        },
    )
    builder = ManifestBuilder(chunk_entries=chunk)
    manifest = builder.build([p])
    assert [(s.entry_start, s.entry_stop, s.boundary_reason) for s in manifest.segments] == [
        (0, 3, "dataset_start"),
        (3, 5, "time_reset"),
        (5, 6, "stream_gap"),
    ]
    scan = manifest.files[0].metadata["s01_timing"]
    assert scan["ttt_decreases"] == scan["ttt_equal"] == scan["counter_nonconsecutive_mod24"] == 1
    assert scan["event_id_nonconsecutive"] == 0
    data = collect(RootReader(), manifest, chunk)
    assert data["entry_index"].tolist() == list(range(6))
    assert data["local_ns"].tolist() == [0, 16, 16, 0, 16, 0]
    assert manifest.segments[-1].good_intervals == ()
    assert manifest.segments[1].wall_clock_anchor is None


def test_long_trigger_gap_is_not_automatically_unknown(root_factory):
    p, _ = root_factory(ttt=[100, 102, 10_000_000_000])
    m = build_manifest([p])
    assert len(m.segments) == 1 and not m.segments[0].stream_unknown_intervals
    split = ManifestBuilder(gap_threshold_ns=1000).build([p])
    assert len(split.segments) == 2 and split.segments[1].boundary_reason == "stream_gap"


@pytest.mark.parametrize(
    "kwargs,code",
    [
        ({"hardware": {"waveform_dsp_schema": 2}}, "dsp_timing_schema"),
        ({"hardware": {"trigger_time_tag_raw_lsb_ns": 16}}, "dsp_timing_schema"),
        ({"hardware": {"dsp_short_charge_semantics": "tail"}}, "dsp_timing_schema"),
        ({"wrong_dtype": {"SyncTime_TTT": "float64"}}, "branch_type"),
        ({"omit": ("PulseHeight_CH3",)}, "missing_branch"),
        ({"strings": {"RunConfigSha256": "a" * 64}}, "config_hash_mismatch"),
        ({"strings": {"RunMetadataSha256": "a" * 64}}, "metadata_hash_mismatch"),
        ({"strings": {"RunMetadata": '{"x":1,"x":2}'}}, "run_metadata"),
        ({"run_changes": {"recorded_events": 999}}, "timing_metadata_mismatch"),
        ({"run_changes": {"acquisition_end_unix_time": 1}}, "wall_clock"),
    ],
)
def test_reject_malformed_inputs_and_report(root_factory, kwargs, code):
    path, _ = root_factory(**kwargs)
    with pytest.raises(ManifestBuildError) as caught:
        build_manifest([path])
    assert caught.value.report["error_counts"][code] == 1
    assert caught.value.report["status"] == "failed"


def test_duplicate_and_read_failures_are_aggregated(root_factory, tmp_path):
    p1, _ = root_factory(1)
    p2 = tmp_path / "copied_part02.root"
    shutil.copyfile(p1, p2)
    broken = tmp_path / "broken_part03.root"
    broken.write_bytes(b"not a ROOT file")
    missing = tmp_path / "missing_part04.root"
    with pytest.raises(ManifestBuildError) as caught:
        build_manifest([p1, p1, p2, broken, missing])
    assert caught.value.report["error_counts"] == {
        "duplicate_path": 1,
        "duplicate_part": 1,
        "duplicate_content": 1,
        "read_or_validation_failure": 2,
    }
    assert caught.value.report["verified_files"] == 1


def test_full_hash_memo_and_same_size_mtime_change(root_factory, tmp_path):
    path, _ = root_factory()
    memo = FileHashCache(tmp_path / "memo")
    before = ManifestBuilder(hash_cache=memo).build([path])
    ManifestBuilder(hash_cache=memo).build([path])
    assert (memo.hits, memo.misses) == (1, 1)
    stat = path.stat()
    # Change a nonstructural byte in the ROOT file UUID, retain size and mtime.
    with path.open("r+b") as stream:
        stream.seek(50)
        value = stream.read(1)
        stream.seek(50)
        stream.write(bytes([value[0] ^ 1]))
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    sha, _, method = memo.fingerprint(path)
    assert method == "full_byte_scan" and sha != before.files[0].input_fingerprint.sha256
    with pytest.raises(RootInputError, match="no longer matches"):
        list(RootReader().iter_batches(before))


def test_nonfinite_and_missing_scalar_cards(root_factory):
    p, _ = root_factory(
        overrides={
            "Charge_CH0": np.array([np.nan, -1, 2, 3, 4, 5]),
            "ChannelMask": np.array([11, 15, 15, 15, 15, 15], dtype=np.uint16),
        }
    )
    m = build_manifest([p])
    reader = RootReader()
    data = collect(reader, m, 3)
    assert np.isnan(data["Charge_CH0"][0]) and data["Charge_CH0"][1] == -1
    ref = SourceEventRef.create(m.files[0].input_fingerprint.sha256, 2, 0)
    reader.register_sources([ref])
    record = reader.read_record(m, ref.source_id)
    assert record.channels[0].status == "invalid" and record.channels[0].charge_adc_sample is None
    assert record.channels[0].height_adc == 100
    assert record.channels[2].status == "unobserved" and record.channels[2].height_adc is None
    assert "NaN" not in record.to_json()
    batch = next(reader.iter_batches(m))
    with pytest.raises(ValueError):
        batch.columns["EventID"][0] = 90


def test_path_relocation_preserves_source_identity(root_factory, tmp_path):
    p, _ = root_factory()
    before = build_manifest([p])
    moved = tmp_path / "relocated" / p.name
    moved.parent.mkdir()
    shutil.copyfile(p, moved)
    after = build_manifest([moved])
    assert before.dataset_id == after.dataset_id
    assert before.segments[0].segment_id == after.segments[0].segment_id
    assert before.fingerprint() != after.fingerprint()


def test_unverified_config_is_distinct_from_full_source_sha(root_factory):
    p, _ = root_factory(strings={"RunConfigSha256": None})
    m = build_manifest([p])
    assert m.files[0].config_hash_verification == "unverified"
    assert m.files[0].input_fingerprint.verification == "full_sha256"
    assert len(m.warnings) == 1


@pytest.mark.parametrize("chunk", [0, -1, True, 1.5])
def test_invalid_chunk(root_factory, chunk):
    p, _ = root_factory()
    with pytest.raises(ValueError):
        list(RootReader().iter_batches(build_manifest([p]), chunk_entries=chunk))


def test_unknown_selection_and_source(root_factory):
    p, _ = root_factory()
    m = build_manifest([p])
    with pytest.raises(ValueError, match="unknown segment"):
        list(RootReader().iter_batches(m, segment_ids=["not a segment"]))
    assert list(RootReader().iter_batches(m, segment_ids=[])) == []
    with pytest.raises(LookupError):
        RootReader().read_record(m, "event:v1:" + "f" * 64)


def test_event_id_wrap_and_int64_overflow(root_factory):
    p, _ = root_factory(
        ttt=[100, 102, 104],
        overrides={"EventID": np.array([0xFFFFFFFE, 0xFFFFFFFF, 0], dtype=np.uint32)},
    )
    m = build_manifest([p])
    assert len(m.segments) == 1
    assert m.files[0].metadata["s01_timing"]["event_id_nonconsecutive"] == 0
    p, _ = root_factory(ttt=[0, 2**63])
    with pytest.raises(ManifestBuildError, match="read_or_validation_failure"):
        build_manifest([p])


def test_false_manifest_cannot_hide_reset_between_single_row_chunks(root_factory):
    from ibd_analysis.contracts import Segment, segment_id

    p, _ = root_factory(ttt=[100, 500, 200, 1000])
    m = build_manifest([p])
    source = m.files[0]
    bad_segment = Segment(
        segment_id=segment_id(source.input_fingerprint.sha256, "phys_tree", 2, 0, 4),
        file_sha256=source.input_fingerprint.sha256,
        file_id=source.file_id,
        tree_cycle=2,
        entry_start=0,
        entry_stop=4,
        first_ttt=100,
        last_ttt=1000,
        elapsed_ns=7200,
        boundary_reason="dataset_start",
    )
    forged = m.validated_replace(segments=(bad_segment,))
    with pytest.raises(RootInputError, match="across chunks"):
        list(RootReader().iter_batches(forged, chunk_entries=1))
