from importlib import resources
from pathlib import Path

import numpy as np
import psycopg

from audio_id.fingerprint.pipeline import Fingerprints
from audio_id.index.base import IndexUnavailableError, Matches, empty_matches
from audio_id.metadata.postgres_store import PostgresMetadataStore
from audio_id.metadata.store import MetadataStore
from audio_id.pg_connection import ConnectionSource, ReconnectingConnection, resolve

__all__ = ["PostgresIndex", "ReconnectingConnection", "create_schema", "drop_schema", "load_sessions"]

COPY_HEADER = b"PGCOPY\n\xff\r\n\x00" + b"\x00\x00\x00\x00" + b"\x00\x00\x00\x00"
COPY_TRAILER = b"\xff\xff"
COPY_CHUNK_ROWS = 500_000
ROW_DTYPE = np.dtype(
    [
        ("fields", ">i2"),
        ("hash_len", ">i4"),
        ("hash", ">i4"),
        ("session_len", ">i4"),
        ("session", ">i2"),
        ("offset_len", ">i4"),
        ("offset", ">i4"),
    ]
)
TABLES = ["fingerprints", "indexed_sessions", "recordings", "transcript_items", "sessions"]


def schema_sql() -> str:
    return resources.files("audio_id.index").joinpath("schema.sql").read_text(encoding="utf-8")


def create_schema(conn: psycopg.Connection) -> None:
    conn.execute(schema_sql())


def drop_schema(conn: psycopg.Connection) -> None:
    conn.execute(f"drop table if exists {', '.join(TABLES)} cascade")


def to_signed(hashes: np.ndarray) -> np.ndarray:
    return np.asarray(hashes, dtype=np.uint32).view(np.int32)


def to_unsigned(hashes: np.ndarray) -> np.ndarray:
    return np.asarray(hashes, dtype=np.int32).view(np.uint32)


def copy_rows(session_id: int, fp: Fingerprints) -> bytes:
    rows = np.empty(len(fp.hashes), dtype=ROW_DTYPE)
    rows["fields"] = 3
    rows["hash_len"] = 4
    rows["hash"] = to_signed(fp.hashes)
    rows["session_len"] = 2
    rows["session"] = session_id
    rows["offset_len"] = 4
    rows["offset"] = np.asarray(fp.offsets, dtype=np.uint32).astype(np.int32)
    return rows.tobytes()


class PostgresIndex:
    def __init__(self, conn: ConnectionSource):
        self._source = conn
        self.last_candidates_examined = 0

    @property
    def _conn(self) -> psycopg.Connection:
        return resolve(self._source)

    def add(self, session_id: int, fp: Fingerprints) -> None:
        try:
            with self._conn.cursor() as cur:
                with cur.copy("copy fingerprints (hash, session_id, frame_offset) from stdin with (format binary)") as copy:
                    copy.write(COPY_HEADER)
                    for start in range(0, len(fp.hashes), COPY_CHUNK_ROWS):
                        chunk = Fingerprints(
                            fp.hashes[start : start + COPY_CHUNK_ROWS], fp.offsets[start : start + COPY_CHUNK_ROWS]
                        )
                        copy.write(copy_rows(session_id, chunk))
                    copy.write(COPY_TRAILER)
                cur.execute(
                    "insert into indexed_sessions (session_id) values (%s) on conflict do nothing", (session_id,)
                )
        except psycopg.OperationalError as error:
            raise IndexUnavailableError(str(error)) from error

    def lookup(self, hashes: np.ndarray) -> Matches:
        queries = np.asarray(hashes, dtype=np.uint32)
        if len(queries) == 0:
            self.last_candidates_examined = 0
            return empty_matches()
        distinct = np.unique(queries)
        try:
            rows = self._conn.execute(
                "select hash, session_id, frame_offset from fingerprints where hash = any(%s)",
                (to_signed(distinct).tolist(),),
            ).fetchall()
        except psycopg.Error as error:
            raise IndexUnavailableError(str(error)) from error
        self.last_candidates_examined = len(rows)
        if not rows:
            return empty_matches()
        table = np.array(rows, dtype=np.int64)
        found = to_unsigned(table[:, 0].astype(np.int32))
        order = np.argsort(queries, kind="stable")
        sorted_queries = queries[order]
        left = np.searchsorted(sorted_queries, found, side="left")
        counts = np.searchsorted(sorted_queries, found, side="right") - left
        total = int(counts.sum())
        within = np.arange(total) - np.repeat(np.cumsum(counts) - counts, counts)
        return Matches(
            query_index=order[np.repeat(left, counts) + within].astype(np.int64),
            session_id=np.repeat(table[:, 1], counts).astype(np.uint32),
            ref_offset=np.repeat(table[:, 2], counts).astype(np.uint32),
        )

    def size(self) -> int:
        try:
            return int(self._conn.execute("select count(*) from fingerprints").fetchone()[0])
        except psycopg.Error as error:
            raise IndexUnavailableError(str(error)) from error

    def session_ids(self) -> list[int]:
        try:
            rows = self._conn.execute("select session_id from indexed_sessions order by session_id").fetchall()
        except psycopg.Error as error:
            raise IndexUnavailableError(str(error)) from error
        return [int(r[0]) for r in rows]


def load_sessions(conn: psycopg.Connection, source: MetadataStore, fp_dir: Path, codes: list[int]) -> list[int]:
    sessions = []
    for code in codes:
        session = source.get_session_by_code(code)
        if session is None:
            raise ValueError(f"session {code} is not in the metadata store")
        sessions.append(session)
    create_schema(conn)
    conn.execute("drop index if exists fingerprints_hash_idx")
    store = PostgresMetadataStore(conn)
    index = PostgresIndex(conn)
    for session in sessions:
        store.import_session(session)
        store.replace_transcript(session.id, source.list_transcript(session.id))
        store.delete_recordings_from(session.id, 0)
        for recording in source.list_recordings(session.id):
            store.add_recording(recording)
        conn.execute("delete from fingerprints where session_id = %s", (session.id,))
        conn.execute("delete from indexed_sessions where session_id = %s", (session.id,))
        with np.load(Path(fp_dir) / f"{session.id}.npz") as data:
            index.add(session.id, Fingerprints(data["hashes"], data["offsets"]))
    conn.execute("create index if not exists fingerprints_hash_idx on fingerprints (hash)")
    conn.execute("analyze fingerprints")
    return [session.id for session in sessions]


def fingerprints_size(conn: psycopg.Connection) -> str:
    return str(conn.execute("select pg_size_pretty(pg_total_relation_size('fingerprints'))").fetchone()[0])
