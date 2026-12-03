"""Checksummed immutable stages and atomic directory publication."""

import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ibd_analysis.contracts import content_hash
from ibd_analysis.io.cache import atomic_json, sha256_file, stat_signature
from ibd_analysis.io.root_metadata import strict_json


def read_json(path):
    return strict_json(Path(path).read_text())


def checked_file(path, sha):
    before = stat_signature(path)
    if sha256_file(path) != sha or before != stat_signature(path):
        raise ValueError(f"checksum mismatch or changed file: {path}")


def sync_tree(directory):
    for path in Path(directory).rglob("*"):
        if path.is_file():
            with path.open("rb") as stream:
                os.fsync(stream.fileno())
    sync_directory(directory)


def sync_directory(directory):
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def seal(directory, *, key, metadata):
    directory = Path(directory)
    files = {
        str(p.relative_to(directory)): sha256_file(p)
        for p in sorted(directory.rglob("*"))
        if p.is_file() and p != directory / "index.json"
    }
    index = {"complete": True, "key": key, "files": files, "metadata": metadata}
    index["checksum"] = content_hash(index)
    atomic_json(directory / "index.json", index)
    sync_tree(directory)
    return index


def inspect(directory, key=None):
    directory = Path(directory)
    index = read_json(directory / "index.json")
    signed = {k: v for k, v in index.items() if k != "checksum"}
    if (
        not index["complete"]
        or index["checksum"] != content_hash(signed)
        or (key is not None and index["key"] != key)
    ):
        raise ValueError(f"incomplete/stale stage: {directory}")
    for relative, sha in index["files"].items():
        path = (directory / relative).resolve()
        if not path.is_relative_to(directory.resolve()):
            raise ValueError("artifact escapes result directory")
        checked_file(path, sha)
    return index


@contextmanager
def transaction(target):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f".pending-{os.getpid()}-", dir=target.parent))
    try:
        yield temporary
        sync_tree(temporary)
        try:
            os.rename(temporary, target)
        except OSError:
            if not target.exists():
                raise
            existing = inspect(target)
            pending = inspect(temporary)
            if existing["key"] != pending["key"]:
                raise ValueError("competing cache writer has different dependencies")
        sync_directory(target.parent)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
