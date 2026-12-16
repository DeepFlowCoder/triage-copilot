"""Metrics over (truth, prediction) pairs; a None prediction is an invalid answer, counted wrong."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

BOOTSTRAP_ROUNDS = 1000
BOOTSTRAP_SEED = 20260815


def accuracy(truth: list[str], pred: list[str | None]) -> float:
    return sum(t == p for t, p in zip(truth, pred, strict=True)) / len(truth)


def macro_f1(truth: list[str], pred: list[str | None]) -> float:
    """Mean F1 over the labels in `truth`; a label with no true or predicted hit scores 0."""
    f1s = []
    for label in sorted(set(truth)):
        tp = sum(t == label and p == label for t, p in zip(truth, pred, strict=True))
        fp = sum(t != label and p == label for t, p in zip(truth, pred, strict=True))
        fn = sum(t == label and p != label for t, p in zip(truth, pred, strict=True))
        denom = 2 * tp + fp + fn
        f1s.append(2 * tp / denom if denom else 0.0)
    return sum(f1s) / len(f1s)


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile: the smallest value with at least q% of the values at or below it."""
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]


@dataclass(frozen=True)
class Interval:
    value: float
    low: float
    high: float


def bootstrap(stat, n: int, rounds: int = BOOTSTRAP_ROUNDS, seed: int = BOOTSTRAP_SEED):
    """95% percentile interval of `stat(indices)` over resamples of range(n) with replacement."""
    rng = random.Random(seed)
    base = list(range(n))
    draws = sorted(stat(rng.choices(base, k=n)) for _ in range(rounds))
    return draws[int(0.025 * rounds)], draws[int(0.975 * rounds) - 1]


def score(truth: list[str], pred: list[str | None]) -> dict[str, Interval]:
    def pick(xs, idx):
        return [xs[i] for i in idx]

    out = {}
    for name, fn in (("accuracy", accuracy), ("macro_f1", macro_f1)):
        lo, hi = bootstrap(lambda idx, fn=fn: fn(pick(truth, idx), pick(pred, idx)), len(truth))
        out[name] = Interval(fn(truth, pred), lo, hi)
    return out


def spanish_drop(truth: list[str], en: list[str | None], es: list[str | None]) -> Interval:
    """Accuracy on the English gold minus accuracy on its Spanish mirror, in points, same items."""

    def drop(idx):
        return 100 * (
            accuracy([truth[i] for i in idx], [en[i] for i in idx])
            - accuracy([truth[i] for i in idx], [es[i] for i in idx])
        )

    lo, hi = bootstrap(drop, len(truth))
    return Interval(drop(range(len(truth))), lo, hi)


def expected_calibration_error(confidence: list[float], correct: list[bool], bins: int = 10):
    """Weighted mean gap between confidence and accuracy over equal-width confidence bins."""
    total, gap = len(confidence), 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        idx = [i for i, c in enumerate(confidence) if lo <= c < hi or (b == bins - 1 and c == 1)]
        if idx:
            acc = sum(correct[i] for i in idx) / len(idx)
            conf = sum(confidence[i] for i in idx) / len(idx)
            gap += len(idx) / total * abs(acc - conf)
    return gap
