"""Measure the optional GLiNER recognizer beside the rules, as a row apart from the default masking.

Three things, each on the whole stack (rules, spaCy and GLiNER with its span filter):
- Recall and precision on the heldout half of the independent set, the one read-once half
  (`independent.py` protocol); the `dev` half is never run here.
- The share of characters masked in the real gold complaints, which are already redacted by the
  CFPB: a high share there means false positives, since those texts hold almost no personal data.
- Time per complaint on 1 and 4 CPU threads and the process's peak memory.

Counts, medians and a peak only are kept (`results/pii_masking_gliner.json`).
"""

from __future__ import annotations

import json
import resource
import statistics
import time

from triage_copilot.evals import config as C
from triage_copilot.privacy import evaluate, gliner, independent
from triage_copilot.privacy.entities import ENTITIES
from triage_copilot.privacy.mask import SPACY_MODELS, Masker

RESULT = C.RESULTS / "pii_masking_gliner.json"
START, END = "<!-- pii-gliner:start -->", "<!-- pii-gliner:end -->"
TIMED_COMPLAINTS = 60
THREADS = (1, 4)


def _union_chars(spans) -> int:
    covered, reach = 0, -1
    for _, start, end in sorted(spans, key=lambda s: s[1:]):
        start = max(start, reach)
        if end > start:
            covered += end - start
            reach = end
    return covered


def heldout(masker: Masker) -> dict:
    stats = {lang: evaluate._blank() for lang in independent.LANGUAGES}
    for row in independent.load():
        if row["split"] != "heldout":
            continue
        gold = [(g["entity"], g["start"], g["end"]) for g in row["spans"]]
        evaluate._tally(stats[row["language"]], gold, masker.mask(row["text"]))
    return stats


def real_complaints(masker: Masker) -> dict:
    out = {}
    for lang, name in evaluate.SETS.items():
        rows = evaluate._read(C.DATA / name)
        total = masked = with_any = 0
        for row in rows:
            text = row["narrative"]
            spans = masker.mask(text, lang).spans
            total += len(text)
            masked += _union_chars(spans)
            with_any += bool(spans)
        out[lang] = {
            "complaints": len(rows),
            "complaints_with_any": with_any,
            "masked_char_pct": round(masked / total * 100, 2),
        }
    return out


def timing(masker: Masker) -> dict:
    import torch

    rows = evaluate._read(C.DATA / evaluate.SETS["en"])[:TIMED_COMPLAINTS]
    out = {}
    for threads in THREADS:
        torch.set_num_threads(threads)
        seconds = []
        for row in rows:
            start = time.perf_counter()
            masker.mask(row["narrative"], "en")
            seconds.append(time.perf_counter() - start)
        seconds.sort()
        out[f"threads_{threads}"] = {
            "median_s": round(statistics.median(seconds), 2),
            "p90_s": round(seconds[int(len(seconds) * 0.9)], 2),
        }
    return {"complaints": len(rows), **out}


def measure() -> dict:
    masker = Masker(gliner=True)
    masker.mask("warm up", "en")  # loads the weights; their download is not a per-complaint cost
    result = {
        "spacy_models": list(SPACY_MODELS.values()),
        "model": gliner.MODEL,
        "revision": gliner.REVISION,
        "threshold": gliner.THRESHOLD,
        "dataset": independent.DATASET,
        "heldout": heldout(masker),
        "real": real_complaints(masker),
        "timing": timing(masker),
    }
    # ru_maxrss is KiB on Linux; the process held the rules, spaCy and the weights.
    result["peak_memory_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    return result


def save(result: dict) -> None:
    RESULT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def load() -> dict:
    return json.loads(RESULT.read_text(encoding="utf-8"))


def _row(result: dict, entity=None) -> tuple[int, str, str]:
    cells = [
        c for lang in result["heldout"].values() for e, c in lang.items() if entity in (None, e)
    ]
    t = {k: sum(c[k] for c in cells) for k in ("injected", "found", "predicted", "correct")}
    pct = lambda a, b: f"{a / b * 100:.1f}" if b else "n/a"  # noqa: E731
    return t["injected"], pct(t["found"], t["injected"]), pct(t["correct"], t["predicted"])


def block(saved: dict, default: dict) -> str:
    """The published row, beside the default masking's heldout numbers (`default` is
    `results/pii_masking.json`)."""
    from triage_copilot.privacy.report import headline

    base = headline(default)["independent"]
    n, recall, precision = _row(saved)
    real, t = saved["real"], saved["timing"]
    per_type = "\n".join(
        f"| {e} | {_row(saved, e)[0]} | {_row(saved, e)[1]} | {_row(saved, e)[2]} |"
        for e in ENTITIES
    )
    return (
        f"**Optional GLiNER, heldout half:** recall {recall} %, precision {precision} % over "
        f"{n} values, against {base['recall']} % and {base['precision']} % for the default "
        f"masking. `{saved['model']}` (Apache-2.0) at revision `{saved['revision'][:7]}`, "
        f"threshold {saved['threshold']}, after the span filter, beside the rules and the spaCy "
        f"models {' and '.join(saved['spacy_models'])}.\n\n"
        "| Entity | Values | Recall % | Precision % |\n|---|---:|---:|---:|\n"
        f"{per_type}\n\n"
        f"**On the real gold complaints** (already redacted by the CFPB, so what it masks is "
        f"almost all false positive): {real['en']['masked_char_pct']} % of English and "
        f"{real['es']['masked_char_pct']} % of Spanish characters masked, "
        f"{real['en']['complaints_with_any']} of {real['en']['complaints']} English complaints "
        f"touched.\n\n"
        f"**Cost:** median {t['threads_1']['median_s']} s per complaint on 1 CPU thread "
        f"(90th percentile {t['threads_1']['p90_s']} s) and {t['threads_4']['median_s']} s on 4 "
        f"({t['complaints']} English complaints); peak memory {saved['peak_memory_mb']:,} MB.\n"
    )


def with_block(doc: str, saved: dict, default: dict) -> str:
    head, rest = doc.split(START, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{START}\n{block(saved, default)}{END}{tail}"
