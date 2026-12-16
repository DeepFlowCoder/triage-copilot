"""Intent: the metrics the public table shows are right (accuracy and macro F1 with 95% bootstrap
CI, p50 and p95 latency, Spanish drop, as the project owner asked). Expected values are worked
out by hand from the small inputs below."""

import pytest

from triage_copilot.evals import metrics as M

TRUTH = ["a", "a", "b", "b", "c"]
PRED = ["a", "b", "b", "b", None]  # one wrong, one invalid


def test_accuracy_counts_invalid_as_wrong():
    assert M.accuracy(TRUTH, PRED) == pytest.approx(3 / 5)


def test_macro_f1_is_the_mean_over_true_labels():
    # a: tp1 fn1 -> 2/3. b: tp2 fp1 -> 4/5. c: never hit -> 0.
    assert M.macro_f1(TRUTH, PRED) == pytest.approx((2 / 3 + 4 / 5 + 0) / 3)


def test_percentile_is_nearest_rank():
    values = [float(v) for v in range(1, 11)]
    assert M.percentile(values, 50) == 5.0
    assert M.percentile(values, 95) == 10.0
    assert M.percentile([7.0], 95) == 7.0


def test_bootstrap_interval_brackets_the_value_and_repeats():
    truth = ["a", "b"] * 50
    pred = [t if i % 5 else "z" for i, t in enumerate(truth)]  # 80% right
    s1, s2 = M.score(truth, pred), M.score(truth, pred)
    assert s1 == s2
    acc = s1["accuracy"]
    assert acc.value == pytest.approx(0.8)
    assert acc.low < 0.8 < acc.high
    assert 0.65 < acc.low and acc.high < 0.95


def test_perfect_answers_give_a_degenerate_interval():
    acc = M.score(["a", "b", "a"], ["a", "b", "a"])["accuracy"]
    assert (acc.value, acc.low, acc.high) == (1.0, 1.0, 1.0)


def test_spanish_drop_is_english_minus_spanish_accuracy_in_points():
    truth = ["a", "b", "a", "b"]
    en = ["a", "b", "a", "b"]
    es = ["a", "b", "b", "a"]
    assert M.spanish_drop(truth, en, es).value == pytest.approx(50.0)
