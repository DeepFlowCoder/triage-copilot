"""Recall and precision of the masking, per entity type, on two sets.

Smoke test: fake personal data is injected into the gold complaints and their Spanish mirror from
a fixed seed every time the evaluation runs and is never written to disk. Its sentences have the
shapes the masking rules look for, so it only shows that the rules still work on what they were
written for.

Independent set: public fake-PII documents (`independent.py`, pinned in
`data/MANIFEST.json`). The rules were written from its `dev` half, so only the `heldout`
half's numbers are the ones to quote.

Only counts are kept (`results/pii_masking.json`).

Recall: the share of injected values whose whole span is covered by spans of the same type.
Precision: the share of predicted spans of a type that overlap an injected value of that type;
anything else, including a name found in the original complaint, counts against it.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from triage_copilot.evals import config as C
from triage_copilot.privacy import independent, synthetic
from triage_copilot.privacy.entities import ENTITIES
from triage_copilot.privacy.mask import Masker, detect_language
from triage_copilot.privacy.report import SPLITS

RESULT = C.RESULTS / "pii_masking.json"
SETS = {"en": "gold_candidates.jsonl", "es": "gold_es.jsonl"}


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _covered(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    reach = start
    for s, e in sorted(spans):
        if s <= reach:
            reach = max(reach, e)
    return reach >= end


def _blank() -> dict:
    return {e: {"injected": 0, "found": 0, "predicted": 0, "correct": 0} for e in ENTITIES}


def _tally(stats: dict, gold_spans: list[tuple[str, int, int]], masked) -> None:
    for entity in ENTITIES:
        gold = [(s, e) for kind, s, e in gold_spans if kind == entity]
        found = [(s, e) for kind, s, e in masked.spans if kind == entity]
        cell = stats[entity]
        cell["injected"] += len(gold)
        cell["found"] += sum(_covered(s, e, found) for s, e in gold)
        cell["predicted"] += len(found)
        cell["correct"] += sum(any(s < ge and gs < e for gs, ge in gold) for s, e in found)


def run(masker: Masker, seed: int = synthetic.SEED, limit: int | None = None) -> dict:
    stats = {lang: _blank() for lang in SETS}
    wrong_language = 0
    for lang, name in SETS.items():
        rows = _read(C.DATA / name)[:limit]
        for row in rows:
            rng = random.Random(f"{seed}:{lang}:{row['id']}")
            text, injected = synthetic.inject(row["narrative"], lang, rng)
            wrong_language += detect_language(text) != lang
            _tally(stats[lang], [(g.entity, g.start, g.end) for g in injected], masker.mask(text))
    return {
        "seed": seed,
        "complaints": {lang: len(_read(C.DATA / name)[:limit]) for lang, name in SETS.items()},
        "per_complaint": synthetic.PER_COMPLAINT,
        "language_detected_wrong": wrong_language,
        "models": ["en_core_web_sm", "es_core_news_sm"],
        "stats": stats,
    }


def run_independent(masker: Masker, limit: int | None = None) -> dict:
    """Measure on the pinned independent set; `limit` takes the first N documents per language."""
    stats = {split: {lang: _blank() for lang in independent.LANGUAGES} for split in SPLITS}
    wrong_language = 0
    taken = dict.fromkeys(independent.LANGUAGES, 0)
    for row in independent.load():
        if limit is not None and taken[row["language"]] >= limit:
            continue
        taken[row["language"]] += 1
        masked = masker.mask(row["text"])
        wrong_language += masked.language != row["language"]
        gold = [(g["entity"], g["start"], g["end"]) for g in row["spans"]]
        _tally(stats[row["split"]][row["language"]], gold, masked)
    return {
        "dataset": independent.DATASET,
        "license": independent.LICENSE,
        "documents": taken,
        "language_detected_wrong": wrong_language,
        "stats": stats,
    }


def measure(masker: Masker, seed: int = synthetic.SEED, limit: int | None = None) -> dict:
    return {"smoke": run(masker, seed, limit), "independent": run_independent(masker, limit)}


def save(result: dict) -> None:
    RESULT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def load() -> dict:
    return json.loads(RESULT.read_text(encoding="utf-8"))
