import numpy as np
import pytest

from ibd_analysis.contracts import TimeInterval
from ibd_analysis.io.cache import CacheIntegrityError, ScalarCache, scalar_dependencies
from ibd_analysis.io.manifest import build_manifest
from ibd_analysis.io.root import RootReader
from ibd_analysis.timebase import apply_exclusions, coarse_kst, contains, local_nanoseconds


@pytest.mark.parametrize("write_chunk,read_chunk", [(1, 3), (4, 1), (6, 20)])
def test_cache_reopen_typed_parity_and_selection(root_factory, tmp_path, write_chunk, read_chunk):
    p, _ = root_factory(overrides={"Charge_CH0": np.array([np.nan, -np.inf, -2, 0, 1, np.inf])})
    m = build_manifest([p])
    cache = ScalarCache(tmp_path / "cache")
    expected = list(RootReader(cache=cache).iter_batches(m, chunk_entries=write_chunk))
    reopened = list(
        RootReader(cache=ScalarCache(cache.directory)).iter_batches(m, chunk_entries=read_chunk)
    )
    for name in expected[0].columns:
        actual = np.concatenate([b.columns[name] for b in reopened])
        np.testing.assert_array_equal(actual, np.concatenate([b.columns[name] for b in expected]))
        assert actual.dtype == expected[0].columns[name].dtype
    assert cache.inspect(m.files[0], m.segments[0])["rows"] == 6
    data_path = cache.path_for(m.files[0], m.segments[0]) / "data.parquet"
    assert data_path.stat().st_mode & 0o222 == 0


def test_cancel_does_not_publish_partial_cache(root_factory, tmp_path):
    p, _ = root_factory()
    m = build_manifest([p])
    cache = ScalarCache(tmp_path / "cache")
    iterator = RootReader(cache=cache).iter_batches(m, chunk_entries=2)
    next(iterator)
    assert not cache.has(m.files[0], m.segments[0])
    iterator.close()
    assert list(cache.directory.iterdir()) == []
    assert sum(b.entry_stop - b.entry_start for b in RootReader(cache=cache).iter_batches(m)) == 6
    assert cache.has(m.files[0], m.segments[0])


def test_corrupt_cache_never_silently_reused(root_factory, tmp_path):
    p, _ = root_factory()
    m = build_manifest([p])
    cache = ScalarCache(tmp_path / "cache")
    list(RootReader(cache=cache).iter_batches(m))
    data = cache.path_for(m.files[0], m.segments[0]) / "data.parquet"
    data.chmod(0o644)
    with data.open("r+b") as stream:
        stream.seek(10)
        stream.write(b"corruption")
    with pytest.raises(CacheIntegrityError, match="checksum"):
        list(RootReader(cache=cache).iter_batches(m))


def test_cache_dependencies_exclude_gti_but_include_content(root_factory):
    p1, _ = root_factory(1)
    p2, _ = root_factory(2)
    m = build_manifest([p1, p2])
    old = m.segments[0]
    edited = apply_exclusions(
        old, bad_intervals=[TimeInterval(start_ns=16, stop_ns=32, reason="DQ")]
    )
    assert scalar_dependencies(m.files[0], old) == scalar_dependencies(m.files[0], edited)
    assert scalar_dependencies(m.files[0], old) != scalar_dependencies(m.files[1], m.segments[1])


def test_gti_explicit_half_open_exclusions_and_empty(root_factory):
    p, _ = root_factory()
    segment = build_manifest([p]).segments[0]
    bad = [
        TimeInterval(start_ns=16, stop_ns=32, reason="bad1"),
        TimeInterval(start_ns=24, stop_ns=48, reason="bad2"),
    ]
    unknown = [TimeInterval(start_ns=40, stop_ns=64, reason="missing stream")]
    result = apply_exclusions(segment, bad_intervals=bad, stream_unknown_intervals=unknown)
    assert [(i.start_ns, i.stop_ns) for i in result.good_intervals] == [(0, 16), (64, 80)]
    assert contains(
        result.good_intervals, np.array([0, 15, 16, 48, 63, 64, 79, 80], dtype=np.int64)
    ).tolist() == [True, True, False, False, False, True, True, False]
    assert apply_exclusions(result) == result
    empty = segment.validated_replace(good_intervals=())
    assert apply_exclusions(empty).good_intervals == ()
    with pytest.raises(ValueError, match="outside"):
        apply_exclusions(
            segment, bad_intervals=[TimeInterval(start_ns=70, stop_ns=90, reason="bad")]
        )
    assert segment.last_ttt == 110  # GTI stop does not delete the final source record.


def test_time_differences_overflow_unsigned_and_coarse_anchor(root_factory):
    assert local_nanoseconds(
        np.array([2**64 - 3, 2**64 - 1], dtype=np.uint64), 2**64 - 3
    ).tolist() == [0, 16]
    with pytest.raises(ValueError, match="before segment"):
        local_nanoseconds(np.array([2], dtype=np.uint64), 100)
    with pytest.raises(OverflowError):
        local_nanoseconds(np.array([2**63], dtype=np.uint64), 0)
    p, _ = root_factory()
    anchor = build_manifest([p]).segments[0].wall_clock_anchor
    assert coarse_kst(anchor, 999_999_999) == coarse_kst(anchor, 0)
    assert (coarse_kst(anchor, 1_000_000_000) - coarse_kst(anchor, 0)).total_seconds() == 1
    assert coarse_kst(anchor, 0).utcoffset().total_seconds() == 9 * 3600


def test_changed_source_cannot_reuse_old_scalar_cache(root_factory, tmp_path):
    path, _ = root_factory()
    old = build_manifest([path])
    cache = ScalarCache(tmp_path / "cache")
    list(RootReader(cache=cache).iter_batches(old))
    root_factory(overrides={"Charge_CH1": np.full(6, -37.0)})
    new = build_manifest([path])
    assert old.files[0].file_id != new.files[0].file_id
    assert not cache.has(new.files[0], new.segments[0])
    actual = list(RootReader(cache=cache).iter_batches(new))
    assert actual[0].columns["Charge_CH1"].tolist() == [-37.0] * 6
    assert cache.has(old.files[0], old.segments[0])  # immutable old key is retained


def test_source_changed_mid_iteration_aborts_cache(root_factory, tmp_path):
    from ibd_analysis.io.root_metadata import RootInputError

    path, _ = root_factory()
    manifest = build_manifest([path])
    cache = ScalarCache(tmp_path / "cache")
    stream = RootReader(cache=cache).iter_batches(manifest, chunk_entries=2)
    next(stream)
    with path.open("ab") as output:
        output.write(b"changed")
    with pytest.raises(RootInputError, match="changed during"):
        next(stream)
    assert list(cache.directory.iterdir()) == []


def test_cache_reads_respect_current_gti_snapshot(root_factory, tmp_path):
    p, _ = root_factory()
    m = build_manifest([p])
    cache = ScalarCache(tmp_path / "cache")
    list(RootReader(cache=cache).iter_batches(m))
    edited = m.validated_replace(segments=(m.segments[0].validated_replace(good_intervals=()),))
    batches = list(RootReader(cache=cache).iter_batches(edited))
    assert batches[0].segment.good_intervals == ()
    assert sum(b.entry_stop - b.entry_start for b in batches) == 6
