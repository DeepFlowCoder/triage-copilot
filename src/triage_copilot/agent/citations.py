"""Code checks on a draft: JSON shape, citation ids, retrieval provenance and reply language."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

COMPLAINT_ID = "complaint"

_ES = frozenset(
    "el la los las de del que y en un una por con para mi me no se su al lo como mas pero "
    "fue han ha tengo esta este esa sin sobre cuenta dinero queja nuestra".split()
)
_EN = frozenset(
    "the of and to in a is that for it was on with my me not this have has but as be are i "
    "account money complaint they their".split()
)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_WORDS = re.compile(r"[a-záéíóúñü]+")


def detect_language(text: str) -> str:
    words = _WORDS.findall(text.lower())
    es = sum(w in _ES for w in words)
    en = sum(w in _EN for w in words)
    return "es" if es > en else "en"


@dataclass(frozen=True)
class Claim:
    text: str
    cites: tuple[str, ...]


@dataclass(frozen=True)
class Draft:
    language: str
    greeting: str
    claims: tuple[Claim, ...]
    closing: str

    def text(self) -> str:
        body = " ".join(f"{c.text} [{', '.join(c.cites)}]" for c in self.claims)
        return "\n\n".join(p for p in (self.greeting, body, self.closing) if p)


@dataclass
class Check:
    draft: Draft | None
    errors: list[str] = field(default_factory=list)
    cites_total: int = 0
    cites_valid: int = 0

    @property
    def ok(self) -> bool:
        return self.draft is not None and not self.errors


def check_draft(raw: str, complaint: str, known_ids: set[str], retrieved_ids: set[str]) -> Check:
    """Accept a draft only when every claim cites at least one source the run really retrieved.

    `known_ids` are every id in the corpus; `retrieved_ids` are the ids tools returned in this
    run. A citation passes when it is `complaint` or an id in both sets.
    """
    try:
        obj = json.loads(_FENCE.sub("", raw.strip()))
    except (ValueError, TypeError):
        return Check(None, ["the answer is not one JSON object"])
    if not isinstance(obj, dict) or not isinstance(obj.get("claims"), list) or not obj["claims"]:
        return Check(None, ['the object needs a non-empty "claims" list'])
    errors: list[str] = []
    claims: list[Claim] = []
    total = valid = 0
    for i, c in enumerate(obj["claims"], 1):
        text = c.get("text") if isinstance(c, dict) else None
        cites = c.get("cites") if isinstance(c, dict) else None
        if not isinstance(text, str) or not text.strip():
            errors.append(f"claim {i} has no text")
            continue
        if not isinstance(cites, list) or not cites or not all(isinstance(x, str) for x in cites):
            errors.append(f"claim {i} cites nothing")
            continue
        claims.append(Claim(text.strip(), tuple(cites)))
        for cite in cites:
            total += 1
            if cite == COMPLAINT_ID or (cite in known_ids and cite in retrieved_ids):
                valid += 1
            elif cite in known_ids:
                errors.append(f"claim {i} cites {cite}, which no tool returned in this run")
            else:
                errors.append(f"claim {i} cites {cite}, which is not a source id")
    language = obj.get("language")
    expected = detect_language(complaint)
    if language != expected:
        errors.append(f'"language" must be "{expected}", the language of the complaint')
    greeting = obj.get("greeting") if isinstance(obj.get("greeting"), str) else ""
    closing = obj.get("closing") if isinstance(obj.get("closing"), str) else ""
    draft = Draft(str(language), greeting.strip(), tuple(claims), closing.strip())
    return Check(draft, errors, total, valid)
