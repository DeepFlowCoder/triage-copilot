"""Verify-and-repair: a model that is neither the judge nor the drafter's provider checks claims."""

from __future__ import annotations

from triage_copilot.agent import citations as K
from triage_copilot.agent import judge as J
from triage_copilot.agent.index import Index
from triage_copilot.evals.config import Model, Registry
from triage_copilot.evals.runner import Runner

VERIFY_TASK = "verify_v1"
# The two drafters whose judge is not from Gemini's provider are verified by Gemini, so their
# verifier shares a provider with neither the draft model nor its judge. Gemini's own drafts have
# a judge from each other provider, so Haiku verifies them and shares a provider with only the
# second judge. Gemini's US$8 notional cap, not its free tier, limits how much of that fits.
VERIFIER_FOR_MODEL = {
    "claude-haiku-5-5": "gemini-3.1-flash-lite",
    "gpt-6-luna": "gemini-3.1-flash-lite",
    "gemini-3.1-flash-lite": "claude-haiku-5-5",
}


def verifier_for(draft_model: Model, registry: Registry) -> Model:
    """The verifier of a draft model; refuses an assignment that breaks decision 0005."""
    if draft_model.name not in VERIFIER_FOR_MODEL:
        raise ValueError(f"no verifier is assigned to {draft_model.name}")
    verifier = registry.models[VERIFIER_FOR_MODEL[draft_model.name]]
    judges = {J.judge_for(draft_model, registry).name}
    cross = J.cross_judge_for(draft_model, registry)
    if cross is not None:
        judges.add(cross.name)
    if verifier.provider == draft_model.provider:
        raise ValueError(f"{verifier.name} is from the provider of {draft_model.name}")
    if verifier.name in judges:
        raise ValueError(f"{verifier.name} judges the drafts of {draft_model.name}")
    return verifier


def verify(
    runner: Runner, model: Model, complaint: str, draft: K.Draft, index: Index
) -> tuple[J.Verdict | None, float, float]:
    """The verdict (None when unparseable) with the call's cost in US dollars and its latency."""
    entry = runner.answer(model, J.payload(complaint, draft, index), VERIFY_TASK)
    return J.parse_verdict(entry.raw, len(draft.claims)), entry.cost_usd, entry.latency_s
