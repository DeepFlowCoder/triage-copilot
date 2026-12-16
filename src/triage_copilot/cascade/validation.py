"""The validation complaints the best small LLM answers so the threshold is picked without test.

Evals only score complaints drawn from the test split, so choosing the threshold with them would
leak test. A uniform sample of the part 1 validation split is committed instead (PII-screened
like the bank), and the model is calibrated on the rest of validation.
"""

from __future__ import annotations

import random
from pathlib import Path

from triage_copilot.data.build import eligible, read_jsonl, write_jsonl
from triage_copilot.data.dedupe import JACCARD_MIN, jaccard, shingles
from triage_copilot.evals.config import DATA, ROOT
from triage_copilot.evals.sets import Item

PROCESSED_VALIDATION = ROOT / "data" / "processed" / "validation.jsonl"
SAMPLE_PATH = DATA / "validation_sample.jsonl"
SAMPLE_DRAWN = 1_000
SAMPLE_SEED = 20260816


def drop_near_copies(records: list[dict]) -> list[dict]:
    """Keep the oldest of any group of near copies, checked exactly pair by pair.

    Part 1's MinHash pass can miss a pair above the Jaccard cut, and one such pair turned up in
    the first uniform draw, so the sample is checked again here.
    """
    kept: list[tuple[dict, frozenset]] = []
    for r in sorted(records, key=lambda r: (r["date_received"], r["id"])):
        s = shingles(r["narrative"])
        if all(jaccard(s, other) < JACCARD_MIN for _, other in kept):
            kept.append((r, s))
    return sorted((r for r, _ in kept), key=lambda r: r["id"])


def draw(validation: list[dict], size: int = SAMPLE_DRAWN, seed: int = SAMPLE_SEED) -> list[dict]:
    """A uniform draw of eligible validation complaints, minus near copies inside the draw."""
    pool = sorted((r for r in validation if eligible(r)), key=lambda r: r["id"])
    return drop_near_copies(random.Random(seed).sample(pool, size))


def split_calibration(validation: list[dict], sample: list[dict]) -> list[dict]:
    """Validation minus the sampled complaints: the threshold never sees what calibrated."""
    taken = {r["id"] for r in sample}
    return [r for r in validation if r["id"] not in taken]


def write_sample(path: Path = SAMPLE_PATH, source: Path = PROCESSED_VALIDATION) -> str:
    return write_jsonl(path, draw(read_jsonl(source)))


def load_sample(path: Path = SAMPLE_PATH) -> list[dict]:
    return read_jsonl(path)


def items(records: list[dict]) -> list[Item]:
    return [Item(r["id"], r["narrative"], r["label"], "validation") for r in records]
