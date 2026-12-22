"""The versioned triage prompt and the checks that decide whether an answer is valid."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from triage_copilot.evals.config import DATA, PROMPT_V1, PROMPT_V2, ROOT, labels

PROMPT_VERSION = PROMPT_V1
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


GOLD_REVIEW = ROOT / "docs" / "gold-review.md"
_GUIDE_HEAD = "Labels that are easy to confuse:"


def label_guide(path: Path = GOLD_REVIEW) -> str:
    """The label table of the gold review, as `- label: when to use it` lines.

    triage_v2 reads the guide from the page the reviewers use, so the model and the person
    deciding the gold truth follow one definition.
    """
    lines = path.read_text(encoding="utf-8").split(_GUIDE_HEAD, 1)[1].splitlines()
    rows = []
    for line in lines:
        if line.startswith("|") and not line.startswith("|---") and "Use it when" not in line:
            label, when = (c.strip() for c in line.strip("|").split("|", 1))
            rows.append(f"- {label}: {when}")
        elif rows and not line.startswith("|"):
            break
    return "\n".join(rows)


# The guide is part of every triage_v2 request but not of its template file, so it is pinned
# here: editing docs/gold-review.md must not silently turn the 6,398 cached answers into answers
# to a prompt nobody asked. Update the pin only together with a rerun of triage_v2.
LABEL_GUIDE_V2_SHA = "0b9044bc71ccf26b"


def label_guide_hash(path: Path = GOLD_REVIEW) -> str:
    return hashlib.sha256(label_guide(path).encode()).hexdigest()[:16]


def render(
    complaint: str,
    problems: list[str],
    prods: list[str],
    text: str | None = None,
    neighbors: str = "",
) -> str:
    # Not str.format: complaints contain braces. The two free-text parts go in one pass, so a
    # placeholder written inside a complaint or a neighbour is never expanded.
    body = text if text is not None else template()
    body = body.replace("{problems}", "\n".join(f"- {p}" for p in problems))
    body = body.replace("{products}", "\n".join(f"- {p}" for p in prods))
    if "{label_guide}" in body:
        body = body.replace("{label_guide}", label_guide())
    fills = {"complaint": complaint, "neighbors": neighbors}
    return _FREE_TEXT_SLOT.sub(lambda m: fills[m.group(1)], body)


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


_FREE_TEXT_SLOT = re.compile(r"\{(complaint|neighbors)\}")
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


__all__ = ["PROMPT_V2", "PROMPT_VERSION", "Answer", "labels", "parse_answer", "products", "render"]
