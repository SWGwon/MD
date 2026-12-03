"""Bounded RAW/cache access. Missing RAW is an ordinary lookup result."""

import hashlib
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

import numpy as np
from pydantic import model_validator

from ibd_analysis.contracts import ArtifactRef, WaveformLookup, content_hash
from ibd_analysis.contracts.base import ContractModel, PositiveInt, Sha256

RAW_HEADER = struct.Struct("<QIIHHI")


def file_sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def file_stamp(path):
    stat = Path(path).stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


class VerifiedFiles:
    """SHA verified once per immutable filesystem snapshot, never size/mtime alone."""

    def __init__(self):
        self._verified = {}

    def check(self, path, sha):
        path = Path(path).resolve()
        before = file_stamp(path)
        if self._verified.get((path, sha)) == before:
            return before
        if file_sha256(path) != sha or file_stamp(path) != before:
            raise ValueError("source/artifact SHA256 mismatch or file changed while verifying")
        self._verified[path, sha] = before
        return before


class RawIndex(ContractModel):
    source_file_sha256: Sha256
    artifact: ArtifactRef
    format_version: Literal[1] = 1
    header_bytes: Literal[24] = 24
    record_length_samples: PositiveInt
    channel_mask: PositiveInt
    event_count: PositiveInt
    stride_bytes: PositiveInt

    @classmethod
    def from_metadata(cls, source, raw_metadata, *, raw_path=None):
        """Bind an explicitly supplied source run-metadata snapshot to a RAW location."""
        path = raw_path or source.resolved_raw_path
        if path is None or source.input_fingerprint.sha256 is None:
            raise ValueError("RAW indexing requires a locator path and full source fingerprint")
        hardware = raw_metadata["hardware"]
        return cls(
            source_file_sha256=source.input_fingerprint.sha256,
            artifact=ArtifactRef(
                path=str(path),
                sha256=raw_metadata["raw_output_sha256"],
                format="raw",
                rows=source.entry_count,
            ),
            format_version=raw_metadata["raw_format_version"],
            header_bytes=raw_metadata["raw_event_header_bytes"],
            record_length_samples=hardware["record_length"],
            channel_mask=hardware["record_mask"],
            event_count=source.entry_count,
            stride_bytes=raw_metadata["raw_event_bytes"],
        )

    @model_validator(mode="after")
    def layout(self) -> Self:
        if self.artifact.format != "raw" or not 0 < self.channel_mask <= 255:
            raise ValueError("DT5730 v1 RAW requires a nonempty 8-channel mask and raw artifact")
        if self.stride_bytes != 24 + self.channel_mask.bit_count() * self.record_length_samples * 2:
            raise ValueError("RAW header/channel mask/length/stride mismatch")
        if self.artifact.rows is not None and self.artifact.rows != self.event_count:
            raise ValueError("RAW artifact row count mismatch")
        return self


@dataclass(frozen=True)
class CacheRow:
    source_id: str
    artifact: ArtifactRef
    waveform_key: str
    row: int
    side: int | None = None


def make_lookup(source, status, kind="raw", artifact=None, row=None, reason="", evidence=()):
    return WaveformLookup(
        source=source,
        lookup_id="lookup:v1:"
        + content_hash(
            [
                "waveform-lookup",
                1,
                source.source_id,
                kind,
                artifact.sha256 if artifact else None,
                row,
            ]
        ),
        status=status,
        kind=kind,
        artifact=artifact,
        record_index=row,
        reason=reason,
        verification_evidence=evidence,
    )


def waveform_scalars(waveform, acquisition):
    """Recompute only the source schema3 definition, including signed clipped gates."""
    w = np.asarray(waveform)
    if w.dtype != np.uint16 or w.ndim != 2 or w.shape[0] != 4 or w.shape[1] == 0:
        raise ValueError("waveform must be uint16 [4, samples]")
    if np.any(w >= 2**acquisition.adc_bits):
        raise ValueError("waveform exceeds ADC bit range")
    baseline = w[:, : acquisition.baseline_samples].mean(axis=1)
    directed = np.stack(
        [
            baseline[ch] - w[ch].astype(float)
            if acquisition.polarity[ch] == "falling"
            else w[ch].astype(float) - baseline[ch]
            for ch in range(4)
        ]
    )
    peaks = directed.argmax(axis=1)
    height = np.maximum(0, directed[np.arange(4), peaks])
    charge = np.array([directed[ch, max(0, p - 10) : p + 20].sum() for ch, p in enumerate(peaks)])
    return dict(
        Baseline=baseline,
        PulseHeight=height,
        Charge=charge,
        ShortCharge=charge,
        PulseStart_T0=peaks * 2,
    )


def verify_waveform(waveform, record, acquisition):
    from ibd_analysis.features.core import BRANCH_FIELDS

    if waveform.shape != (4, record.record_length_samples):
        raise ValueError("waveform record length mismatch")
    scalars = waveform_scalars(waveform, acquisition)
    for channel in record.channels:
        if record.channel_mask & (1 << channel.channel):
            for branch, field in BRANCH_FIELDS.items():
                expected = getattr(channel, field)
                actual = scalars[branch][channel.channel]
                if expected is None or not np.isclose(actual, expected, atol=1e-7, rtol=1e-12):
                    raise ValueError(
                        f"waveform/source entry mismatch: ch{channel.channel} {branch}"
                    )


class WaveformProvider:
    def __init__(
        self, record_resolver, sources, acquisition, *, raw_indexes=(), max_cache_rows=4096
    ):
        self.record_resolver = record_resolver
        self.sources = {s.file_id: s for s in sources}
        self.acquisition = acquisition
        self.raw_indexes = {i.source_file_sha256: i for i in raw_indexes}
        if len(self.raw_indexes) != len(raw_indexes):
            raise ValueError("duplicate RAW index")
        self.max_cache_rows = max_cache_rows
        self.cache_rows = {}
        self.files = VerifiedFiles()

    def register_cache(
        self,
        artifact,
        records,
        *,
        entries,
        waveform_key="waveform",
        sides=None,
        historical_source_sha256,
    ):
        """Register only explicit file+entry matches. NPZ headers are not invented.

        Callers restore old file_index through the historical manifest first. The
        old full source hash, or a fingerprinted audit binding, must match the source.
        Individual waveforms are checked against that record's scalar values on locate/read.
        """
        if artifact.format != "npz" or len(records) > self.max_cache_rows:
            raise ValueError("only bounded NPZ waveform caches are supported")
        if len(records) != len(entries) or (sides is not None and len(sides) != len(records)):
            raise ValueError("cache row mapping length mismatch")
        self.files.check(artifact.path, artifact.sha256)
        pending = {}
        for i, (record, entry) in enumerate(zip(records, entries, strict=True)):
            if (
                record.source.file_sha256 != historical_source_sha256
                or type(entry) is not int
                or entry < 0
            ):
                raise ValueError("historical source fingerprint or row index mismatch")
            self._verify_source(record)
            side = sides[i] if sides is not None else None
            if side is not None and (type(side) is not int or side not in (0, 1)):
                raise ValueError("candidate waveform side must be 0/1")
            key = record.source.source_id
            mapped = CacheRow(key, artifact, waveform_key, entry, side)
            if key in pending or key in self.cache_rows:
                raise ValueError("duplicate waveform source mapping")
            pending[key] = mapped
        self.cache_rows.update(pending)

    def _verify_source(self, record):
        source = self.sources.get(record.source.file_id)
        if (
            source is None
            or (record.source.tree_name, record.source.tree_cycle)
            != (source.tree_name, source.tree_cycle)
            or record.source.entry_index >= source.entry_count
        ):
            raise ValueError("waveform source does not belong to supplied file/tree")
        self.files.check(source.input_fingerprint.path, record.source.file_sha256)
        return source

    def _cache_read(self, mapped, record):
        before = self.files.check(mapped.artifact.path, mapped.artifact.sha256)
        with zipfile.ZipFile(mapped.artifact.path) as archive:
            if sum(member.file_size for member in archive.infolist()) > 128 * 1024**2:
                raise ValueError("waveform NPZ exceeds bounded uncompressed size")
        with np.load(mapped.artifact.path, allow_pickle=False) as cache:
            waveforms = cache[mapped.waveform_key]
            if waveforms.shape[0] > self.max_cache_rows or (
                mapped.artifact.rows is not None and waveforms.shape[0] != mapped.artifact.rows
            ):
                raise ValueError("waveform cache row count exceeds bound or artifact declaration")
            if not 0 <= mapped.row < len(waveforms):
                raise ValueError("cache row outside artifact")
            if "entry" in cache:
                entries = cache["entry"]
                expected_shape = (
                    (len(waveforms), 2) if mapped.side is not None else (len(waveforms),)
                )
                if entries.shape != expected_shape or entries.dtype.kind not in "iu":
                    raise ValueError(
                        "cache entry mapping must be an integer array matching rows/sides"
                    )
                entry = entries[mapped.row]
                if mapped.side is not None:
                    entry = entry[mapped.side]
                if int(entry) != record.source.entry_index:
                    raise ValueError("cache source entry mismatch")
            waveform = waveforms[mapped.row]
            if mapped.side is not None:
                waveform = waveform[mapped.side]
            waveform = waveform.copy()
        if file_stamp(mapped.artifact.path) != before:
            raise ValueError("waveform cache changed during read")
        verify_waveform(waveform, record, self.acquisition)
        waveform.setflags(write=False)
        return waveform

    def _raw_read(self, index, record):
        if index.source_file_sha256 != record.source.file_sha256:
            raise ValueError("RAW index/source hash mismatch")
        if index.event_count != self.sources[record.source.file_id].entry_count:
            raise ValueError("RAW/source entry count mismatch")
        before = self.files.check(index.artifact.path, index.artifact.sha256)
        if before[2] != index.event_count * index.stride_bytes:
            raise ValueError("RAW size is inconsistent with fixed stride/count")
        with Path(index.artifact.path).open("rb") as stream:
            stream.seek(record.source.entry_index * index.stride_bytes)
            data = stream.read(index.stride_bytes)
        if len(data) != index.stride_bytes or file_stamp(index.artifact.path) != before:
            raise ValueError("short or changing RAW record")
        ttt, event_id, length, mask, pattern, counter = RAW_HEADER.unpack(data[:24])
        if (
            (ttt, event_id, length, mask)
            != (record.ttt, record.event_id, record.record_length_samples, record.channel_mask)
            or (mask != index.channel_mask or length != index.record_length_samples)
            or (record.board_event_counter is not None and counter != record.board_event_counter)
        ):
            raise ValueError("RAW header TTT/ID/length/mask/counter mapping mismatch")
        payload = np.frombuffer(data[24:], dtype="<u2").reshape(mask.bit_count(), length)
        waveform = np.zeros((4, length), dtype=np.uint16)
        offset = 0
        for ch in range(8):
            if mask & (1 << ch):
                if ch < 4:
                    waveform[ch] = payload[offset]
                offset += 1
        verify_waveform(waveform, record, self.acquisition)
        waveform.setflags(write=False)
        return waveform

    def locate(self, source_id):
        record = self.record_resolver(source_id)
        if record.source.source_id != source_id:
            raise ValueError("record resolver returned a different source")
        mapped = self.cache_rows.get(source_id)
        index = self.raw_indexes.get(record.source.file_sha256)
        artifact = mapped.artifact if mapped else (index.artifact if index else None)
        row = (
            mapped.row * 2 + mapped.side
            if mapped and mapped.side is not None
            else mapped.row
            if mapped
            else record.source.entry_index
            if index
            else None
        )
        kind = "validated_waveform_cache" if mapped else "raw"
        if artifact is None or not Path(artifact.path).is_file():
            return make_lookup(
                record.source,
                "missing",
                kind,
                artifact,
                row,
                "이 사건의 파형 미연결; scalar 분석 가능",
            )
        try:
            self._verify_source(record)
            if mapped:
                self._cache_read(mapped, record)
            else:
                self._raw_read(index, record)
        except (ValueError, OSError, KeyError, IndexError, zipfile.BadZipFile) as error:
            return make_lookup(record.source, "mismatch", kind, artifact, row, str(error))
        return make_lookup(
            record.source,
            "available",
            kind,
            artifact,
            row,
            "selected waveform matched to source file/tree/entry",
            (
                "source full SHA256 checked",
                "artifact SHA256 checked",
                "schema3 waveform/scalar match",
                "historical cache binding; RAW not revalidated"
                if mapped
                else "RAW header/stride/TTT/mask/length/counter checked",
            ),
        )

    def read(self, lookup):
        if lookup.status != "available":
            raise LookupError(lookup.reason)
        current = self.locate(lookup.source.source_id)
        if current != lookup or current.status != "available":
            raise LookupError("stale or mismatched waveform lookup")
        record = self.record_resolver(lookup.source.source_id)
        mapped = self.cache_rows.get(lookup.source.source_id)
        return (
            self._cache_read(mapped, record)
            if mapped
            else self._raw_read(self.raw_indexes[record.source.file_sha256], record)
        )
