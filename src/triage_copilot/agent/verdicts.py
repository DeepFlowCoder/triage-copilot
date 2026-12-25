"""What a judge's verdict says about a draft, and how two raters agree.

This module imports no model SDK (google.adk, litellm), so the public demo's Bandeja can read
verdicts without paying their import time at startup. Keep it that way.
"""

from __future__ import annotations


def is_faithful(v: dict | None) -> bool | None:
    return None if v is None else bool(v["supported"]) and all(v["supported"])


def faithful(row: dict) -> bool | None:
    return is_faithful(row.get("verdict"))


def cross_faithful(row: dict) -> bool | None:
    return is_faithful(row.get("cross_verdict"))


def agreement_stats(first: list[bool], second: list[bool]) -> dict:
    """Agreement and Cohen's kappa between two raters' calls on the same drafts."""
    n = len(first)
    both = sum(a and b for a, b in zip(first, second, strict=True))
    neither = sum((not a) and (not b) for a, b in zip(first, second, strict=True))
    yes_a, yes_b = sum(first), sum(second)
    observed = (both + neither) / n if n else 0.0
    expected = (yes_a / n) * (yes_b / n) + (1 - yes_a / n) * (1 - yes_b / n) if n else 0.0
    return {
        "n": n,
        "agree": both + neither,
        "agreement": observed,
        "kappa": (observed - expected) / (1 - expected) if expected < 1 else 1.0,
        "first_faithful": yes_a,
        "second_faithful": yes_b,
        "both_faithful": both,
        "both_unfaithful": neither,
    }


def agreement(rows: list[dict], ratings: dict[tuple[int, str], bool]) -> dict:
    judged = [(r, ratings[(r["id"], r["model"])]) for r in rows if (r["id"], r["model"]) in ratings]
    judged = [(r, h) for r, h in judged if faithful(r) is not None]
    stats = agreement_stats([bool(faithful(r)) for r, _ in judged], [h for _, h in judged])
    return {
        "n": stats["n"],
        "agree": stats["agree"],
        "agreement": stats["agreement"],
        "kappa": stats["kappa"],
        "judge_faithful": stats["first_faithful"],
        "human_faithful": stats["second_faithful"],
        "both_faithful": stats["both_faithful"],
        "both_unfaithful": stats["both_unfaithful"],
    }
