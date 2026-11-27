import os
from datetime import datetime

import numpy as np
import pytest

from audio_id.metadata.models import Recording, Session, TranscriptItem
from audio_id.metadata.sqlite_store import SqliteMetadataStore

pytestmark = pytest.mark.pg

psycopg = pytest.importorskip("psycopg")


@pytest.fixture
def conn():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    connection = psycopg.connect(url, autocommit=True)
    from audio_id.index.postgres import drop_schema

    drop_schema(connection)
    yield connection
    drop_schema(connection)
    connection.close()


@pytest.fixture
def source(tmp_path):
    store = SqliteMetadataStore(tmp_path / "metadata.sqlite")
    for code in (500, 600):
        session_id = store.upsert_session(
            Session(
                camara_code=code,
                event_type="Plenário - Sessão Deliberativa",
                location="Plenário",
                started_at=datetime(2025, 6, 10, 14, 0, 0),
                duration_s=3600,
                transcript_url=f"https://example.org/{code}",
            )
        )
        store.set_split(session_id, "base")
        store.replace_transcript(
            session_id,
            [TranscriptItem(item_number=1, offset_s=0.0, speaker="A", qualification=None, annotation=None, phase=None)],
        )
        store.add_recording(
            Recording(session_id=session_id, block_number=1, started_at=datetime(2025, 6, 10, 14), requested_duration_s=600.0)
        )
        np.savez(
            tmp_path / f"{session_id}.npz",
            hashes=np.array([code, code + 1], dtype=np.uint32),
            offsets=np.array([3, 4], dtype=np.uint32),
        )
    return store, tmp_path


def test_load_sessions_copies_metadata_and_fingerprints(conn, source):
    from audio_id.index.postgres import PostgresIndex, load_sessions
    from audio_id.metadata.postgres_store import PostgresMetadataStore

    store, fp_dir = source
    loaded = load_sessions(conn, store, fp_dir, [600])
    sqlite_id = store.get_session_by_code(600).id
    assert loaded == [sqlite_id]
    pg_store = PostgresMetadataStore(conn)
    assert pg_store.get_session(sqlite_id).camara_code == 600
    assert pg_store.item_at(sqlite_id, 10.0).speaker == "A"
    assert len(pg_store.list_recordings(sqlite_id)) == 1
    index = PostgresIndex(conn)
    assert index.session_ids() == [sqlite_id]
    matches = index.lookup(np.array([601], dtype=np.uint32))
    assert matches.session_id.tolist() == [sqlite_id]
    assert matches.ref_offset.tolist() == [4]


def test_load_sessions_is_idempotent(conn, source):
    from audio_id.index.postgres import PostgresIndex, load_sessions

    store, fp_dir = source
    load_sessions(conn, store, fp_dir, [500, 600])
    load_sessions(conn, store, fp_dir, [600])
    index = PostgresIndex(conn)
    assert index.size() == 4
    assert len(index.session_ids()) == 2


def test_load_sessions_rejects_unknown_code(conn, source):
    from audio_id.index.postgres import load_sessions

    store, fp_dir = source
    with pytest.raises(ValueError, match="999"):
        load_sessions(conn, store, fp_dir, [999])
