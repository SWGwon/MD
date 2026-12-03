import hashlib
from pathlib import Path

import numpy as np
import pytest

from ibd_analysis.contracts import (
    ArtifactRef,
    ChannelScalars,
    FileFingerprint,
    SourceEventRef,
    SourceFile,
)
from ibd_analysis.features.core import BRANCH_FIELDS
from ibd_analysis.io.raw import RAW_HEADER, RawIndex, WaveformProvider, waveform_scalars


def setup_source(tmp_path, records, acquisition):
    path = tmp_path / "source.bin"
    path.write_bytes(b"synthetic scalar source, not ROOT")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    source = SourceFile(
        input_fingerprint=FileFingerprint(
            path=str(path), size_bytes=path.stat().st_size, verification="full_sha256", sha256=sha
        ),
        file_id="file:sha256:" + sha,
        part=1,
        tree_cycle=2,
        available_tree_cycles=(2,),
        entry_count=1,
        branches={},
    )
    w = np.full((4, 1030), 14000, dtype=np.uint16)
    for ch in range(4):
        w[ch, 700 + ch] -= 100 + ch * 100
    values = waveform_scalars(w, acquisition)
    record = records[0].validated_replace(
        source=SourceEventRef.create(sha, 2, 0),
        event_id=0,
        board_event_counter=0,
        channels=tuple(
            ChannelScalars(
                channel=ch,
                status="valid",
                **{field: float(values[name][ch]) for name, field in BRANCH_FIELDS.items()},
            )
            for ch in range(4)
        ),
    )
    return source, record, w


def artifact(path, rows=1, format="npz"):
    return ArtifactRef(
        path=str(path),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        format=format,
        rows=rows,
    )


def test_missing_raw_normal(records, manifest, acquisition):
    record = records[0]
    provider = WaveformProvider(lambda _: record, manifest.files, acquisition)
    lookup = provider.locate(record.source.source_id)
    assert lookup.status == "missing"
    with pytest.raises(LookupError):
        provider.read(lookup)


def test_cache_selected_provenance_and_mutation(tmp_path, records, acquisition):
    source, record, w = setup_source(tmp_path, records, acquisition)
    path = tmp_path / "partial.npz"
    np.savez(path, waveform=w[None])
    provider = WaveformProvider(lambda _: record, (source,), acquisition)
    provider.register_cache(
        artifact(path), (record,), entries=[0], historical_source_sha256=record.source.file_sha256
    )
    lookup = provider.locate(record.source.source_id)
    assert lookup.status == "available"
    np.testing.assert_array_equal(provider.read(lookup), w)
    assert not provider.read(lookup).flags.writeable
    with path.open("ab") as stream:
        stream.write(b"changed")
    assert provider.locate(record.source.source_id).status == "mismatch"
    with pytest.raises(LookupError):
        provider.read(lookup)


@pytest.mark.parametrize("bad", ["source", "entry", "waveform", "rows"])
def test_cache_mismatch(tmp_path, records, acquisition, bad):
    source, record, w = setup_source(tmp_path, records, acquisition)
    path = tmp_path / "partial.npz"
    altered = w.copy()
    if bad == "waveform":
        altered[0, 710] = 0
    np.savez(path, waveform=altered[None])
    provider = WaveformProvider(lambda _: record, (source,), acquisition)
    if bad == "source":
        with pytest.raises(ValueError):
            provider.register_cache(
                artifact(path), (record,), entries=[0], historical_source_sha256="f" * 64
            )
    else:
        provider.register_cache(
            artifact(path, rows=2 if bad == "rows" else 1),
            (record,),
            entries=[5 if bad == "entry" else 0],
            historical_source_sha256=record.source.file_sha256,
        )
        assert provider.locate(record.source.source_id).status == "mismatch"


@pytest.mark.parametrize(
    "corruption", [None, "ttt", "mask", "length", "counter", "stride", "truncated"]
)
def test_raw_header_and_stride(tmp_path, records, acquisition, corruption):
    source, record, w = setup_source(tmp_path, records, acquisition)
    path = tmp_path / "selected.dat"
    fields = [record.ttt, record.event_id, 1030, 15, 0, record.board_event_counter]
    for name, index in [("ttt", 0), ("mask", 3), ("length", 2), ("counter", 5)]:
        if corruption == name:
            fields[index] += 1
    data = RAW_HEADER.pack(*fields) + w.astype("<u2").tobytes()
    path.write_bytes(data[:-2] if corruption == "truncated" else data)
    if corruption == "stride":
        with pytest.raises(ValueError):
            RawIndex(
                source_file_sha256=record.source.file_sha256,
                artifact=artifact(path, format="raw"),
                record_length_samples=1030,
                channel_mask=15,
                event_count=1,
                stride_bytes=8260,
            )
        return
    index = RawIndex(
        source_file_sha256=record.source.file_sha256,
        artifact=artifact(path, format="raw"),
        record_length_samples=1030,
        channel_mask=15,
        event_count=1,
        stride_bytes=8264,
    )
    provider = WaveformProvider(lambda _: record, (source,), acquisition, raw_indexes=(index,))
    lookup = provider.locate(record.source.source_id)
    assert lookup.status == ("available" if corruption is None else "mismatch")
    if corruption is None:
        np.testing.assert_array_equal(provider.read(lookup), w)


def test_partial_mask_does_not_imply_no_signal(tmp_path, records, acquisition):
    source, record, w = setup_source(tmp_path, records, acquisition)
    channels = list(record.channels)
    channels[2] = ChannelScalars(
        channel=2,
        status="unobserved",
        reason="absent",
        **{field: None for field in BRANCH_FIELDS.values()},
    )
    record = record.validated_replace(channel_mask=11, channels=tuple(channels))
    path = tmp_path / "partial.dat"
    path.write_bytes(RAW_HEADER.pack(record.ttt, 0, 1030, 11, 0, 0) + w[[0, 1, 3]].tobytes())
    index = RawIndex(
        source_file_sha256=record.source.file_sha256,
        artifact=artifact(path, format="raw"),
        record_length_samples=1030,
        channel_mask=11,
        event_count=1,
        stride_bytes=6204,
    )
    provider = WaveformProvider(lambda _: record, (source,), acquisition, raw_indexes=(index,))
    lookup = provider.locate(record.source.source_id)
    assert lookup.status == "available"
    result = provider.read(lookup)
    assert not np.any(result[2])
    assert record.channels[2].status == "unobserved"


def test_raw_index_from_explicit_metadata(tmp_path, records, acquisition):
    source, _, _ = setup_source(tmp_path, records, acquisition)
    metadata = dict(
        raw_output_sha256="a" * 64,
        raw_format_version=1,
        raw_event_header_bytes=24,
        raw_event_bytes=8264,
        hardware=dict(record_length=1030, record_mask=15),
    )
    index = RawIndex.from_metadata(source, metadata, raw_path=tmp_path / "not-connected.dat")
    assert index.event_count == 1
    assert index.artifact.sha256 == "a" * 64
    assert not Path(index.artifact.path).exists()
