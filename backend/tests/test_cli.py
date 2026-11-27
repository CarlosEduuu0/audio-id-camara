from datetime import datetime

from audio_id.cli import build_parser, main
from audio_id.metadata.models import Session
from audio_id.metadata.sqlite_store import SqliteMetadataStore


def test_assign_splits_command(tmp_path):
    db = tmp_path / "metadata.sqlite"
    store = SqliteMetadataStore(db)
    for code, day in [(1, 1), (2, 2)]:
        store.upsert_session(
            Session(
                camara_code=code,
                event_type="Plenário - Sessão Deliberativa",
                location="Plenário",
                started_at=datetime(2025, 6, day, 14),
                duration_s=3600,
                transcript_url="x",
            )
        )
    store.close()
    assert main(["assign-splits", "--db", str(db), "--base", "1", "--holdout", "1"]) == 0
    reopened = SqliteMetadataStore(db)
    assert [s.camara_code for s in reopened.list_sessions("base")] == [2]
    assert [s.camara_code for s in reopened.list_sessions("holdout")] == [1]


def test_parser_knows_ingestion_commands():
    parser = build_parser()
    catalog = parser.parse_args(["catalog", "--start", "2025-03-01", "--end", "2025-06-30"])
    assert catalog.db == "data/metadata.sqlite"
    download = parser.parse_args(["download", "--split", "base", "--max-sessions", "3", "--shortest-first"])
    assert download.max_sessions == 3
    assert download.shortest_first is True
    assert download.audio_dir == "data/audio"
    assert download.max_block_minutes == 10


def test_index_command_arguments():
    args = build_parser().parse_args(["index", "--split", "base", "--max-sessions", "8"])
    assert args.max_sessions == 8
    assert args.keep_audio is False
    assert args.fp_dir == "data/fingerprints"
    assert args.audio_dir == "data/audio"


def test_serve_command_arguments():
    args = build_parser().parse_args(["serve", "--port", "8001"])
    assert (args.port, args.host, args.env_file) == (8001, "127.0.0.1", ".env")


def test_load_postgres_command_arguments():
    args = build_parser().parse_args(["load-postgres", "--sessions", "575866", "575804"])
    assert args.sessions == [575866, 575804]
    assert args.database_url is None
    assert args.env_file == ".env"
    assert args.fp_dir == "data/fingerprints"
    assert args.db == "data/metadata.sqlite"
