import os

import numpy as np
import pytest

from audio_id.fingerprint.pipeline import Fingerprints
from audio_id.index.base import IndexUnavailableError

pytestmark = pytest.mark.pg

psycopg = pytest.importorskip("psycopg")


def fingerprints(hashes, offsets) -> Fingerprints:
    return Fingerprints(np.array(hashes, dtype=np.uint32), np.array(offsets, dtype=np.uint32))


def match_list(matches) -> list[tuple[int, int, int]]:
    return sorted(zip(matches.query_index.tolist(), matches.session_id.tolist(), matches.ref_offset.tolist()))


@pytest.fixture
def conn():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    connection = psycopg.connect(url, autocommit=True)
    from audio_id.index.postgres import drop_schema

    drop_schema(connection)
    yield connection
    if connection.closed:
        connection = psycopg.connect(url, autocommit=True)
    drop_schema(connection)
    connection.close()


@pytest.fixture
def index(conn):
    from audio_id.index.postgres import PostgresIndex, create_schema

    create_schema(conn)
    return PostgresIndex(conn)


def test_lookup_finds_inserted(index):
    index.add(1, fingerprints([10, 20, 30], [1, 2, 3]))
    index.add(2, fingerprints([20, 40], [7, 8]))
    matches = index.lookup(np.array([20, 99, 40], dtype=np.uint32))
    assert match_list(matches) == [(0, 1, 2), (0, 2, 7), (2, 2, 8)]
    assert matches.query_index.dtype == np.int64
    assert matches.session_id.dtype == np.uint32
    assert matches.ref_offset.dtype == np.uint32
    assert index.last_candidates_examined == 3


def test_lookup_repeated_query_hashes(index):
    index.add(1, fingerprints([5, 5, 6], [1, 2, 3]))
    matches = index.lookup(np.array([5, 6, 5], dtype=np.uint32))
    assert match_list(matches) == [(0, 1, 1), (0, 1, 2), (1, 1, 3), (2, 1, 1), (2, 1, 2)]


def test_lookup_matches_brute_force(index):
    rng = np.random.default_rng(0)
    sessions = [(sid, fingerprints(rng.integers(0, 500, 3000), rng.integers(0, 100000, 3000))) for sid in (1, 2, 3)]
    for sid, fp in sessions:
        index.add(sid, fp)
    queries = np.random.default_rng(5).integers(0, 600, 400).astype(np.uint32)
    expected = sorted(
        (qi, sid, off)
        for qi, q in enumerate(queries.tolist())
        for sid, fp in sessions
        for h, off in zip(fp.hashes.tolist(), fp.offsets.tolist())
        if h == q
    )
    assert match_list(index.lookup(queries)) == expected


def test_empty_index_and_empty_query(index):
    assert len(index.lookup(np.array([1], dtype=np.uint32)).query_index) == 0
    index.add(1, fingerprints([10], [1]))
    assert len(index.lookup(np.empty(0, dtype=np.uint32)).query_index) == 0
    assert index.last_candidates_examined == 0


def test_hash_sign_roundtrip(index):
    index.add(1, fingerprints([0xFFFFFFFF, 0x80000000], [4, 5]))
    matches = index.lookup(np.array([0xFFFFFFFF, 0x80000000], dtype=np.uint32))
    assert match_list(matches) == [(0, 1, 4), (1, 1, 5)]


def test_size_and_session_ids(index):
    index.add(3, fingerprints([1, 2], [0, 1]))
    index.add(1, fingerprints([3], [0]))
    assert index.size() == 3
    assert index.session_ids() == [1, 3]


def test_lost_connection_raises_unavailable(index, conn):
    conn.close()
    with pytest.raises(IndexUnavailableError):
        index.lookup(np.array([1], dtype=np.uint32))
    with pytest.raises(IndexUnavailableError):
        index.session_ids()


def test_reconnects_after_connection_loss(conn):
    from audio_id.index.postgres import PostgresIndex, ReconnectingConnection, create_schema
    from audio_id.metadata.postgres_store import PostgresMetadataStore

    create_schema(conn)
    source = ReconnectingConnection(os.environ["TEST_DATABASE_URL"])
    index = PostgresIndex(source)
    store = PostgresMetadataStore(source)
    index.add(1, fingerprints([10], [1]))
    source.get().close()
    assert match_list(index.lookup(np.array([10], dtype=np.uint32))) == [(0, 1, 1)]
    source.get().close()
    assert store.get_session(1) is None


def test_missing_url_fails_fast():
    from audio_id.index.postgres import ReconnectingConnection

    with pytest.raises(ValueError, match="DATABASE_URL"):
        ReconnectingConnection("")
