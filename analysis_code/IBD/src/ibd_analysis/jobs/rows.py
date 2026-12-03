"""Indexed, bounded candidate pages. Bulk preparation runs in a worker."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pyarrow.parquet as pq

from ibd_analysis.contracts import CandidatePair
from ibd_analysis.io.cache import stat_signature

from .storage import json_bytes


def read_connection(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def build_index(parquet, output, parts, check=lambda: None):
    with closing(sqlite3.connect(output)) as db:
        db.execute("PRAGMA journal_mode=DELETE")
        db.execute("""CREATE TABLE candidates (
            position INTEGER PRIMARY KEY, pair_id TEXT UNIQUE, part INTEGER,
            prompt_entry INTEGER, delayed_entry INTEGER, dt_ns INTEGER,
            prompt_energy REAL, delayed_energy REAL, prompt_tag TEXT, delayed_tag TEXT,
            selection_state TEXT, context TEXT, failed_mask INTEGER,
            prompt_id TEXT, delayed_id TEXT, payload TEXT NOT NULL)""")
        position = 0
        with pq.ParquetFile(parquet) as data:
            for batch in data.iter_batches(batch_size=2048, use_threads=False):
                check()
                rows = []
                for raw in batch.to_pylist():
                    pair = CandidatePair.model_validate(raw)
                    rows.append(
                        (
                            position,
                            pair.pair_id,
                            parts[pair.prompt.file_id],
                            pair.prompt.entry_index,
                            pair.delayed.entry_index,
                            pair.dt_ns,
                            pair.prompt_energy.value,
                            pair.delayed_energy.value,
                            pair.prompt_tag,
                            pair.delayed_tag,
                            pair.selection_state,
                            pair.context,
                            pair.failed_mask,
                            pair.prompt.source_id,
                            pair.delayed.source_id,
                            json_bytes(raw),
                        )
                    )
                    position += 1
                db.executemany(
                    "INSERT INTO candidates VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows
                )
        db.commit()
        return position


SORT_KEYS = {
    "pair_id",
    "part",
    "prompt_entry",
    "delayed_entry",
    "dt_ns",
    "prompt_energy",
    "delayed_energy",
    "prompt_tag",
    "delayed_tag",
    "selection_state",
    "context",
    "failed_mask",
}


def prepare_query(database, output, query):
    if query["sort_key"] not in SORT_KEYS or query["state"] not in {
        "all",
        "accepted",
        "rejected",
        "unevaluated",
    }:
        raise ValueError("unsupported candidate query")
    with closing(read_connection(database)) as source, closing(sqlite3.connect(output)) as dest:
        dest.execute(
            "CREATE TABLE ordering (position INTEGER PRIMARY KEY, "
            "original INTEGER, pair_id TEXT UNIQUE)"
        )
        clauses, params = [], []
        if query["text"]:
            clauses.append(
                "(pair_id LIKE ? OR prompt_id LIKE ? OR delayed_id LIKE ? "
                "OR CAST(part AS TEXT)=? OR CAST(prompt_entry AS TEXT)=? "
                "OR CAST(delayed_entry AS TEXT)=?)"
            )
            params.extend(["%" + query["text"] + "%"] * 3 + [query["text"]] * 3)
        if query["state"] != "all":
            clauses.append("selection_state=?")
            params.append(query["state"])
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        direction = " DESC" if query["descending"] else " ASC"
        cursor = source.execute(
            "SELECT position,pair_id FROM candidates"
            + where
            + " ORDER BY "
            + query["sort_key"]
            + direction
            + ",pair_id",
            params,
        )
        dest.executemany(
            "INSERT INTO ordering VALUES (?,?,?)",
            ((i, original, pair) for i, (original, pair) in enumerate(cursor)),
        )
        dest.commit()
        count = dest.execute("SELECT count(*) FROM ordering").fetchone()[0]
    return {"database": str(database), "ordering": str(output), "count": count}


class CandidateStore:
    def __init__(self, database, count, ordering=None):
        self.path, self.ordering, self.count = Path(database), ordering, count
        self.signature = stat_signature(self.path)
        self.order_signature = stat_signature(ordering) if ordering else None

    def _check(self):
        if stat_signature(self.path) != self.signature or (
            self.ordering and stat_signature(self.ordering) != self.order_signature
        ):
            raise ValueError("candidate index changed; reopen and verify the result")

    def row_count(self):
        return self.count

    def get_rows(self, offset, limit):
        self._check()
        if offset < 0 or limit < 0 or limit > 4096:
            raise ValueError("bounded candidate page required")
        with closing(read_connection(self.path)) as db:
            if self.ordering:
                with closing(read_connection(self.ordering)) as order:
                    ids = order.execute(
                        "SELECT original FROM ordering WHERE position>=? "
                        "AND position<? ORDER BY position",
                        (offset, offset + limit),
                    ).fetchall()
                values = [
                    db.execute("SELECT payload FROM candidates WHERE position=?", (i,)).fetchone()[
                        0
                    ]
                    for (i,) in ids
                ]
            else:
                values = [
                    r[0]
                    for r in db.execute(
                        "SELECT payload FROM candidates WHERE position>=? "
                        "AND position<? ORDER BY position",
                        (offset, offset + limit),
                    )
                ]
        return tuple(CandidatePair.from_json(v) for v in values)

    def find_row(self, pair_id):
        self._check()
        with closing(read_connection(self.ordering or self.path)) as db:
            table = "ordering" if self.ordering else "candidates"
            row = db.execute(f"SELECT position FROM {table} WHERE pair_id=?", (pair_id,)).fetchone()
        return row[0] if row else None
