from pathlib import Path

from audio_id.evaluation.metrics import (
    KINDS,
    confusion_matrix,
    cut_precision_recall,
    expected_kind,
    false_positive_rate,
    macro_accuracy,
)
from audio_id.evaluation.queries import QuerySpec
from audio_id.fingerprint.config import DEFAULT_CONFIG
from audio_id.fingerprint.decode import decode_file
from audio_id.matching.decision import Verdict
from audio_id.service import verify

from common import base_parser, base_session_ids, load_index, load_queries, load_store, write_csv

CUT_TAUS_S = [0.5, 1.0, 1.7]


def provenance_error_s(spec: QuerySpec, verdict: Verdict) -> float | None:
    if spec.kind != "contained" or verdict.kind != "contained":
        return None
    part, report = spec.parts[0], verdict.segments[0]
    if report.session_code != part.session_code:
        return float("inf")
    expected = (part.source_start - report.source_start).total_seconds() + report.query_start_s
    return round(abs(expected), 3)


def summarize(rows: list[dict], label: str) -> dict:
    expected = [r["expected"] for r in rows]
    predicted = [r["predicted"] for r in rows]
    matrix = confusion_matrix(expected, predicted)
    summary = {"condition": label, "queries": len(rows)}
    for position, kind in enumerate(KINDS):
        total = int(matrix[position].sum())
        summary[f"accuracy_{kind}"] = round(float(matrix[position, position] / total), 4) if total else ""
    summary["macro_accuracy"] = round(macro_accuracy(expected, predicted), 4)
    summary["false_positive_rate"] = round(false_positive_rate(expected, predicted), 4)
    truth = [[float(c) for c in r["true_cuts"].split()] for r in rows]
    found = [[float(c) for c in r["predicted_cuts"].split()] for r in rows]
    for tau in CUT_TAUS_S:
        precision, recall = cut_precision_recall(truth, found, tau)
        summary[f"cut_precision_tau{tau}"] = round(precision, 4)
        summary[f"cut_recall_tau{tau}"] = round(recall, 4)
    errors = [r["provenance_error_s"] for r in rows if r["provenance_error_s"] != ""]
    summary["contained_provenance_checked"] = len(errors)
    summary["contained_provenance_max_error_s"] = max(errors) if errors else ""
    summary["contained_provenance_mean_error_s"] = round(sum(errors) / len(errors), 3) if errors else ""
    return summary


def main() -> None:
    parser = base_parser()
    parser.add_argument("--split", default="test")
    args = parser.parse_args()
    store = load_store(args)
    index = load_index(args, base_session_ids(store))
    rows = []
    for spec in load_queries(args, args.split):
        signal = decode_file(Path(spec.path), DEFAULT_CONFIG.sample_rate)
        verdict = verify(signal, index, store)
        error = provenance_error_s(spec, verdict)
        rows.append(
            {
                "query_id": spec.query_id,
                "kind": spec.kind,
                "degradation": spec.degradation or "clean",
                "duration_s": round(verdict.query_duration_s, 2),
                "expected": expected_kind(spec),
                "predicted": verdict.kind,
                "reason": verdict.reason or "",
                "coverage": round(verdict.coverage, 3),
                "segments": len(verdict.segments),
                "top_votes": max((s.votes for s in verdict.segments), default=0),
                "true_cuts": " ".join(str(c) for c in spec.cut_points_s),
                "predicted_cuts": " ".join(str(c) for c in verdict.cut_points_s),
                "provenance_error_s": "" if error is None else error,
            }
        )
    write_csv("accuracy_predictions.csv", rows)
    conditions = sorted({r["degradation"] for r in rows})
    write_csv(
        "accuracy_summary.csv",
        [summarize([r for r in rows if r["degradation"] == c], c) for c in conditions] + [summarize(rows, "all")],
    )


if __name__ == "__main__":
    main()
