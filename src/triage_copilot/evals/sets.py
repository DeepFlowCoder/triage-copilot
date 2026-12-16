"""The evaluation sets: the bank, the gold candidates after human review, and the Spanish mirror."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

from triage_copilot.evals.config import DATA

SAMPLE_SEED = 7


@dataclass(frozen=True)
class Item:
    id: int
    text: str
    label: str
    set: str


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def load_review(path: Path | None = None) -> dict[int, dict]:
    path = path or DATA / "gold_review.jsonl"
    return {r["id"]: r for r in _read(path)} if path.exists() else {}


def load_set(name: str, data: Path = DATA) -> list[Item]:
    if name == "bank":
        return [
            Item(r["id"], r["narrative"], r["label"], "bank") for r in _read(data / "bank.jsonl")
        ]
    review = load_review(data / "gold_review.jsonl")
    items = []
    source = "gold_candidates.jsonl" if name == "gold" else "gold_es.jsonl"
    for r in _read(data / source):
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
