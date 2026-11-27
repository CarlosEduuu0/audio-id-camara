import sqlite3
from datetime import datetime
from pathlib import Path

from audio_id.metadata.models import Recording, Session, TranscriptItem

SCHEMA = """
create table if not exists sessions (
    id integer primary key,
    camara_code integer unique not null,
    event_type text not null,
    location text not null,
    started_at text not null,
    duration_s integer not null,
    transcript_url text not null,
    split text
);
create table if not exists transcript_items (
    session_id integer not null references sessions(id),
    item_number integer not null,
    offset_s real not null,
    speaker text,
    qualification text,
    annotation text,
    phase text,
    primary key (session_id, item_number)
);
create table if not exists recordings (
    id integer primary key,
    session_id integer not null references sessions(id),
    block_number integer not null,
    started_at text not null,
    requested_duration_s real not null,
    decoded_duration_s real,
    audio_path text,
    unique (session_id, block_number)
);
"""

SESSION_COLUMNS = "id, camara_code, event_type, location, started_at, duration_s, transcript_url, split"
ITEM_COLUMNS = "session_id, item_number, offset_s, speaker, qualification, annotation, phase"
RECORDING_COLUMNS = "id, session_id, block_number, started_at, requested_duration_s, decoded_duration_s, audio_path"


def _session(row: tuple) -> Session:
    return Session(
        id=row[0],
        camara_code=row[1],
        event_type=row[2],
        location=row[3],
        started_at=datetime.fromisoformat(row[4]),
        duration_s=row[5],
        transcript_url=row[6],
        split=row[7],
    )


def _item(row: tuple) -> TranscriptItem:
    return TranscriptItem(
        session_id=row[0],
        item_number=row[1],
        offset_s=row[2],
        speaker=row[3],
        qualification=row[4],
        annotation=row[5],
        phase=row[6],
    )


def _recording(row: tuple) -> Recording:
    return Recording(
        id=row[0],
        session_id=row[1],
        block_number=row[2],
        started_at=datetime.fromisoformat(row[3]),
        requested_duration_s=row[4],
        decoded_duration_s=row[5],
        audio_path=row[6],
    )


class SqliteMetadataStore:
    def __init__(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.executescript(SCHEMA)

    def upsert_session(self, s: Session) -> int:
        with self._conn:
            self._conn.execute(
                """
                insert into sessions (camara_code, event_type, location, started_at, duration_s, transcript_url)
                values (?, ?, ?, ?, ?, ?)
                on conflict (camara_code) do update set
                    event_type = excluded.event_type,
                    location = excluded.location,
                    started_at = excluded.started_at,
                    duration_s = excluded.duration_s,
                    transcript_url = excluded.transcript_url
                """,
                (s.camara_code, s.event_type, s.location, s.started_at.isoformat(), s.duration_s, s.transcript_url),
            )
        return self._conn.execute("select id from sessions where camara_code = ?", (s.camara_code,)).fetchone()[0]

    def set_split(self, session_id: int, split: str | None) -> None:
        with self._conn:
            self._conn.execute("update sessions set split = ? where id = ?", (split, session_id))

    def get_session(self, session_id: int) -> Session | None:
        row = self._conn.execute(f"select {SESSION_COLUMNS} from sessions where id = ?", (session_id,)).fetchone()
        return _session(row) if row else None

    def get_session_by_code(self, code: int) -> Session | None:
        row = self._conn.execute(f"select {SESSION_COLUMNS} from sessions where camara_code = ?", (code,)).fetchone()
        return _session(row) if row else None

    def list_sessions(self, split: str | None = None) -> list[Session]:
        if split is None:
            rows = self._conn.execute(f"select {SESSION_COLUMNS} from sessions order by started_at").fetchall()
        else:
            rows = self._conn.execute(
                f"select {SESSION_COLUMNS} from sessions where split = ? order by started_at", (split,)
            ).fetchall()
        return [_session(r) for r in rows]

    def replace_transcript(self, session_id: int, items: list[TranscriptItem]) -> None:
        with self._conn:
            self._conn.execute("delete from transcript_items where session_id = ?", (session_id,))
            self._conn.executemany(
                f"insert into transcript_items ({ITEM_COLUMNS}) values (?, ?, ?, ?, ?, ?, ?)",
                [
                    (session_id, i.item_number, i.offset_s, i.speaker, i.qualification, i.annotation, i.phase)
                    for i in items
                ],
            )

    def list_transcript(self, session_id: int) -> list[TranscriptItem]:
        rows = self._conn.execute(
            f"select {ITEM_COLUMNS} from transcript_items where session_id = ? order by item_number", (session_id,)
        ).fetchall()
        return [_item(r) for r in rows]

    def item_at(self, session_id: int, offset_s: float) -> TranscriptItem | None:
        row = self._conn.execute(
            f"""
            select {ITEM_COLUMNS} from transcript_items
            where session_id = ? and offset_s <= ? and speaker is not null
            order by offset_s desc, item_number desc limit 1
            """,
            (session_id, offset_s),
        ).fetchone()
        return _item(row) if row else None

    def add_recording(self, r: Recording) -> int:
        with self._conn:
            self._conn.execute(
                """
                insert into recordings
                    (session_id, block_number, started_at, requested_duration_s, decoded_duration_s, audio_path)
                values (?, ?, ?, ?, ?, ?)
                on conflict (session_id, block_number) do update set
                    started_at = excluded.started_at,
                    requested_duration_s = excluded.requested_duration_s,
                    audio_path = coalesce(excluded.audio_path, recordings.audio_path)
                """,
                (
                    r.session_id,
                    r.block_number,
                    r.started_at.isoformat(),
                    r.requested_duration_s,
                    r.decoded_duration_s,
                    r.audio_path,
                ),
            )
        return self._conn.execute(
            "select id from recordings where session_id = ? and block_number = ?", (r.session_id, r.block_number)
        ).fetchone()[0]

    def update_recording(self, recording_id: int, decoded_duration_s: float, audio_path: str | None) -> None:
        with self._conn:
            self._conn.execute(
                "update recordings set decoded_duration_s = ?, audio_path = ? where id = ?",
                (decoded_duration_s, audio_path, recording_id),
            )

    def list_recordings(self, session_id: int) -> list[Recording]:
        rows = self._conn.execute(
            f"select {RECORDING_COLUMNS} from recordings where session_id = ? order by block_number", (session_id,)
        ).fetchall()
        return [_recording(r) for r in rows]

    def delete_recordings_from(self, session_id: int, block_number: int) -> list[Recording]:
        removed = [r for r in self.list_recordings(session_id) if r.block_number >= block_number]
        with self._conn:
            self._conn.execute(
                "delete from recordings where session_id = ? and block_number >= ?", (session_id, block_number)
            )
        return removed

    def close(self) -> None:
        self._conn.close()
