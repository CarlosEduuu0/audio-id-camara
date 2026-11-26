import time

import numpy as np

from audio_id.fingerprint.config import DEFAULT_CONFIG
from audio_id.matching.decision import decide
from audio_id.matching.segmentation import DEFAULT_MATCHING, segment_matches
from audio_id.matching.voting import vote

from common import (
    base_parser,
    base_session_ids,
    environment,
    fingerprint_query,
    load_index,
    load_queries,
    load_store,
    write_csv,
)

SESSION_COUNTS = [1, 2, 4, 6, 8]
REPETITIONS = 10


def main() -> None:
    args = base_parser().parse_args()
    store = load_store(args)
    ordered = base_session_ids(store)
    specs = [
        s for s in load_queries(args) if s.degradation is None and s.kind in ("contained", "not_found")
    ]
    queries = [(spec, *fingerprint_query(spec)) for spec in specs]
    query_hashes = float(np.mean([len(q.hashes) for _, q, _ in queries]))
    load_index(args, ordered[: SESSION_COUNTS[0]])
    raw = []
    for count in SESSION_COUNTS:
        subset = ordered[:count]
        for repetition in range(1, REPETITIONS + 1):
            started = time.perf_counter()
            index = load_index(args, subset)
            build_s = time.perf_counter() - started
            candidates = 0
            matched = 0
            lookup_s = 0.0
            vote_s = 0.0
            for _, query, _ in queries:
                before = time.perf_counter()
                matches = index.lookup(query.hashes)
                middle = time.perf_counter()
                vote(query, matches)
                lookup_s += middle - before
                vote_s += time.perf_counter() - middle
                candidates += index.last_candidates_examined
                matched += len(matches.query_index)
            raw.append(
                {
                    "sessions": count,
                    "repetition": repetition,
                    "hashes": index.size(),
                    "index_bytes": index.nbytes(),
                    "build_s": round(build_s, 6),
                    "queries": len(queries),
                    "mean_query_hashes": round(query_hashes, 1),
                    "mean_lookup_ms": round(1000 * lookup_s / len(queries), 6),
                    "mean_vote_ms": round(1000 * vote_s / len(queries), 6),
                    "mean_query_ms": round(1000 * (lookup_s + vote_s) / len(queries), 6),
                    "mean_candidates": round(candidates / len(queries), 1),
                    "mean_matches": round(matched / len(queries), 1),
                }
            )
            print(raw[-1])
    write_csv("scaling_raw.csv", raw)
    summary = []
    for count in SESSION_COUNTS:
        rows = [r for r in raw if r["sessions"] == count]
        index = load_index(args, ordered[:count])
        negatives = [(q, d) for spec, q, d in queries if spec.kind == "not_found"]
        false_positives = sum(
            decide(
                segment_matches(q, index.lookup(q.hashes), DEFAULT_MATCHING, DEFAULT_CONFIG.hop_s),
                d,
                DEFAULT_MATCHING,
                DEFAULT_CONFIG.hop_s,
                store,
            ).kind
            != "not_found"
            for q, d in negatives
        )
        entry = {
            "sessions": count,
            "hashes": rows[0]["hashes"],
            "index_bytes": rows[0]["index_bytes"],
            "mean_candidates": rows[0]["mean_candidates"],
            "mean_matches": rows[0]["mean_matches"],
            "negative_queries": len(negatives),
            "false_positive_rate": round(false_positives / len(negatives), 4),
        }
        for metric in ("build_s", "mean_lookup_ms", "mean_vote_ms", "mean_query_ms"):
            values = np.array([r[metric] for r in rows])
            entry[f"{metric}_mean"] = round(float(values.mean()), 6)
            entry[f"{metric}_std"] = round(float(values.std(ddof=1)), 6)
        entry["environment"] = environment()
        summary.append(entry)
    write_csv("scaling_summary.csv", summary)


if __name__ == "__main__":
    main()
