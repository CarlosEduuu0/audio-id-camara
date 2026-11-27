from itertools import product

from audio_id.evaluation.metrics import cut_precision_recall, expected_kind, false_positive_rate, macro_accuracy
from audio_id.fingerprint.config import DEFAULT_CONFIG
from audio_id.matching.decision import decide
from audio_id.matching.segmentation import MatchingConfig, audible_bins, segment_matches

from common import base_parser, base_session_ids, fingerprint_query, load_index, load_queries, load_store, write_csv

TOLERANCES = [2, 8, 20, 80]
MIN_VOTES = [5, 10, 15, 20, 30, 50, 80]
MAX_GAPS_S = [0.5, 1.0, 2.0, 3.0]
MIN_COVERAGES = [0.7, 0.8, 0.85, 0.9]
MIN_QUERY_S = 2.0
CUT_TAU_S = 1.0
MAX_CLEAN_FPR = 0.01


def main() -> None:
    args = base_parser().parse_args()
    store = load_store(args)
    index = load_index(args, base_session_ids(store))
    prepared = []
    for spec in load_queries(args, "calibration"):
        query, duration_s = fingerprint_query(spec)
        prepared.append((spec, query, index.lookup(query.hashes), duration_s))
    print(f"{len(prepared)} calibration queries")
    rows = []
    for tolerance, min_votes, max_gap_s in product(TOLERANCES, MIN_VOTES, MAX_GAPS_S):
        base_cfg = MatchingConfig(tolerance, min_votes, max_gap_s, 0.8, MIN_QUERY_S)
        segmented = [
            segment_matches(query, matches, base_cfg, DEFAULT_CONFIG.hop_s) for _, query, matches, _ in prepared
        ]
        for min_coverage in MIN_COVERAGES:
            cfg = MatchingConfig(tolerance, min_votes, max_gap_s, min_coverage, MIN_QUERY_S)
            verdicts = [
                decide(
                    segments, duration_s, cfg, DEFAULT_CONFIG.hop_s, store,
                    audible_bins(query.offsets, DEFAULT_CONFIG.hop_s),
                )
                for segments, (_, query, _, duration_s) in zip(segmented, prepared)
            ]
            expected = [expected_kind(spec) for spec, *_ in prepared]
            predicted = [verdict.kind for verdict in verdicts]
            clean = [i for i, (spec, *_) in enumerate(prepared) if spec.degradation is None]
            precision, recall = cut_precision_recall(
                [spec.cut_points_s for spec, *_ in prepared], [v.cut_points_s for v in verdicts], CUT_TAU_S
            )
            rows.append(
                {
                    "delta_tolerance_frames": tolerance,
                    "min_votes": min_votes,
                    "max_gap_s": max_gap_s,
                    "min_coverage": min_coverage,
                    "macro_accuracy": round(macro_accuracy(expected, predicted), 4),
                    "clean_fpr": round(
                        false_positive_rate([expected[i] for i in clean], [predicted[i] for i in clean]), 4
                    ),
                    "fpr": round(false_positive_rate(expected, predicted), 4),
                    "cut_precision": round(precision, 4),
                    "cut_recall": round(recall, 4),
                }
            )
    write_csv("calibration.csv", rows)
    eligible = [row for row in rows if row["clean_fpr"] <= MAX_CLEAN_FPR] or rows
    ranked = sorted(
        eligible,
        key=lambda r: (r["macro_accuracy"], r["cut_recall"] + r["cut_precision"], r["min_votes"]),
        reverse=True,
    )
    for row in ranked[:8]:
        print(row)


if __name__ == "__main__":
    main()
