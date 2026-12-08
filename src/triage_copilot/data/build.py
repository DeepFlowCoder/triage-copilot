"""Build the date splits and the small committed evaluation sets from the CFPB archive.

The archive is fixed (the CFPB stopped publishing narratives on 2026-08-14), so every step
is deterministic: same exports in, same bytes out. `MANIFEST.json` records the result.
"""

import csv
import hashlib
import io
import json
import random
import tomllib
import zipfile
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

from triage_copilot.data.pii import find_pii

PRODUCT = "Money transfer, virtual currency, or money service"
FALLBACK_PRODUCT = "Prepaid card"
MIN_CORPUS = 20_000
START, END = "2021-01-01", "2026-08-14"
SPLIT_YEARS = {"train": (2021, 2024), "validation": (2025, 2025), "test": (2026, 2026)}
RARE_SHARE = 0.01
BANK_SIZE, GOLD_SIZE = 2_000, 200
# Sampled sets feed LLM prompts budgeted at ~1,500 input tokens, and very short narratives
# carry no signal beyond the redaction marks.
MIN_CHARS, MAX_CHARS = 100, 3_000
SEED = 20260814

csv.field_size_limit(10**9)


def split_of(date_received: str) -> str | None:
    if not START <= date_received <= END:
        return None
    year = int(date_received[:4])
    for name, (lo, hi) in SPLIT_YEARS.items():
        if lo <= year <= hi:
            return name
    return None


def iter_export_rows(zip_paths: Iterable[Path]) -> Iterator[dict[str, str]]:
    for path in zip_paths:
        with zipfile.ZipFile(path) as zf:
            with zf.open(zf.namelist()[0]) as raw:
                yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", newline=""))


def select_complaints(rows: Iterable[dict[str, str]], products: set[str]) -> list[dict]:
    """Keep in-window complaints of the chosen products that have a narrative, by ID."""
    seen: dict[int, dict] = {}
    for row in rows:
        narrative = row["Consumer complaint narrative"].strip()
        if row["Product"] not in products or not narrative:
            continue
        date = row["Date received"]
        if split_of(date) is None:
            continue
        cid = int(row["Complaint ID"])
        seen[cid] = {
            "id": cid,
            "date_received": date,
            "product": row["Product"],
            "sub_product": row["Sub-product"],
            "issue": row["Issue"],
            "narrative": narrative,
        }
    return [seen[k] for k in sorted(seen)]


def choose_products(rows_factory) -> tuple[set[str], list[dict]]:
    """Add the fallback product when the main one has too few narratives to split."""
    complaints = select_complaints(rows_factory(), {PRODUCT, FALLBACK_PRODUCT})
    main = [c for c in complaints if c["product"] == PRODUCT]
    if len(main) >= MIN_CORPUS:
        return {PRODUCT}, main
    return {PRODUCT, FALLBACK_PRODUCT}, complaints


def label_map(train: list[dict]) -> dict[str, str]:
    """Issues under 1% of the training split become "Other"; shares never use later data."""
    counts = Counter(c["issue"] for c in train)
    total = sum(counts.values())
    return {i: (i if n / total >= RARE_SHARE else "Other") for i, n in sorted(counts.items())}


def apply_labels(complaints: list[dict], mapping: dict[str, str]) -> None:
    for c in complaints:
        c["label"] = mapping.get(c["issue"], "Other")


def _rank(cid: int) -> str:
    return hashlib.sha256(f"{SEED}:{cid}".encode()).hexdigest()


def stratified_sample(pool: list[dict], size: int) -> list[dict]:
    """Proportional allocation per label (largest remainder), then a seeded pick inside each."""
    by_label: dict[str, list[dict]] = {}
    for c in pool:
        by_label.setdefault(c["label"], []).append(c)
    quotas = {k: size * len(v) / len(pool) for k, v in by_label.items()}
    alloc = {k: int(q) for k, q in quotas.items()}
    leftover = size - sum(alloc.values())
    for k in sorted(quotas, key=lambda k: (-(quotas[k] - alloc[k]), k))[:leftover]:
        alloc[k] += 1
    picked = []
    for k, items in sorted(by_label.items()):
        items.sort(key=lambda c: _rank(c["id"]))
        picked.extend(items[: alloc[k]])
    random.Random(SEED).shuffle(picked)
    return sorted(picked, key=lambda c: c["id"])


def eligible(c: dict) -> bool:
    return MIN_CHARS <= len(c["narrative"]) <= MAX_CHARS and not find_pii(c["narrative"])


def write_jsonl(path: Path, records: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    path.write_text(body, encoding="utf-8")
    return hashlib.sha256(body.encode()).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def load_sources(config: Path) -> list[dict]:
    return tomllib.loads(config.read_text())["export"]


def build(zip_paths: list[Path], root: Path, sources: list[dict]) -> dict:
    """Write splits and committed sets under `root`; return the manifest."""
    products, complaints = choose_products(lambda: iter_export_rows(zip_paths))
    by_split: dict[str, list[dict]] = {name: [] for name in SPLIT_YEARS}
    for c in complaints:
        by_split[split_of(c["date_received"])].append(c)
    mapping = label_map(by_split["train"])
    apply_labels(complaints, mapping)

    pool = [c for c in by_split["test"] if eligible(c)]
    bank = stratified_sample(pool, BANK_SIZE)
    bank_ids = {c["id"] for c in bank}
    gold = stratified_sample([c for c in pool if c["id"] not in bank_ids], GOLD_SIZE)

    split_hashes = {
        n: write_jsonl(root / "data/processed" / f"{n}.jsonl", r) for n, r in by_split.items()
    }
    committed = {
        "data/bank.jsonl": write_jsonl(root / "data/bank.jsonl", bank),
        "data/gold_candidates.jsonl": write_jsonl(root / "data/gold_candidates.jsonl", gold),
    }
    (root / "data/labels.json").write_text(
        json.dumps(mapping, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    committed["data/labels.json"] = hashlib.sha256(
        (root / "data/labels.json").read_bytes()
    ).hexdigest()

    def label_counts(rs: list[dict]) -> dict[str, int]:
        return dict(sorted(Counter(r["label"] for r in rs).items(), key=lambda kv: (-kv[1], kv[0])))

    return {
        "source": {
            "archive": "CFPB Consumer Complaint Database Narratives Archive",
            "exports": {s["name"]: s["sha256"] for s in sources},
        },
        "parameters": {
            "products": sorted(products),
            "window": [START, END],
            "split_years": {k: list(v) for k, v in SPLIT_YEARS.items()},
            "rare_label_share": RARE_SHARE,
            "narrative_chars": [MIN_CHARS, MAX_CHARS],
            "seed": SEED,
        },
        "splits": {
            n: {"count": len(r), "sha256": split_hashes[n], "labels": label_counts(r)}
            for n, r in by_split.items()
        },
        "sampled": {
            "bank": {"count": len(bank), "labels": label_counts(bank)},
            "gold_candidates": {"count": len(gold), "labels": label_counts(gold)},
            "test_pool_after_filters": len(pool),
        },
        "committed_files": committed,
    }
