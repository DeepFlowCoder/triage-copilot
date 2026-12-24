"""The precomputed examples: real complaints, the cascade's answer and the agent's cited reply.

Everything here is read from committed files (the agent's recorded drafts and the cascade model),
so rebuilding it needs no key and gives the same file.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from triage_copilot.agent.index import Index, load_index
from triage_copilot.cascade import llm as cascade_llm
from triage_copilot.cascade import model as M
from triage_copilot.cascade.router import Router, chosen_threshold
from triage_copilot.evals import config as EC
from triage_copilot.evals.budget import Budget
from triage_copilot.evals.cache import Cache

EXAMPLES_JSONL = EC.DATA / "demo_examples.jsonl"
DRAFT_MODEL = "gpt-6-luna"  # the draft model whose drafts the judge found faithful most often
ENGLISH, SPANISH = 10, 4


def _faithful(row: dict) -> bool:
    v = row.get("verdict")
    return bool(v) and bool(v["supported"]) and all(v["supported"])


def _spread_by_label(rows: list[dict], n: int) -> list[dict]:
    """`n` rows taking one per CFPB label in turn, so the picker shows several problem types."""
    by_label: dict[str, list[dict]] = defaultdict(list)
    for r in sorted(rows, key=lambda r: r["id"]):
        by_label[r["true_label"]].append(r)
    out: list[dict] = []
    while len(out) < n and any(by_label.values()):
        for label in sorted(by_label):
            if by_label[label] and len(out) < n:
                out.append(by_label[label].pop(0))
    return out


def build(index: Index | None = None) -> list[dict]:
    # Only the offline build needs the pipeline, which imports google.adk and litellm; the app
    # imports this module for the examples file and must start without them.
    from triage_copilot.agent import pipeline as PL

    index = index or load_index()
    registry = EC.load_registry()
    gold = {
        r["id"]: r
        for r in map(
            json.loads, (EC.DATA / "gold_candidates.jsonl").read_text("utf-8").splitlines()
        )
    }
    cache = Cache(EC.CACHE_DIR)
    summary = json.loads(EC.SUMMARY_JSON.read_text(encoding="utf-8"))
    router = Router(
        M.load(),
        chosen_threshold(),
        cascade_llm.best_small_llm(summary, registry),
        PL.triage_runner(cache, Budget(registry, cache), None),
    )
    texts = {r["id"]: r["text"] for r in PL.load_set()}
    candidates = []
    for line in PL.DRAFTS_JSONL.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["model"] != DRAFT_MODEL or not row.get("draft") or not _faithful(row):
            continue
        routed = router.route(texts[row["id"]])
        draft = row["draft"]
        cited = [i for c in draft["claims"] for i in c["cites"] if i in index]
        candidates.append(
            {
                "id": row["id"],
                "language": row["language"],
                "complaint": texts[row["id"]],
                "true_label": gold[row["id"]]["label"],
                "cascade": {
                    "label": routed.label,
                    "source": routed.source,
                    "confidence": round(routed.confidence, 4),
                },
                "reply": {
                    "greeting": draft["greeting"],
                    "claims": draft["claims"],
                    "closing": draft["closing"],
                },
                "sources": {
                    i: {"title": index.by_id[i].title, "excerpt": index.by_id[i].text[:400]}
                    for i in dict.fromkeys(cited)
                },
                "draft_model": DRAFT_MODEL,
                "judge": row["judge"],
            }
        )
    english = _spread_by_label([c for c in candidates if c["language"] == "en"], ENGLISH)
    spanish = _spread_by_label([c for c in candidates if c["language"] == "es"], SPANISH)
    return sorted(english + spanish, key=lambda c: c["id"])


def write(path: Path = EXAMPLES_JSONL, rows: list[dict] | None = None) -> int:
    rows = rows if rows is not None else build()
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    return len(rows)


def load(path: Path = EXAMPLES_JSONL) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x]


def reply_text(example: dict) -> str:
    r = example["reply"]
    body = " ".join(f"{c['text']} [{', '.join(c['cites'])}]" for c in r["claims"])
    return "\n\n".join(p for p in (r["greeting"], body, r["closing"]) if p)
