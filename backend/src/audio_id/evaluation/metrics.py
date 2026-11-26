from dataclasses import dataclass
from typing import Literal

import numpy as np

from audio_id.evaluation.queries import QuerySpec

KINDS = ("contained", "edited", "not_found")

Model = Literal["n", "nlogn", "n2", "logn"]


@dataclass(frozen=True)
class FitResult:
    a: float
    b: float
    r2: float


def expected_kind(spec: QuerySpec) -> str:
    return "edited" if spec.kind.startswith("edited") else spec.kind


def confusion_matrix(expected: list[str], predicted: list[str]) -> np.ndarray:
    matrix = np.zeros((len(KINDS), len(KINDS)), dtype=np.int64)
    for truth, guess in zip(expected, predicted):
        matrix[KINDS.index(truth), KINDS.index(guess)] += 1
    return matrix


def macro_accuracy(expected: list[str], predicted: list[str]) -> float:
    matrix = confusion_matrix(expected, predicted)
    totals = matrix.sum(axis=1)
    present = totals > 0
    return float(np.mean(np.diag(matrix)[present] / totals[present]))


def false_positive_rate(expected: list[str], predicted: list[str]) -> float:
    negatives = [guess for truth, guess in zip(expected, predicted) if truth == "not_found"]
    if not negatives:
        return 0.0
    return sum(guess != "not_found" for guess in negatives) / len(negatives)


def cut_precision_recall(
    true_cuts: list[list[float]], pred_cuts: list[list[float]], tau_s: float
) -> tuple[float, float]:
    matched = 0
    for truth, predicted in zip(true_cuts, pred_cuts):
        available = sorted(predicted)
        for cut in sorted(truth):
            close = [p for p in available if abs(p - cut) <= tau_s]
            if close:
                available.remove(min(close, key=lambda p: abs(p - cut)))
                matched += 1
    total_true = sum(len(c) for c in true_cuts)
    total_pred = sum(len(c) for c in pred_cuts)
    precision = matched / total_pred if total_pred else float(total_true == 0)
    recall = matched / total_true if total_true else 1.0
    return precision, recall


def fit_model(x: np.ndarray, y: np.ndarray, model: Model) -> FitResult:
    n = np.asarray(x, dtype=np.float64)
    target = np.asarray(y, dtype=np.float64)
    shapes = {"n": lambda v: v, "nlogn": lambda v: v * np.log2(v), "n2": lambda v: v**2, "logn": np.log2}
    basis = np.column_stack((shapes[model](n), np.ones_like(n)))
    (a, b), *_ = np.linalg.lstsq(basis, target, rcond=None)
    residual = float(np.sum((target - basis @ np.array([a, b])) ** 2))
    spread = float(np.sum((target - target.mean()) ** 2))
    return FitResult(a=float(a), b=float(b), r2=1.0 - residual / spread if spread else 1.0)
