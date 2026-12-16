"""Gold-set tools: flag candidates the CFPB label disagrees on, and build the Spanish mirror."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from triage_copilot.data.pii import find_pii
from triage_copilot.evals import prompt as P
from triage_copilot.evals.config import DATA, Model
from triage_copilot.evals.runner import Runner
from triage_copilot.evals.sets import Item, _read


def majority(votes: list[str | None]) -> str | None:
    """The label at least two of the votes agree on; invalid votes (None) do not count."""
    counts = Counter(v for v in votes if v is not None)
    if not counts:
        return None
    label, n = counts.most_common(1)[0]
    return label if n >= 2 else None


def flag_candidates(items: list[Item], predictions: dict[str, dict[str, str | None]]) -> list[dict]:
    """Candidates where the CFPB label is not the majority of the providers' answers.

    `predictions` maps provider model name -> {complaint id (str) -> predicted label or None}.
    A candidate with no majority is also flagged: nobody can say the CFPB label is confirmed.
    """
    flags = []
    for item in items:
        votes = {m: p.get(str(item.id)) for m, p in predictions.items()}
        maj = majority(list(votes.values()))
        if maj != item.label:
            flags.append(
                {
                    "id": item.id,
                    "cfpb_label": item.label,
                    "majority": maj,
                    "reason": "no_majority" if maj is None else "disagrees",
                    "votes": votes,
                }
            )
    return flags


def translate_gold(runner: Runner, model: Model, data: Path = DATA) -> list[dict]:
    """Translate every gold candidate to Spanish; the mirror is synthetic and says so."""
    source = _read(data / "gold_candidates.jsonl")
    items = [Item(r["id"], r["narrative"], r["label"], "gold") for r in source]
    done = runner.run(model, items, task=P.TRANSLATE_VERSION)
    out = []
    for r, (_, entry) in zip(source, done, strict=True):
        if entry is None:
            raise RuntimeError(f"translation of {r['id']} failed; rerun, the cache keeps the rest")
        translated = entry.raw.strip()
        if find_pii(translated):
            raise RuntimeError(f"translation of {r['id']} contains personal data; not written")
        out.append(
            {
                "id": r["id"],
                "label": r["label"],
                "narrative": translated,
                "synthetic": True,
                "translated_by": model.name,
                "source_language": "en",
            }
        )
    return out


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8",
    )
