"""Intent: the threshold is the largest-coverage one whose accuracy stays within one point of the
best small LLM alone, and the report gives coverage, accuracy and cost per 1,000 (plan piece 3,
the captain's words). Expected values are worked out by hand from the five cases below."""

from collections import Counter

import pytest

from triage_copilot.cascade import drift, sweep
from triage_copilot.cascade.sweep import Case
from triage_copilot.evals import metrics

# truth, local label, confidence, llm label, llm cost
CASES = [
    Case(1, "a", "a", 0.95, "a", 0.002),
    Case(2, "b", "b", 0.80, "a", 0.002),
    Case(3, "a", "b", 0.60, "a", 0.002),  # local wrong, LLM right
    Case(4, "b", "a", 0.40, "b", 0.002),  # local wrong, LLM right
    Case(5, "a", "a", 0.20, None, 0.002),  # LLM answer invalid: counts wrong
]


def test_point_uses_local_answer_at_or_above_the_threshold_and_pays_for_the_rest():
    p = sweep.point(CASES, 0.60)
    assert p.coverage == pytest.approx(3 / 5)  # 0.95, 0.80 and 0.60 stay local
    assert p.accuracy == pytest.approx(
        3 / 5
    )  # cases 1, 2 right; 3 wrong locally; 4 right; 5 invalid
    assert p.cost_per_1000_usd == pytest.approx(2 * 0.002 / 5 * 1000)


def test_the_ends_of_the_sweep_are_all_local_and_all_llm():
    local, llm = sweep.point(CASES, 0.0), sweep.point(CASES, 1.01)
    assert (local.coverage, local.accuracy, local.cost_per_1000_usd) == (1.0, 3 / 5, 0.0)
    assert (llm.coverage, llm.accuracy) == (0.0, 3 / 5)
    assert llm.cost_per_1000_usd == pytest.approx(0.002 * 1000)


def test_choose_takes_the_largest_coverage_within_the_margin_of_the_llm():
    points = sweep.sweep(CASES)
    # Accuracy is 4/5 only for thresholds above 0.60 up to 0.80 (cases 1 and 2 stay local).
    chosen = sweep.choose(points, 0.80, margin=0.0)
    assert (chosen.coverage, chosen.threshold) == (pytest.approx(2 / 5), 0.61)
    assert sweep.choose(points, 0.80, margin=0.2).coverage == pytest.approx(1.0)


def test_choose_falls_back_to_all_llm_when_no_threshold_is_close_enough():
    points = [sweep.Point(0.0, 1.0, 0.30, 0.0), sweep.Point(1.01, 0.0, 0.50, 2.0)]
    assert sweep.choose(points, 0.50).threshold == 1.01


def test_expected_calibration_error_is_the_weighted_gap_per_bin():
    # bin 0.8-0.9: two answers at 0.85, one right -> gap 0.35. bin 0.9-1.0: one at 1.0, right -> 0.
    ece = metrics.expected_calibration_error([0.85, 0.85, 1.0], [True, False, True])
    assert ece == pytest.approx(2 / 3 * 0.35)


def test_psi_is_zero_for_equal_mixes_and_grows_with_the_shift():
    labels = ["a", "b"]
    base = Counter({"a": 50, "b": 50})
    assert drift.psi(base, Counter({"a": 5, "b": 5}), labels) == pytest.approx(0.0)
    # 0.4 ln(0.9/0.5) + (-0.4) ln(0.1/0.5) = 0.2351 + 0.6438
    assert drift.psi(base, Counter({"a": 9, "b": 1}), labels) == pytest.approx(0.8789, abs=1e-3)


def test_monthly_drift_groups_by_month_and_ignores_months_without_narratives():
    records = [
        {"date_received": "2026-01-05", "label": "a"},
        {"date_received": "2026-01-20", "label": "b"},
        {"date_received": "2026-02-02", "label": "a"},
        {"date_received": "2026-08-01", "label": "a"},
    ]
    pred, conf = ["a", "a", "a", "a"], [0.9, 0.4, 0.7, 0.9]
    rows = drift.monthly(records, pred, conf, 0.5, Counter({"a": 1, "b": 1}), ["a", "b"])
    jan, feb = rows[0], rows[1]
    assert [r["period"] for r in rows] == ["2026-01", "2026-02"]
    assert jan["n"] == 2 and jan["coverage"] == 0.5 and jan["local_accuracy"] == 1.0
    assert feb["n"] == 1 and feb["model_accuracy"] == 1.0


def test_accuracy_first_takes_the_most_accurate_point_then_the_largest_coverage():
    # Intent: the second rule of decision 0008 maximizes accuracy, never the coverage margin.
    # Worked by hand: accuracy 4/5 holds for thresholds 0.61 to 0.80 with coverage 2/5.
    chosen = sweep.choose_accuracy_first(sweep.sweep(CASES))
    assert (chosen.accuracy, chosen.coverage, chosen.threshold) == (
        pytest.approx(4 / 5),
        pytest.approx(2 / 5),
        0.61,
    )
    tied = [sweep.Point(0.3, 0.9, 0.50, 0.0), sweep.Point(0.5, 0.4, 0.50, 1.0)]
    assert sweep.choose_accuracy_first(tied).coverage == 0.9


def test_the_cascade_llm_is_the_route_with_the_best_validation_accuracy_not_bank_accuracy():
    from triage_copilot.cascade import llm
    from triage_copilot.evals import config as C

    registry = C.load_registry()
    row = lambda acc, bank: {  # noqa: E731
        "validation": {"accuracy": {"value": acc}, "cost_per_1000_usd": 0.3},
        "bank": {"accuracy": {"value": bank}},
    }
    summary = {
        "models": {
            "gemini-3.1-flash-lite": row(0.414, 0.475),  # best on the bank, worst on validation
            "claude-haiku-5-5@json_schema#triage_v2": row(0.432, 0.4745),
            "gpt-6-luna@json_schema#triage_v2": row(0.429, 0.465),
            "claude-sonnet-5-5": {"gold": {}},  # strong and without validation: never a route
        }
    }
    route = llm.best_route(summary, registry)
    assert (route.model.name, route.prompt, route.protocol) == (
        "claude-haiku-5-5",
        "triage_v2",
        "json_schema",
    )
    assert route.label == "claude-haiku-5-5 (triage_v2, JSON schema)"
