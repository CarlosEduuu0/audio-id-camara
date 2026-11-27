import os
from datetime import datetime

import pytest

from test_sqlite_store import (
    make_session,
    test_delete_recordings_from_block,
    test_item_at_returns_last_speaker_before_offset,
    test_list_sessions_filters_by_split,
    test_recording_roundtrip,
    test_upsert_is_idempotent_by_code,
)

pytestmark = pytest.mark.pg

psycopg = pytest.importorskip("psycopg")

__all__ = [
    "test_delete_recordings_from_block",
    "test_item_at_returns_last_speaker_before_offset",
    "test_list_sessions_filters_by_split",
    "test_recording_roundtrip",
    "test_upsert_is_idempotent_by_code",
]


@pytest.fixture
def conn():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    connection = psycopg.connect(url, autocommit=True)
    from audio_id.index.postgres import create_schema, drop_schema

    drop_schema(connection)
    create_schema(connection)
    yield connection
    drop_schema(connection)
    connection.close()


@pytest.fixture
def store(conn):
    from audio_id.metadata.postgres_store import PostgresMetadataStore

    return PostgresMetadataStore(conn)


def test_import_session_keeps_id(store):
    from audio_id.metadata.models import Session

    imported = Session(**{**make_session(42).__dict__, "id": 17, "split": "base"})
    store.import_session(imported)
    loaded = store.get_session(17)
    assert loaded.camara_code == 42
    assert loaded.split == "base"
    assert loaded.started_at == datetime(2025, 6, 11, 14, 6, 54)
    assert store.upsert_session(make_session(43)) > 17
