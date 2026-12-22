"""Recall and precision of the masking, per entity type, on the gold complaints and their mirror.

Fake personal data is injected from a fixed seed every time the evaluation runs and is never
written to disk. Only the counts are kept (`results/pii_masking.json`).

Recall: the share of injected values whose whole span is covered by spans of the same type.
Precision: the share of predicted spans of a type that overlap an injected value of that type;
anything else, including a name found in the original complaint, counts against it.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from triage_copilot.evals import config as C
from triage_copilot.privacy import synthetic
from triage_copilot.privacy.mask import ENTITIES, Masker, detect_language

RESULT = C.RESULTS / "pii_masking.json"
SETS = {"en": "gold_candidates.jsonl", "es": "gold_es.jsonl"}
START, END = "<!-- pii:start -->", "<!-- pii:end -->"


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _covered(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    reach = start
    for s, e in sorted(spans):
        if s <= reach:
            reach = max(reach, e)
    return reach >= end


def run(masker: Masker, seed: int = synthetic.SEED, limit: int | None = None) -> dict:
    stats = {
        lang: {e: {"injected": 0, "found": 0, "predicted": 0, "correct": 0} for e in ENTITIES}
        for lang in SETS
    }
    wrong_language = 0
    for lang, name in SETS.items():
        rows = _read(C.DATA / name)[:limit]
        for row in rows:
            rng = random.Random(f"{seed}:{lang}:{row['id']}")
            text, injected = synthetic.inject(row["narrative"], lang, rng)
            wrong_language += detect_language(text) != lang
            masked = masker.mask(text)
            for entity in ENTITIES:
                gold = [(g.start, g.end) for g in injected if g.entity == entity]
                found = [(s, e) for kind, s, e in masked.spans if kind == entity]
                cell = stats[lang][entity]
                cell["injected"] += len(gold)
                cell["found"] += sum(_covered(s, e, found) for s, e in gold)
                cell["predicted"] += len(found)
                cell["correct"] += sum(any(s < ge and gs < e for gs, ge in gold) for s, e in found)
    return {
        "seed": seed,
        "complaints": {lang: len(_read(C.DATA / name)[:limit]) for lang, name in SETS.items()},
        "per_complaint": synthetic.PER_COMPLAINT,
        "language_detected_wrong": wrong_language,
        "models": ["en_core_web_sm", "es_core_news_sm"],
        "stats": stats,
    }


def _pct(k: int, n: int) -> str:
    return f"{k / n * 100:.1f}" if n else "n/a"


def table(result: dict) -> str:
    lines = [
        "| Entity | Language | Injected | Recall % | Precision % |",
        "|---|---|---:|---:|---:|",
    ]
    for entity in ENTITIES:
        for lang in SETS:
            c = result["stats"][lang][entity]
            lines.append(
                f"| {entity} | {lang} | {c['injected']} | {_pct(c['found'], c['injected'])} "
                f"| {_pct(c['correct'], c['predicted'])} |"
            )
    return "\n".join(lines) + "\n"


def block(result: dict) -> str:
    n = result["complaints"]
    return (
        f"Each of the {n['en']} gold complaints and their {n['es']} Spanish mirror gets "
        f"{result['per_complaint']} fake values of different types (seed {result['seed']}), "
        "generated on every run and never committed.\n\n" + table(result)
    )


def with_block(readme: str, result: dict) -> str:
    head, rest = readme.split(START, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{START}\n{block(result)}{END}{tail}"


def save(result: dict) -> None:
    RESULT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def load() -> dict:
    return json.loads(RESULT.read_text(encoding="utf-8"))
