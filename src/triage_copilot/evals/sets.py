"""The evaluation sets: bank, validation sample, reviewed gold and its Spanish mirror."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

from triage_copilot.evals.config import DATA, labels

SAMPLE_SEED = 7


@dataclass(frozen=True)
class Item:
    id: int
    text: str
    label: str
    set: str


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


DECISIONS = ("keep", "drop", "relabel")


class ReviewError(ValueError):
    """The gold review would change the truth in a way its writer could not have meant."""


def load_review(path: Path | None = None) -> dict[int, dict]:
    """The person's decisions on gold candidates.

    Every line is checked, because a misspelt decision or label would otherwise leave the CFPB
    label in place, or make a truth no model can answer, without any error.
    """
    path = path or DATA / "gold_review.jsonl"
    if not path.exists():
        return {}
    return parse_review(_read(path), path.name)


def parse_review(records: list[dict], source: str = "gold_review.jsonl") -> dict[int, dict]:
    """Check review records already read, with the same rules as the file."""
    problems = set(labels())
    review: dict[int, dict] = {}
    for n, r in enumerate(records, 1):
        where = f"{source} record {n} (id {r.get('id')})"
        decision = r.get("decision")
        if decision not in DECISIONS:
            raise ReviewError(f"{where}: decision {decision!r} is not one of {DECISIONS}")
        if decision == "relabel" and r.get("label") not in problems:
            raise ReviewError(f"{where}: relabel needs a label from data/labels.json")
        if decision != "relabel" and "label" in r:
            raise ReviewError(f"{where}: only relabel takes a label")
        if r["id"] in review:
            raise ReviewError(f"{where}: the complaint is reviewed twice")
        review[r["id"]] = r
    return review


def load_set(name: str, data: Path = DATA, review: dict[int, dict] | None = None) -> list[Item]:
    """A set; `review` replaces the file's decisions, so a rescore can use a review in memory."""
    if name == "bank":
        return [
            Item(r["id"], r["narrative"], r["label"], "bank") for r in _read(data / "bank.jsonl")
        ]
    if name == "validation":
        return [
            Item(r["id"], r["narrative"], r["label"], "validation")
            for r in _read(data / "validation_sample.jsonl")
        ]
    if review is None:
        review = load_review(data / "gold_review.jsonl")
    items = []
    source = "gold_candidates.jsonl" if name == "gold" else "gold_es.jsonl"
    rows = _read(data / source)
    unknown = sorted(set(review) - {r["id"] for r in rows})
    if unknown:
        raise ReviewError(f"gold_review.jsonl names complaints not in {source}: {unknown}")
    for r in rows:
        decision = review.get(r["id"])
        if decision and decision["decision"] == "drop":
            continue
        label = decision["label"] if decision and decision["decision"] == "relabel" else r["label"]
        items.append(Item(r["id"], r["narrative"], label, name))
    return items


def sample(items: list[Item], n: int | None) -> list[Item]:
    """A reproducible subset: the same n gives the same complaints, whatever the file order."""
    if n is None or n >= len(items):
        return items
    return random.Random(SAMPLE_SEED).sample(sorted(items, key=lambda i: i.id), n)
