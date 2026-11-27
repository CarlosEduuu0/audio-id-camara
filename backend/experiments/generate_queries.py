import argparse
import logging
from dataclasses import replace
from pathlib import Path

import numpy as np

from audio_id.evaluation.queries import (
    OPUS_ARGS,
    degrade,
    materialize,
    plan_queries,
    read_manifest,
    write_manifest,
)
from audio_id.ingestion.scraper import REQUEST_DELAY_S, CamaraClient, requests_http_get
from audio_id.metadata.sqlite_store import SqliteMetadataStore

COUNTS = {
    "contained_5": 10,
    "contained_10": 10,
    "contained_20": 10,
    "edited_splice": 20,
    "edited_removal": 10,
    "not_found": 20,
}

logger = logging.getLogger("generate_queries")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="data/queries")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--db", default="data/metadata.sqlite")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    out = Path(args.out)
    manifest = out / "manifest.jsonl"
    done = {spec.query_id: spec for spec in read_manifest(manifest)} if manifest.exists() else {}
    store = SqliteMetadataStore(Path(args.db))
    client = CamaraClient(requests_http_get(), delay_s=REQUEST_DELAY_S)
    failed = []
    for spec in plan_queries(store, np.random.default_rng(args.seed), COUNTS):
        if spec.query_id in done:
            continue
        try:
            clean = materialize(spec, client, out)
            degraded_path = out / f"{spec.query_id}-opus16k.ogg"
            degrade(Path(clean.path), degraded_path, OPUS_ARGS)
        except Exception:
            logger.exception("failed to build query %s", spec.query_id)
            failed.append(spec.query_id)
            continue
        degraded = replace(
            clean, query_id=f"{clean.query_id}-opus16k", degradation="opus16k", path=str(degraded_path)
        )
        done[clean.query_id] = clean
        done[degraded.query_id] = degraded
        write_manifest(list(done.values()), manifest)
        logger.info("query %s ready", spec.query_id)
    print(f"{len(done)} queries in {manifest}, failed {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
