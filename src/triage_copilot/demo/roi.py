"""The ROI tab arithmetic: manual triage against the cascade, from editable assumptions."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Assumptions:
    complaints_per_month: float = 5000
    minutes_per_manual_triage: float = 4.0
    hourly_cost_usd: float = 20.0
    minutes_per_review: float = 1.0  # a person checking each automated answer
    local_share: float = 0.7  # answered by the local model, no LLM call
    llm_cost_per_1000_usd: float = 0.2323  # the best small model's table row


@dataclass(frozen=True)
class Roi:
    manual_cost_usd: float
    automated_cost_usd: float
    monthly_savings_usd: float
    savings_pct: float
    hours_saved: float
    llm_cost_usd: float


def validate(a: Assumptions) -> None:
    for name in (
        "complaints_per_month",
        "minutes_per_manual_triage",
        "hourly_cost_usd",
        "minutes_per_review",
        "llm_cost_per_1000_usd",
    ):
        value = getattr(a, name)
        if not isinstance(value, (int, float)) or value != value or value < 0:
            raise ValueError(f"{name} must be a number of at least 0")
    if not 0 <= a.local_share <= 1:
        raise ValueError("local_share must be between 0 and 1")


def compute(a: Assumptions) -> Roi:
    validate(a)
    per_minute = a.hourly_cost_usd / 60
    manual = a.complaints_per_month * a.minutes_per_manual_triage * per_minute
    review = a.complaints_per_month * a.minutes_per_review * per_minute
    llm = a.complaints_per_month * (1 - a.local_share) * a.llm_cost_per_1000_usd / 1000
    automated = review + llm
    saved = manual - automated
    hours = a.complaints_per_month * (a.minutes_per_manual_triage - a.minutes_per_review) / 60
    return Roi(
        manual_cost_usd=manual,
        automated_cost_usd=automated,
        monthly_savings_usd=saved,
        savings_pct=100 * saved / manual if manual else 0.0,
        hours_saved=hours,
        llm_cost_usd=llm,
    )
