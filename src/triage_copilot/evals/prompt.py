"""The versioned triage prompt and the checks that decide whether an answer is valid."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from triage_copilot.evals.config import DATA, ROOT, labels

PROMPT_VERSION = "triage_v1"
TRANSLATE_VERSION = "translate_v1"


def products() -> list[str]:
    seen = set()
    for line in (DATA / "bank.jsonl").read_text(encoding="utf-8").splitlines():
        seen.add(json.loads(line)["sub_product"])
    return sorted(seen)


def template(task: str = PROMPT_VERSION) -> str:
    return (ROOT / "prompts" / f"{task}.md").read_text(encoding="utf-8")


def template_hash(text: str | None = None) -> str:
    return hashlib.sha256((text if text is not None else template()).encode()).hexdigest()[:16]


def render(complaint: str, problems: list[str], prods: list[str], text: str | None = None) -> str:
    # str.replace and not str.format: complaints contain braces.
    body = text if text is not None else template()
    body = body.replace("{problems}", "\n".join(f"- {p}" for p in problems))
    body = body.replace("{products}", "\n".join(f"- {p}" for p in prods))
    return body.replace("{complaint}", complaint)


def response_format(problems: list[str], prods: list[str]) -> dict:
    """The JSON-schema output mode, as LiteLLM's response_format.

    Anthropic's constrained output accepts no numeric bounds, so confidence is only typed as a
    number here; parse_answer still enforces [0, 1] and counts a miss as invalid.
    """
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "triage_answer",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "problem": {"type": "string", "enum": list(problems)},
                    "product": {"type": "string", "enum": list(prods)},
                    "confidence": {"type": "number"},
                    "reason": {"type": "string"},
                },
                "required": ["problem", "product", "confidence", "reason"],
                "additionalProperties": False,
            },
        },
    }


@dataclass(frozen=True)
class Answer:
    problem: str
    product: str
    confidence: float
    reason: str


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_answer(raw: str, problems: list[str], prods: list[str]) -> Answer | None:
    """Return the answer when `raw` is one JSON object in the schema, else None.

    Valid means: parseable, the four fields present, both labels from the given lists,
    confidence a number in [0, 1] and a non-empty reason. A markdown fence around the
    object is tolerated; any other prose is not.
    """
    try:
        obj = json.loads(_FENCE.sub("", raw.strip()))
    except (ValueError, TypeError):
        return None
    if not isinstance(obj, dict):
        return None
    problem, product = obj.get("problem"), obj.get("product")
    conf, reason = obj.get("confidence"), obj.get("reason")
    if problem not in problems or product not in prods:
        return None
    if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
        return None
    if not isinstance(reason, str) or not reason.strip():
        return None
    return Answer(problem, product, float(conf), reason.strip())


__all__ = ["PROMPT_VERSION", "Answer", "labels", "parse_answer", "products", "render"]
