"""Monthly drift of the local model over the 2026 test months that have narratives."""

from __future__ import annotations

import math
from collections import Counter

MONTHS = [f"2026-0{m}" for m in range(1, 8)]  # the CFPB archive has no narratives after 14 Aug
PSI_FLOOR = 1e-4


def psi(expected: Counter, actual: Counter, labels: list[str]) -> float:
    """Population stability index of the label mix; below 0.1 is steady, above 0.25 a shift."""
    te, ta = sum(expected.values()), sum(actual.values())
    total = 0.0
    for label in labels:
        e = max(expected[label] / te, PSI_FLOOR)
        a = max(actual[label] / ta, PSI_FLOOR)
        total += (a - e) * math.log(a / e)
    return total


def row(name: str, truth, pred, conf, threshold: float, train_mix: Counter, labels) -> dict:
    n = len(truth)
    local = [c >= threshold for c in conf]
    n_local = sum(local)
    local_ok = sum(t == p for t, p, is_local in zip(truth, pred, local, strict=True) if is_local)
    return {
        "period": name,
        "n": n,
        "mean_confidence": sum(conf) / n,
        "coverage": n_local / n,
        "local_accuracy": local_ok / n_local if n_local else None,
        "model_accuracy": sum(t == p for t, p in zip(truth, pred, strict=True)) / n,
        "label_psi": psi(train_mix, Counter(truth), labels),
    }


def monthly(
    records: list[dict], pred, conf, threshold: float, train_mix: Counter, labels: list[str]
) -> list[dict]:
    by_month: dict[str, list[int]] = {m: [] for m in MONTHS}
    for i, r in enumerate(records):
        month = r["date_received"][:7]
        if month in by_month:
            by_month[month].append(i)
    out = []
    for month, idx in by_month.items():
        if not idx:
            continue
        out.append(
            row(
                month,
                [records[i]["label"] for i in idx],
                [pred[i] for i in idx],
                [conf[i] for i in idx],
                threshold,
                train_mix,
                labels,
            )
        )
    return out
