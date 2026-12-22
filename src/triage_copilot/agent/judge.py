"""Faithfulness judge: a strong model from a different provider than the one that drafted."""

from __future__ import annotations

import json
from dataclasses import dataclass

from triage_copilot.agent import citations as K
from triage_copilot.agent.index import Index
from triage_copilot.evals.config import Model, Registry
from triage_copilot.evals.runner import Runner

JUDGE_TASK = "judge_v1"
# Each draft model is judged by a strong model of another provider, so no model grades itself
# or a sibling from its own provider.
JUDGE_FOR_PROVIDER = {
    "anthropic": "gpt-6-2-sol",
    "gemini": "gpt-6-2-sol",
    "openai": "claude-sonnet-5-5",
}
# Drafts that a second judge also reads, so the two judges can be compared on the same drafts.
# Gemini's drafts are judged by Sol (above) and by Sonnet, the judge of Luna's drafts, which puts
# Gemini beside Haiku under one judge and beside Luna under the other.
CROSS_JUDGE_FOR_MODEL = {"gemini-3.1-flash-lite": "claude-sonnet-5-5"}
SOURCE_CHARS = 3000


def judge_for(draft_model: Model, registry: Registry) -> Model:
    return registry.models[JUDGE_FOR_PROVIDER[draft_model.provider]]


def cross_judge_for(draft_model: Model, registry: Registry) -> Model | None:
    name = CROSS_JUDGE_FOR_MODEL.get(draft_model.name)
    return registry.models[name] if name else None


def payload(complaint: str, draft: K.Draft, index: Index) -> str:
    parts = [f'Complaint:\n"""\n{complaint}\n"""\n']
    for n, claim in enumerate(draft.claims, 1):
        parts.append(f"Claim {n}: {claim.text}")
        for cite in claim.cites:
            if cite == K.COMPLAINT_ID:
                parts.append("  Source complaint: the complaint above")
            else:
                doc = index.by_id[cite]
                parts.append(f'  Source {cite} ({doc.title}):\n  """{doc.text[:SOURCE_CHARS]}"""')
        parts.append("")
    return "\n".join(parts)


def last_json_object(raw: str) -> dict | None:
    """The last well-formed verdicts object in `raw`; some models write a broken one first."""
    decoder = json.JSONDecoder()
    found = None
    for i, ch in enumerate(raw):
        if ch == "{":
            try:
                obj, _ = decoder.raw_decode(raw, i)
            except ValueError:
                continue
            if isinstance(obj, dict) and "verdicts" in obj:
                found = obj
    return found


@dataclass(frozen=True)
class Verdict:
    supported: tuple[bool, ...]
    notes: tuple[str, ...]

    @property
    def faithful(self) -> bool:
        return bool(self.supported) and all(self.supported)


def parse_verdict(raw: str, n_claims: int) -> Verdict | None:
    obj = last_json_object(raw)
    if obj is None or not isinstance(obj["verdicts"], list) or len(obj["verdicts"]) != n_claims:
        return None
    supported, notes = [], []
    for want, v in enumerate(obj["verdicts"], 1):
        if (
            not isinstance(v, dict)
            or v.get("claim") != want
            or not isinstance(v.get("supported"), bool)
        ):
            return None
        supported.append(v["supported"])
        notes.append(str(v.get("note", "")))
    return Verdict(tuple(supported), tuple(notes))


def judge(runner: Runner, model: Model, complaint: str, draft: K.Draft, index: Index):
    entry = runner.answer(model, payload(complaint, draft, index), JUDGE_TASK)
    return parse_verdict(entry.raw, len(draft.claims))
