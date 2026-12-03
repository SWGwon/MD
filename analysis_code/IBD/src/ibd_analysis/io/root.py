"""ROOT/Parquet reader implementing contracts.RecordReader without GUI imports."""

import hashlib
from collections.abc import Iterator, Sequence
from contextlib import nullcontext

import numpy as np
import uproot

from ibd_analysis.contracts import (
    SCALAR_DTYPES,
    ChannelScalars,
    ColumnBatch,
    DatasetManifest,
    QualityFlag,
    Segment,
    SourceEventRef,
    SourceFile,
    SourceRecord,
    canonical_json,
    validate_event_context,
)
from ibd_analysis.timebase import local_nanoseconds

from .cache import ScalarCache, sha256_file, stat_signature, validate_chunk_entries
from .root_metadata import ROOT_BRANCHES, RootInputError, latest_tree


class RootReader:
    """Every iterator yields every source row once, with no halo or main cuts.

    A fresh reader verifies complete source bytes once per file even when reading
    an existing cache. Subsequent operations compare strong filesystem signatures.
    Cache-only/offline operation is deliberately not implicit.

    register_sources(candidate refs) or read_source(ref) avoids reverse lookup of
    opaque source IDs. An unregistered read_record remains correct but has an O(N)
    hash-only cold lookup; it does not rescan ROOT scalars or allocate N row objects.
    """

    def __init__(self, *, cache: ScalarCache | None = None):
        self.cache = cache
        self._verified: dict[str, tuple[str, dict]] = {}
        self._sources: dict[str, SourceEventRef] = {}

    def register_sources(self, sources: Sequence[SourceEventRef]) -> None:
        for source in sources:
            checked = SourceEventRef.model_validate(source)
            self._sources[checked.source_id] = checked

    def _verify(self, source: SourceFile) -> dict:
        path = source.input_fingerprint.path
        signature = stat_signature(path)
        sha = source.input_fingerprint.sha256
        if self._verified.get(path) != (sha, signature):
            if (
                signature["size_bytes"] != source.input_fingerprint.size_bytes
                or sha256_file(path) != sha
                or stat_signature(path) != signature
            ):
                raise RootInputError("source_changed", f"source no longer matches manifest: {path}")
            self._verified[path] = sha, signature
        return signature

    @staticmethod
    def _unchanged(source: SourceFile, signature: dict):
        if stat_signature(source.input_fingerprint.path) != signature:
            raise RootInputError("source_changed", "source changed during reading")

    def iter_batches(
        self,
        manifest: DatasetManifest,
        *,
        segment_ids: Sequence[str] | None = None,
        chunk_entries: int = 100_000,
    ) -> Iterator[ColumnBatch]:
        validate_chunk_entries(chunk_entries)
        manifest.require_analysis_ready()
        by_id = {s.segment_id: s for s in manifest.segments}
        if isinstance(segment_ids, str):
            raise TypeError("segment_ids must be a sequence, not a string")
        selected = set(by_id) if segment_ids is None else set(segment_ids)
        if not selected.issubset(by_id):
            raise ValueError("unknown segment ID requested")
        if segment_ids is not None and len(selected) != len(segment_ids):
            raise ValueError("duplicate segment ID requested")
        files = {f.file_id: f for f in manifest.files}
        # Dataset models permit arbitrary segment order; source rows must still be
        # emitted in numeric part/entry order, regardless of selection order.
        ordered = sorted(manifest.segments, key=lambda s: (files[s.file_id].part, s.entry_start))
        for segment in ordered:
            if segment.segment_id not in selected:
                continue
            source = files[segment.file_id]
            signature = self._verify(source)
            previous_ttt = None
            if self.cache and self.cache.has(source, segment):
                for batch in self.cache.iter_batches(source, segment, chunk_entries=chunk_entries):
                    self._validate_time(batch)
                    previous_ttt = self._validate_carry(batch, previous_ttt)
                    self._unchanged(source, signature)
                    yield batch
                self._unchanged(source, signature)
                continue
            context = self.cache.writer(source, segment) if self.cache else nullcontext()
            with context as writer:
                with uproot.open(
                    source.input_fingerprint.path, array_cache=None, object_cache=None
                ) as root:
                    tree, cycles = latest_tree(root)
                    if cycles[-1] != source.tree_cycle or tree.num_entries != source.entry_count:
                        raise RootInputError(
                            "source_changed", "tree differs from verified manifest"
                        )
                    cursor = segment.entry_start
                    for arrays in tree.iterate(
                        ROOT_BRANCHES,
                        entry_start=segment.entry_start,
                        entry_stop=segment.entry_stop,
                        step_size=chunk_entries,
                        library="np",
                    ):
                        stop = cursor + len(arrays["SyncTime_TTT"])
                        batch = self._batch(segment, cursor, stop, arrays)
                        self._validate_time(batch)
                        previous_ttt = self._validate_carry(batch, previous_ttt)
                        self._unchanged(source, signature)
                        if writer:
                            writer.write(batch)
                        yield batch
                        cursor = stop
                    if cursor != segment.entry_stop:
                        raise RootInputError("short_read", "ROOT did not return every source entry")
                self._unchanged(source, signature)

    @staticmethod
    def _validate_carry(batch: ColumnBatch, previous_ttt: int | None) -> int:
        ttt = batch.columns["SyncTime_TTT"]
        if previous_ttt is not None and int(ttt[0]) < previous_ttt:
            raise RootInputError("time_mismatch", "TTT reset across chunks inside one segment")
        return int(ttt[-1])

    @staticmethod
    def _batch(segment: Segment, start: int, stop: int, arrays: dict) -> ColumnBatch:
        columns = {
            name: arrays[name].astype(SCALAR_DTYPES[name], copy=False) for name in ROOT_BRANCHES
        }
        columns["entry_index"] = np.arange(start, stop, dtype=np.int64)
        columns["local_ns"] = local_nanoseconds(columns["SyncTime_TTT"], segment.first_ttt)
        return ColumnBatch(segment, start, stop, columns)

    @staticmethod
    def _validate_time(batch: ColumnBatch):
        ttt = batch.columns["SyncTime_TTT"]
        segment = batch.segment
        if (
            np.any(ttt[1:] < ttt[:-1])
            or np.any(ttt > segment.last_ttt)
            or not np.array_equal(
                batch.columns["local_ns"], local_nanoseconds(ttt, segment.first_ttt)
            )
        ):
            raise RootInputError("time_mismatch", "batch time differs from manifest segment")
        if (batch.entry_start == segment.entry_start and int(ttt[0]) != segment.first_ttt) or (
            batch.entry_stop == segment.entry_stop and int(ttt[-1]) != segment.last_ttt
        ):
            raise RootInputError("time_mismatch", "segment endpoint TTT differs from source")

    def read_waveforms(self, source, entries):
        """Read contiguous ROOT waveforms bound to the same verified source bytes."""
        entries = np.asarray(entries)
        if not len(entries) or not np.array_equal(entries, np.arange(entries[0], entries[-1] + 1)):
            raise ValueError("waveform loading requires contiguous source entries")
        signature = self._verify(source)
        with uproot.open(
            source.input_fingerprint.path, array_cache=None, object_cache=None
        ) as root:
            tree, cycles = latest_tree(root)
            if cycles[-1] != source.tree_cycle or tree.num_entries != source.entry_count:
                raise RootInputError("source_changed", "waveform tree differs from manifest")
            branches = [f"Waveform_CH{ch}" for ch in range(4)]
            if any(branch not in tree for branch in branches):
                raise ValueError("waveform profile requires ROOT waveforms CH0..3")
            values = tree.arrays(
                branches, entry_start=int(entries[0]), entry_stop=int(entries[-1]) + 1, library="np"
            )
            waveforms = np.stack([np.stack(values[key]) for key in branches], axis=1)
        self._unchanged(source, signature)
        return waveforms

    def read_source(self, manifest: DatasetManifest, source: SourceEventRef) -> SourceRecord:
        """Direct random access for S02/S03/S06 callers that already hold source refs."""
        manifest.require_analysis_ready()
        source = SourceEventRef.model_validate(source)
        files = {f.file_id: f for f in manifest.files}
        item = files.get(source.file_id)
        if item is None or (source.tree_name, source.tree_cycle) != (
            item.tree_name,
            item.tree_cycle,
        ):
            raise LookupError("source is not a member of this manifest")
        segment = next(
            (
                s
                for s in manifest.segments
                if s.file_id == source.file_id
                and s.entry_start <= source.entry_index < s.entry_stop
            ),
            None,
        )
        if segment is None:
            raise LookupError("source entry is outside the manifest")
        signature = self._verify(item)
        with uproot.open(item.input_fingerprint.path, array_cache=None, object_cache=None) as root:
            tree, cycles = latest_tree(root)
            if cycles[-1] != item.tree_cycle or tree.num_entries != item.entry_count:
                raise RootInputError("source_changed", "tree differs from verified manifest")
            arrays = tree.arrays(
                ROOT_BRANCHES,
                entry_start=source.entry_index,
                entry_stop=source.entry_index + 1,
                library="np",
            )
        self._unchanged(item, signature)
        batch = self._batch(segment, source.entry_index, source.entry_index + 1, arrays)
        self._validate_time(batch)
        row = {name: value[0].item() for name, value in batch.columns.items()}
        channels = []
        fields = {
            "charge_adc_sample": "Charge",
            "short_charge_adc_sample": "ShortCharge",
            "height_adc": "PulseHeight",
            "baseline_adc": "Baseline",
            "peak_time_ns": "PulseStart_T0",
        }
        for channel in range(4):
            observed = bool(row["ChannelMask"] & (1 << channel))
            values = {key: row[f"{branch}_CH{channel}"] for key, branch in fields.items()}
            nonfinite = [key for key, value in values.items() if not np.isfinite(value)]
            if not observed:
                values = {key: None for key in fields}
                status, mask, reason = (
                    "unobserved",
                    int(QualityFlag.MISSING_CHANNEL),
                    "absent from ChannelMask (recording mask)",
                )
            elif nonfinite:
                values = {key: None if key in nonfinite else value for key, value in values.items()}
                status, mask, reason = (
                    "invalid",
                    int(QualityFlag.NONFINITE),
                    "nonfinite source scalar: " + ", ".join(nonfinite),
                )
            else:
                status, mask, reason = "valid", 0, None
            channels.append(
                ChannelScalars(
                    channel=channel, status=status, qc_mask=mask, reason=reason, **values
                )
            )
        record = SourceRecord(
            source=source,
            segment_id=segment.segment_id,
            event_id=row["EventID"],
            board_event_counter=row["BoardEventCounter"],
            run_number=item.run_number,
            ttt=row["SyncTime_TTT"],
            local_ns=row["local_ns"],
            channel_mask=row["ChannelMask"],
            record_length_samples=row["RecordLength"],
            channels=tuple(channels),
        )
        validate_event_context(record, segment)
        self._sources[source.source_id] = source
        return record

    def read_record(self, manifest: DatasetManifest, source_id: str) -> SourceRecord:
        import re

        if not isinstance(source_id, str) or not re.fullmatch(r"event:v1:[0-9a-f]{64}", source_id):
            raise ValueError("invalid source ID")
        manifest.require_analysis_ready()
        source = self._sources.get(source_id)
        if source is None:
            for item in manifest.files:
                # Equivalent canonical SHA prefix; no N Pydantic objects or ROOT reads.
                prefix = (
                    canonical_json(
                        [
                            "source-event",
                            1,
                            item.input_fingerprint.sha256,
                            item.tree_name,
                            item.tree_cycle,
                        ]
                    )[:-1]
                    + ","
                )
                seed = hashlib.sha256(prefix.encode("utf-8"))
                for entry in range(item.entry_count):
                    digest = seed.copy()
                    digest.update(f"{entry}]".encode("ascii"))
                    if "event:v1:" + digest.hexdigest() == source_id:
                        source = SourceEventRef.create(
                            item.input_fingerprint.sha256, item.tree_cycle, entry, item.tree_name
                        )
                        break
                if source is not None:
                    break
        if source is None:
            raise LookupError("source ID not in manifest")
        return self.read_source(manifest, source)


def iter_batches(
    manifest: DatasetManifest,
    *,
    segment_ids: Sequence[str] | None = None,
    chunk_entries: int = 100_000,
) -> Iterator[ColumnBatch]:
    return RootReader().iter_batches(manifest, segment_ids=segment_ids, chunk_entries=chunk_entries)


def read_record(manifest: DatasetManifest, source_id: str) -> SourceRecord:
    return RootReader().read_record(manifest, source_id)
