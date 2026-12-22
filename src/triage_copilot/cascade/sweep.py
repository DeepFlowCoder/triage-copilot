"""Threshold sweep and the cascade's accuracy, coverage and cost on a set of answered cases."""

from __future__ import annotations

from dataclasses import dataclass

from triage_copilot.cascade.llm import Route
from triage_copilot.cascade.model import TriageModel
from triage_copilot.evals import metrics as M
from triage_copilot.evals import report
from triage_copilot.evals.runner import Runner
from triage_copilot.evals.sets import Item

# Candidate thresholds on the calibrated confidence; 1.01 sends everything to the LLM.
THRESHOLDS = [round(i / 100, 2) for i in range(0, 101)] + [1.01]
# The captain's rule: the most complaints answered without an LLM while staying within one
# accuracy point of the best small LLM on its own.
MARGIN = 0.01


@dataclass(frozen=True)
class Case:
    id: int
    truth: str
    local: str  # the TF-IDF model's label
    confidence: float
    llm: str | None  # the LLM's label; None when its answer was not valid JSON in the schema
    llm_cost_usd: float


def build_cases(model: TriageModel, items: list[Item], route: Route, runner: Runner) -> list[Case]:
    """Local predictions plus the cached answer of `route` for every item; a miss raises."""
    local = model.predict([i.text for i in items])
    cases = []
    for item, label, conf in zip(items, local.labels, local.confidence, strict=True):
        entry = runner.answer(route.model, item.text, route.prompt, route.protocol)
        cases.append(
            Case(
                item.id,
                item.label,
                label,
                float(conf),
                report.predict(entry, runner.problems, runner.prods),
                entry.cost_usd,
            )
        )
    return cases


@dataclass(frozen=True)
class Point:
    threshold: float
    coverage: float  # share answered without calling the LLM
    accuracy: float
    cost_per_1000_usd: float


def final_label(case: Case, threshold: float) -> str | None:
    return case.local if case.confidence >= threshold else case.llm


def point(cases: list[Case], threshold: float) -> Point:
    local = [c.confidence >= threshold for c in cases]
    correct = [final_label(c, threshold) == c.truth for c in cases]
    spend = sum(c.llm_cost_usd for c, is_local in zip(cases, local, strict=True) if not is_local)
    n = len(cases)
    return Point(threshold, sum(local) / n, sum(correct) / n, spend / n * 1000)


def sweep(cases: list[Case]) -> list[Point]:
    return [point(cases, t) for t in THRESHOLDS]


def choose(points: list[Point], llm_accuracy: float, margin: float = MARGIN) -> Point:
    """Largest coverage whose accuracy is within `margin` of the LLM alone; the lowest threshold
    among equals. The all-LLM end of the sweep always qualifies."""
    ok = [p for p in points if p.accuracy >= llm_accuracy - margin - 1e-12]
    return max(ok, key=lambda p: (p.coverage, -p.threshold))


def choose_accuracy_first(points: list[Point]) -> Point:
    """The most accurate point; among equals the largest coverage, then the lowest threshold."""
    return max(points, key=lambda p: (round(p.accuracy, 12), p.coverage, -p.threshold))


def llm_accuracy(cases: list[Case]) -> float:
    return sum(c.llm == c.truth for c in cases) / len(cases)


def local_accuracy(cases: list[Case]) -> float:
    return sum(c.local == c.truth for c in cases) / len(cases)


def interval(cases: list[Case], stat) -> M.Interval:
    """95% bootstrap interval of `stat(subset of cases)`, same resampling as the evals table."""
    lo, hi = M.bootstrap(lambda idx: stat([cases[i] for i in idx]), len(cases))
    return M.Interval(stat(cases), lo, hi)
