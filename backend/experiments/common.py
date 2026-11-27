import argparse
import csv
import platform
from pathlib import Path

from audio_id.evaluation.queries import QuerySpec, read_manifest
from audio_id.fingerprint.config import DEFAULT_CONFIG
from audio_id.fingerprint.decode import decode_file
from audio_id.fingerprint.pipeline import Fingerprints, fingerprint_signal
from audio_id.index.memory import MemoryIndex
from audio_id.metadata.sqlite_store import SqliteMetadataStore

RESULTS_DIR = Path("results")


def base_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="data/metadata.sqlite")
    parser.add_argument("--queries", default="data/queries/manifest.jsonl")
    parser.add_argument("--fp-dir", default="data/fingerprints")
    return parser


def load_store(args: argparse.Namespace) -> SqliteMetadataStore:
    return SqliteMetadataStore(Path(args.db))


def base_session_ids(store: SqliteMetadataStore) -> list[int]:
    return [session.id for session in store.list_sessions("base")]


def load_index(args: argparse.Namespace, session_ids: list[int]) -> MemoryIndex:
    index = MemoryIndex.from_directory(Path(args.fp_dir), session_ids)
    index.build()
    return index


def load_queries(args: argparse.Namespace, split: str | None = None) -> list[QuerySpec]:
    return [spec for spec in read_manifest(Path(args.queries)) if split is None or spec.split == split]


def fingerprint_query(spec: QuerySpec) -> tuple[Fingerprints, float]:
    signal = decode_file(Path(spec.path), DEFAULT_CONFIG.sample_rate)
    return fingerprint_signal(signal), len(signal) / DEFAULT_CONFIG.sample_rate


def write_csv(name: str, rows: list[dict]) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / name
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {path} ({len(rows)} rows)")
    return path


def environment() -> str:
    return f"{platform.platform()} | {platform.processor()} | Python {platform.python_version()}"
