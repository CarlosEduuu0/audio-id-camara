import argparse
import logging
import sys
from datetime import date, timedelta
from pathlib import Path

from audio_id.fingerprint.config import DEFAULT_CONFIG
from audio_id.ingestion.catalog import assign_splits, catalog_sessions, download_sessions
from audio_id.ingestion.pipeline import DEFAULT_BLOCK_OVERLAP, DEFAULT_BLOCK_SPAN, ingest_session
from audio_id.ingestion.scraper import REQUEST_DELAY_S, CamaraClient, requests_http_get
from audio_id.metadata.sqlite_store import SqliteMetadataStore

DEFAULT_DB = "data/metadata.sqlite"
DEFAULT_AUDIO_DIR = "data/audio"
DEFAULT_BLOCK_MINUTES = int(DEFAULT_BLOCK_SPAN.total_seconds() // 60)
DEFAULT_FP_DIR = "data/fingerprints"


def _client() -> CamaraClient:
    return CamaraClient(requests_http_get(), delay_s=REQUEST_DELAY_S)


def _run_catalog(args: argparse.Namespace) -> int:
    store = SqliteMetadataStore(Path(args.db))
    result = catalog_sessions(_client(), store, date.fromisoformat(args.start), date.fromisoformat(args.end))
    store.close()
    print(f"cataloged {len(result.session_ids)} sessions, failed {result.failed_codes}")
    return 1 if result.failed_codes else 0


def _run_assign_splits(args: argparse.Namespace) -> int:
    store = SqliteMetadataStore(Path(args.db))
    assign_splits(store, n_base=args.base, n_holdout=args.holdout)
    print(f"base={len(store.list_sessions('base'))} holdout={len(store.list_sessions('holdout'))}")
    store.close()
    return 0


def _run_download(args: argparse.Namespace) -> int:
    store = SqliteMetadataStore(Path(args.db))
    sessions = store.list_sessions(args.split)
    if args.shortest_first:
        sessions = sorted(sessions, key=lambda s: s.duration_s)
    if args.max_sessions:
        sessions = sessions[: args.max_sessions]
    failed = download_sessions(
        _client(),
        store,
        sessions,
        Path(args.audio_dir),
        timedelta(minutes=args.max_block_minutes),
        DEFAULT_BLOCK_OVERLAP,
    )
    store.close()
    print(f"downloaded {len(sessions) - len(failed)} sessions, failed {failed}")
    return 1 if failed else 0


def _run_index(args: argparse.Namespace) -> int:
    store = SqliteMetadataStore(Path(args.db))
    sessions = sorted(store.list_sessions(args.split), key=lambda s: s.duration_s)
    if args.max_sessions:
        sessions = sessions[: args.max_sessions]
    client = _client()
    failed: list[int] = []
    for session in sessions:
        try:
            count = ingest_session(
                store,
                session.id,
                Path(args.audio_dir),
                Path(args.fp_dir),
                DEFAULT_CONFIG,
                client=client,
                keep_audio=args.keep_audio,
            )
            print(f"session {session.camara_code}: {count} hashes")
        except Exception:
            logging.getLogger(__name__).exception("failed to index session %s", session.camara_code)
            failed.append(session.camara_code)
    store.close()
    print(f"indexed {len(sessions) - len(failed)} sessions, failed {failed}")
    return 1 if failed else 0


def _run_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from audio_id.api.app import create_app
    from audio_id.api.settings import Settings, load_env_file

    load_env_file(Path(args.env_file))
    uvicorn.run(create_app(Settings.from_env()), host=args.host, port=args.port)
    return 0


def _run_load_postgres(args: argparse.Namespace) -> int:
    import os

    import psycopg

    from audio_id.api.settings import load_env_file
    from audio_id.index.postgres import fingerprints_size, load_sessions

    load_env_file(Path(args.env_file))
    url = args.database_url or os.environ.get("DATABASE_URL")
    if not url:
        print("missing database url: pass --database-url or set DATABASE_URL", file=sys.stderr)
        return 2
    source = SqliteMetadataStore(Path(args.db))
    with psycopg.connect(url, autocommit=True) as conn:
        loaded = load_sessions(conn, source, Path(args.fp_dir), args.sessions)
        size = fingerprints_size(conn)
    source.close()
    print(f"loaded sessions {loaded}; fingerprints table size {size}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="audio-id")
    subparsers = parser.add_subparsers(dest="command", required=True)

    catalog = subparsers.add_parser("catalog", help="catalog deliberative plenary sessions in a date range")
    catalog.add_argument("--start", required=True)
    catalog.add_argument("--end", required=True)
    catalog.add_argument("--db", default=DEFAULT_DB)
    catalog.set_defaults(handler=_run_catalog)

    splits = subparsers.add_parser("assign-splits", help="mark the most recent sessions as base and holdout")
    splits.add_argument("--base", type=int, required=True)
    splits.add_argument("--holdout", type=int, required=True)
    splits.add_argument("--db", default=DEFAULT_DB)
    splits.set_defaults(handler=_run_assign_splits)

    download = subparsers.add_parser("download", help="download session audio in blocks")
    download.add_argument("--split", choices=["base", "holdout"], required=True)
    download.add_argument("--max-sessions", type=int, default=0)
    download.add_argument("--shortest-first", action="store_true")
    download.add_argument("--audio-dir", default=DEFAULT_AUDIO_DIR)
    download.add_argument("--max-block-minutes", type=int, default=DEFAULT_BLOCK_MINUTES)
    download.add_argument("--db", default=DEFAULT_DB)
    download.set_defaults(handler=_run_download)

    index = subparsers.add_parser("index", help="fingerprint session audio and discard it")
    index.add_argument("--split", choices=["base", "holdout"], required=True)
    index.add_argument("--max-sessions", type=int, default=0)
    index.add_argument("--keep-audio", action="store_true")
    index.add_argument("--audio-dir", default=DEFAULT_AUDIO_DIR)
    index.add_argument("--fp-dir", default=DEFAULT_FP_DIR)
    index.add_argument("--db", default=DEFAULT_DB)
    index.set_defaults(handler=_run_index)

    serve = subparsers.add_parser("serve", help="run the verification API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--env-file", default=".env")
    serve.set_defaults(handler=_run_serve)

    load = subparsers.add_parser("load-postgres", help="copy sessions and fingerprints into Postgres")
    load.add_argument("--sessions", type=int, nargs="+", required=True)
    load.add_argument("--database-url", default=None)
    load.add_argument("--env-file", default=".env")
    load.add_argument("--fp-dir", default=DEFAULT_FP_DIR)
    load.add_argument("--db", default=DEFAULT_DB)
    load.set_defaults(handler=_run_load_postgres)

    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    return args.handler(args) or 0


if __name__ == "__main__":
    sys.exit(main())
