import numpy as np
import pytest

from audio_id.evaluation.metrics import (
    KINDS,
    confusion_matrix,
    cut_precision_recall,
    expected_kind,
    false_positive_rate,
    fit_model,
    macro_accuracy,
)
from audio_id.evaluation.queries import QuerySpec


def spec(kind: str) -> QuerySpec:
    return QuerySpec("q", kind, [], [], None, "test", "")


def test_expected_kind():
    assert [expected_kind(spec(k)) for k in ("contained", "edited_splice", "edited_removal", "not_found")] == [
        "contained",
        "edited",
        "edited",
        "not_found",
    ]


def test_confusion_matrix_order():
    assert KINDS == ("contained", "edited", "not_found")
    matrix = confusion_matrix(
        ["contained", "contained", "edited", "not_found"], ["contained", "edited", "not_found", "not_found"]
    )
    np.testing.assert_array_equal(matrix, [[1, 1, 0], [0, 0, 1], [0, 0, 1]])


def test_macro_accuracy_weights_classes_equally():
    expected = ["contained"] * 9 + ["not_found"]
    predicted = ["contained"] * 9 + ["edited"]
    assert macro_accuracy(expected, predicted) == pytest.approx(0.5)


def test_fpr():
    expected = ["not_found", "not_found", "not_found", "not_found", "contained"]
    predicted = ["not_found", "edited", "contained", "not_found", "not_found"]
    assert false_positive_rate(expected, predicted) == pytest.approx(0.5)
    assert false_positive_rate(["contained"], ["contained"]) == 0.0


def test_cut_pr_exact():
    assert cut_precision_recall([[5.0, 11.0], [8.0]], [[5.0, 11.0], [8.0]], 1.0) == (1.0, 1.0)


def test_cut_pr_tolerance():
    assert cut_precision_recall([[0.0]], [[0.9]], 1.0) == (1.0, 1.0)
    assert cut_precision_recall([[0.0]], [[1.1]], 1.0) == (0.0, 0.0)


def test_cut_pr_matches_one_to_one():
    precision, recall = cut_precision_recall([[5.0]], [[4.8, 5.2]], 1.0)
    assert (precision, recall) == (0.5, 1.0)


def test_cut_pr_counts_cuts_across_queries_separately():
    precision, recall = cut_precision_recall([[5.0], []], [[], [5.0]], 1.0)
    assert (precision, recall) == (0.0, 0.0)


def test_cut_pr_empty():
    assert cut_precision_recall([[]], [[]], 1.0) == (1.0, 1.0)


def test_fit_recovers_linear():
    n = np.array([1.0, 2.0, 4.0, 8.0, 16.0])
    result = fit_model(n, 3 * n + 2, "n")
    assert (result.a, result.b) == (pytest.approx(3), pytest.approx(2))
    assert result.r2 == pytest.approx(1)


def test_fit_recovers_nlogn():
    n = np.array([16.0, 64.0, 256.0, 1024.0])
    result = fit_model(n, 0.5 * n * np.log2(n) + 7, "nlogn")
    assert result.a == pytest.approx(0.5)
    assert result.r2 == pytest.approx(1)


def test_fit_n2_and_logn():
    n = np.array([2.0, 4.0, 8.0, 16.0])
    assert fit_model(n, 2 * n**2, "n2").a == pytest.approx(2)
    assert fit_model(n, 5 * np.log2(n) + 1, "logn").a == pytest.approx(5)
    assert fit_model(n, 5 * np.log2(n) + 1, "n").r2 < 0.99
