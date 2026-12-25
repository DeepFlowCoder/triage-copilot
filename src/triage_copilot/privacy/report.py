"""Tables and published numbers from the saved masking measurement (`results/pii_masking.json`).

Kept apart from `evaluate.py` so the presentation can read the numbers without loading Presidio
and spaCy.
"""

from __future__ import annotations

from triage_copilot.privacy.entities import ENTITIES

START, END = "<!-- pii:start -->", "<!-- pii:end -->"
SPLITS = ("dev", "heldout")


def _pct(k: int, n: int) -> str:
    return f"{k / n * 100:.1f}" if n else "n/a"


def _sum(cells: list[dict]) -> dict:
    return {k: sum(c[k] for c in cells) for k in ("injected", "found", "predicted", "correct")}


def _by_language(result: dict, kind: str, split: str = "heldout") -> dict[str, dict[str, dict]]:
    """Counts as {language: {entity: cell}}. The independent set is read on one split: `heldout`
    is the number to quote because the rules were written from `dev`."""
    if kind == "smoke":
        return result["stats"]
    return result["stats"][split]


def headline(saved: dict) -> dict[str, dict[str, str]]:
    """The two published numbers per set: recall and precision over every value of every type
    and both languages. The independent set is its heldout half; `independent_dev` is the half
    the rules were written from, kept only to show how far apart the two are."""
    out = {}
    for kind, name, split in (
        ("smoke", "smoke", "heldout"),
        ("independent", "independent", "heldout"),
        ("independent", "independent_dev", "dev"),
    ):
        cells = [
            c for rows in _by_language(saved[kind], kind, split).values() for c in rows.values()
        ]
        t = _sum(cells)
        out[name] = {
            "recall": _pct(t["found"], t["injected"]),
            "precision": _pct(t["correct"], t["predicted"]),
            "values": f"{t['injected']:,}",
        }
    return out


def table(saved: dict, kind: str) -> str:
    """Per type and language; the independent set shows its heldout half."""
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
        f"**Independent set, heldout half, the number to quote:** recall "
        f"{h['independent']['recall']} %, precision {h['independent']['precision']} %, over "
        f"{h['independent']['values']} annotated values in half of its {docs['en']} English and "
        f"{docs['es']} Spanish documents (`{real['dataset']}`, {real['license']}, pinned in "
        f"`data/MANIFEST.json`). The other half, `dev`, is what the rules were written from, so "
        f"its recall of {h['independent_dev']['recall']} % and precision of "
        f"{h['independent_dev']['precision']} % are not quoted.\n\n"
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
