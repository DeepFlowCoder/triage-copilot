"""The numbers behind the README: sweep on validation, report on test, monthly drift."""

from __future__ import annotations

from collections import Counter

from triage_copilot.cascade import drift, sweep, validation
from triage_copilot.cascade.model import TriageModel
from triage_copilot.evals.config import Model
from triage_copilot.evals.runner import Runner
from triage_copilot.evals.sets import load_set


def _iv(i, digits: int = 4) -> dict:
    return {
        "value": round(i.value, digits),
        "low": round(i.low, digits),
        "high": round(i.high, digits),
    }


def _point(p: sweep.Point) -> dict:
    return {
        "threshold": p.threshold,
        "coverage": round(p.coverage, 4),
        "accuracy": round(p.accuracy, 4),
        "cost_per_1000_usd": round(p.cost_per_1000_usd, 4),
    }


def validation_sweep(model: TriageModel, llm: Model, runner: Runner) -> dict:
    """Pick the threshold on the validation sample, never on test."""
    cases = sweep.build_cases(model, validation.items(validation.load_sample()), llm, runner)
    points = sweep.sweep(cases)
    base = sweep.llm_accuracy(cases)
    chosen = sweep.choose(points, base)
    return {
        "llm": llm.name,
        "n": len(cases),
        "rule": (
            f"largest coverage with accuracy within {sweep.MARGIN * 100:.0f} point of the LLM alone"
        ),
        "llm_accuracy": _iv(sweep.interval(cases, sweep.llm_accuracy)),
        "local_accuracy": _iv(sweep.interval(cases, sweep.local_accuracy)),
        "chosen": _point(chosen),
        "points": [_point(p) for p in points],
    }


def test_report(model: TriageModel, llm: Model, runner: Runner, threshold: float) -> dict:
    """The final numbers: the committed bank is drawn from the 2026 test split."""
    cases = sweep.build_cases(model, load_set("bank"), llm, runner)
    all_llm, all_local = sweep.point(cases, 1.01), sweep.point(cases, 0.0)
    at = sweep.point(cases, threshold)

    def row(point: sweep.Point) -> dict:
        t = point.threshold
        return {
            "threshold": t,
            "coverage": _iv(sweep.interval(cases, lambda cs: sweep.point(cs, t).coverage)),
            "accuracy": _iv(sweep.interval(cases, lambda cs: sweep.point(cs, t).accuracy)),
            "cost_per_1000_usd": round(point.cost_per_1000_usd, 4),
        }

    return {
        "set": "bank",
        "n": len(cases),
        "llm": llm.name,
        "rows": {"llm_only": row(all_llm), "local_only": row(all_local), "cascade": row(at)},
    }


def monthly_drift(
    model: TriageModel, test: list[dict], train: list[dict], threshold: float, sample: list[dict]
) -> dict:
    labels = sorted({r["label"] for r in train})
    train_mix = Counter(r["label"] for r in train)
    in_window = [r for r in test if r["date_received"][:7] in drift.MONTHS]

    def predict(records):
        p = model.predict([r["narrative"] for r in records])
        return p.labels, list(map(float, p.confidence))

    pred, conf = predict(in_window)
    rows = drift.monthly(in_window, pred, conf, threshold, train_mix, labels)
    rows.append(
        drift.row(
            "2026-01..07", [r["label"] for r in in_window], pred, conf, threshold, train_mix, labels
        )
    )
    s_pred, s_conf = predict(sample)
    baseline = drift.row(
        "validation sample",
        [r["label"] for r in sample],
        s_pred,
        s_conf,
        threshold,
        train_mix,
        labels,
    )
    return {"threshold": threshold, "baseline": baseline, "months": rows, "train_n": len(train)}
