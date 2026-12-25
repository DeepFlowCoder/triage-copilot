"""Tables and published numbers from the saved masking measurement (`results/pii_masking.json`).

Kept apart from `evaluate.py` so the presentation can read the numbers without loading Presidio
and spaCy.
"""

from __future__ import annotations

from triage_copilot.privacy import independent
from triage_copilot.privacy.entities import ENTITIES

START, END = "<!-- pii:start -->", "<!-- pii:end -->"
SPLITS = ("dev", "heldout")


def _pct(k: int, n: int) -> str:
    return f"{k / n * 100:.1f}" if n else "n/a"


def _sum(cells: list[dict]) -> dict:
    return {k: sum(c[k] for c in cells) for k in ("injected", "found", "predicted", "correct")}


def _by_language(result: dict, kind: str) -> dict[str, dict[str, dict]]:
    """Counts as {language: {entity: cell}}; the independent set adds its two splits."""
    stats = result["stats"]
    if kind == "smoke":
        return stats
    return {
        lang: {e: _sum([stats[sp][lang][e] for sp in SPLITS]) for e in ENTITIES}
        for lang in independent.LANGUAGES
    }


def headline(saved: dict) -> dict[str, dict[str, str]]:
    """The two published numbers per set: recall and precision over every value of every type
    and both languages."""
    out = {}
    for kind in ("smoke", "independent"):
        cells = [c for rows in _by_language(saved[kind], kind).values() for c in rows.values()]
        t = _sum(cells)
        out[kind] = {
            "recall": _pct(t["found"], t["injected"]),
            "precision": _pct(t["correct"], t["predicted"]),
            "values": f"{t['injected']:,}",
        }
    return out


def table(saved: dict, kind: str) -> str:
    lines = [
        "| Entity | Language | Values | Recall % | Precision % |",
        "|---|---|---:|---:|---:|",
    ]
    rows = _by_language(saved[kind], kind)
    for entity in ENTITIES:
        for lang in rows:
            c = rows[lang][entity]
            lines.append(
                f"| {entity} | {lang} | {c['injected']} | {_pct(c['found'], c['injected'])} "
                f"| {_pct(c['correct'], c['predicted'])} |"
            )
    return "\n".join(lines) + "\n"


def block(saved: dict) -> str:
    smoke, real = saved["smoke"], saved["independent"]
    n, h = smoke["complaints"], headline(saved)
    docs = real["documents"]
    return (
        f"**Independent set, the number to quote:** recall {h['independent']['recall']} %, "
        f"precision {h['independent']['precision']} %, over {h['independent']['values']} "
        f"annotated values in {docs['en']} English and {docs['es']} Spanish documents "
        f"(`{real['dataset']}`, {real['license']}, pinned in `data/MANIFEST.json`).\n\n"
        f"{table(saved, 'independent')}\n"
        f"**Synthetic smoke test:** recall {h['smoke']['recall']} %, precision "
        f"{h['smoke']['precision']} %. Each of the {n['en']} gold complaints and their "
        f"{n['es']} Spanish mirror gets {smoke['per_complaint']} fake values of different types "
        f"(seed {smoke['seed']}), generated on every run and never committed, from sentences "
        "with the shapes the rules look for. It shows the rules still work on what they were "
        "written for, not how they do on text they were not written for.\n\n"
        f"{table(saved, 'smoke')}"
    )


def with_block(readme: str, saved: dict) -> str:
    head, rest = readme.split(START, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{START}\n{block(saved)}{END}{tail}"
