"""Content-addressed immutable scalar Parquet and explicit full-file hash memoization.

No default cache directory and no writes to an input directory. S06 chooses an
output location. A segment is published only after every row and checksum exists.
"""

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ibd_analysis.contracts import SCALAR_DTYPES, ColumnBatch, Segment, SourceFile, content_hash

from .root_metadata import READER_VERSION, ROOT_BRANCHES, strict_json

CACHE_VERSION = "s01-scalar-parquet-1.0.0"


class CacheIntegrityError(ValueError):
    pass


def stat_signature(path: str | Path) -> dict:
    stat = Path(path).stat()
    return {
        "size_bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "ctime_ns": stat.st_ctime_ns,
        "device": stat.st_dev,
        "inode": stat.st_ino,
    }


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while block := stream.read(4 * 1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path: str | Path, value: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        _sync_directory(path.parent)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _sync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


class FileHashCache:
    """Reuse a previously computed SHA only on identical path/dev/inode/size/mtime/ctime.

    This is a local non-adversarial filesystem memo, not proof against tampering
    with the memo itself. force=True performs a new full byte scan. RootReader
    independently performs one full scan per source per reader instance.
    """

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self.hits = self.misses = 0

    def fingerprint(self, path: str | Path, *, force: bool = False) -> tuple[str, dict, str]:
        path = Path(path).resolve(strict=True)
        before = stat_signature(path)
        index = self.directory / f"{content_hash(str(path))}.json"
        if not force and index.exists():
            saved = strict_json(index.read_text())
            if saved.get("signature") == before and saved.get("path") == str(path):
                sha = saved.get("sha256", "")
                if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
                    raise CacheIntegrityError("invalid memoized file SHA256")
                self.hits += 1
                return sha, before, "memoized_full_sha256"
        sha = sha256_file(path)
        if stat_signature(path) != before:
            raise CacheIntegrityError("source changed while hashing")
        atomic_json(index, {"path": str(path), "sha256": sha, "signature": before})
        self.misses += 1
        return sha, before, "full_byte_scan"


def scalar_dependencies(source: SourceFile, segment: Segment) -> dict:
    if source.file_id != segment.file_id:
        raise ValueError("cache source and segment disagree")
    return {
        "format_version": CACHE_VERSION,
        "reader_version": READER_VERSION,
        "file_sha256": source.input_fingerprint.sha256,
        "tree_name": source.tree_name,
        "tree_cycle": source.tree_cycle,
        "branches": list(ROOT_BRANCHES),
        "branch_types": {k: source.branches[k] for k in ROOT_BRANCHES},
        "dsp": source.dsp.model_dump(mode="json"),
        "dtypes": SCALAR_DTYPES,
        "segment_id": segment.segment_id,
        "entry_start": segment.entry_start,
        "entry_stop": segment.entry_stop,
        "first_ttt": segment.first_ttt,
        "last_ttt": segment.last_ttt,
        "ttt_tick_ns": 8,
    }


def _arrow_schema() -> pa.Schema:
    return pa.schema(
        [(key, pa.from_numpy_dtype(np.dtype(dtype))) for key, dtype in SCALAR_DTYPES.items()]
    )


class ScalarCache:
    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self._verified: dict[str, tuple[dict, dict]] = {}

    def path_for(self, source: SourceFile, segment: Segment) -> Path:
        return self.directory / content_hash(scalar_dependencies(source, segment))

    def has(self, source: SourceFile, segment: Segment) -> bool:
        return self.path_for(source, segment).exists()

    def inspect(self, source: SourceFile, segment: Segment) -> dict:
        path = self.path_for(source, segment)
        try:
            index = strict_json((path / "index.json").read_text())
            dependency = scalar_dependencies(source, segment)
            if (
                index["dependencies"] != dependency
                or index["key"] != content_hash(dependency)
                or index["status"] != "complete"
                or index["rows"] != segment.entry_stop - segment.entry_start
            ):
                raise CacheIntegrityError("scalar cache dependency/completion/row mismatch")
            data_path = path / "data.parquet"
            signature = stat_signature(data_path)
            previous = self._verified.get(str(path))
            if previous != (signature, index):
                if (
                    signature["size_bytes"] != index["size_bytes"]
                    or sha256_file(data_path) != index["sha256"]
                ):
                    raise CacheIntegrityError("scalar Parquet checksum mismatch")
                if stat_signature(data_path) != signature:
                    raise CacheIntegrityError("scalar cache changed during verification")
                with pq.ParquetFile(data_path) as parquet:
                    if parquet.metadata.num_rows != index[
                        "rows"
                    ] or not parquet.schema_arrow.equals(_arrow_schema()):
                        raise CacheIntegrityError("scalar Parquet row count/schema mismatch")
                self._verified[str(path)] = signature, index
            return index
        except (KeyError, OSError, ValueError, pa.ArrowException) as error:
            raise CacheIntegrityError(f"invalid scalar cache {path}: {error}") from error

    def iter_batches(
        self, source: SourceFile, segment: Segment, *, chunk_entries: int
    ) -> Iterator[ColumnBatch]:
        validate_chunk_entries(chunk_entries)
        self.inspect(source, segment)
        path = self.path_for(source, segment) / "data.parquet"
        before = stat_signature(path)
        cursor = segment.entry_start
        with pq.ParquetFile(path) as parquet:
            # Avoid one decoder/buffer pool per column competing with S02/GUI workers.
            for record in parquet.iter_batches(batch_size=chunk_entries, use_threads=False):
                columns = {
                    name: record.column(name).to_numpy(zero_copy_only=False)
                    for name in SCALAR_DTYPES
                }
                stop = cursor + record.num_rows
                yield ColumnBatch(segment, cursor, stop, columns)
                if stat_signature(path) != before:
                    raise CacheIntegrityError("scalar cache changed during reading")
                cursor = stop
        if cursor != segment.entry_stop:
            raise CacheIntegrityError("incomplete scalar cache")

    def writer(self, source: SourceFile, segment: Segment):
        return _ScalarWriter(self, source, segment)


def validate_chunk_entries(value: int) -> None:
    if type(value) is not int or value <= 0:
        raise ValueError("chunk_entries must be a positive integer")


class _ScalarWriter:
    def __init__(self, cache: ScalarCache, source: SourceFile, segment: Segment):
        self.cache, self.source, self.segment = cache, source, segment
        self.cursor = segment.entry_start
        self.temp = self.parquet = None

    def __enter__(self):
        self.cache.directory.mkdir(parents=True, exist_ok=True)
        self.temp = Path(tempfile.mkdtemp(prefix=".incomplete-", dir=self.cache.directory))
        self.parquet = pq.ParquetWriter(
            self.temp / "data.parquet", _arrow_schema(), compression="zstd"
        )
        return self

    def write(self, batch: ColumnBatch) -> None:
        if batch.segment.segment_id != self.segment.segment_id or batch.entry_start != self.cursor:
            raise CacheIntegrityError("scalar writer requires contiguous rows in one segment")
        table = pa.Table.from_pydict(
            {name: batch.columns[name] for name in SCALAR_DTYPES}, schema=_arrow_schema()
        )
        self.parquet.write_table(table, row_group_size=len(batch.columns["entry_index"]))
        self.cursor = batch.entry_stop

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            self.parquet.close()
            if exc_type is not None:
                return False
            if self.cursor != self.segment.entry_stop:
                raise CacheIntegrityError("cannot publish an incomplete scalar segment")
            data = self.temp / "data.parquet"
            with data.open("rb") as stream:
                os.fsync(stream.fileno())
            dependency = scalar_dependencies(self.source, self.segment)
            index = {
                "key": content_hash(dependency),
                "dependencies": dependency,
                "status": "complete",
                "rows": self.cursor - self.segment.entry_start,
                "sha256": sha256_file(data),
                "size_bytes": data.stat().st_size,
            }
            atomic_json(self.temp / "index.json", index)
            data.chmod(0o444)
            (self.temp / "index.json").chmod(0o444)
            target = self.cache.path_for(self.source, self.segment)
            try:
                os.rename(self.temp, target)
            except OSError:
                # Another writer may have won. Validate the complete existing entry;
                # never replace a corrupt/stale entry in place.
                if not target.exists():
                    raise
                self.cache.inspect(self.source, self.segment)
            _sync_directory(self.cache.directory)
        finally:
            if self.temp.exists():
                shutil.rmtree(self.temp)
        return False
