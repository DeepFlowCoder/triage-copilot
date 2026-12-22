"""The draft-and-judge run over the 100 gold complaints, its metrics and its committed outputs."""

from __future__ import annotations

import hashlib
import json
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from triage_copilot.agent import citations as K
from triage_copilot.agent import judge as J
from triage_copilot.agent.drafter import Drafter, DraftResult, triage_runner
from triage_copilot.agent.embed import QUERY_CACHE, QueryEmbedder
from triage_copilot.agent.index import Index, load_index
from triage_copilot.evals import config as EC
from triage_copilot.evals.budget import Budget, BudgetExceeded
from triage_copilot.evals.cache import Cache, CacheMiss
from triage_copilot.evals.providers import litellm_provider
from triage_copilot.evals.runner import Runner

AGENT_DIR = EC.RESULTS / "agent"
AGENT_CACHE_DIR = AGENT_DIR / "cache"
DRAFTS_JSONL = AGENT_DIR / "drafts.jsonl"
SUMMARY_JSON = AGENT_DIR / "summary.json"
TABLE_MD = AGENT_DIR / "table.md"
SPEND_CSV = AGENT_DIR / "spend.csv"
RATINGS_JSONL = EC.DATA / "judge_ratings.jsonl"
SET_JSONL = EC.DATA / "agent_set.jsonl"
DRAFT_MODELS = ("claude-haiku-5-5", "gpt-6-luna", "gemini-3.1-flash-lite")
SET_SIZE = 100
SPANISH_SHARE = 30
REVIEW_SIZE = 30


def _rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x]


def build_set() -> list[dict]:
    """100 gold complaints: 70 in English and 30 as their Spanish mirror, different complaints.

    The 98 candidates where the three strong models agreed with the CFPB label come first; the
    two lowest-id flagged candidates fill the set. Drafting never reads the label, so a later
    review of the flagged ones does not change what a draft is asked.
    """
    flagged = {r["id"] for r in _rows(EC.RESULTS / "gold_flags.jsonl")}
    english = {r["id"]: r for r in _rows(EC.DATA / "gold_candidates.jsonl")}
    spanish = {r["id"]: r for r in _rows(EC.DATA / "gold_es.jsonl")}
    ids = sorted(i for i in english if i not in flagged)
    ids += sorted(i for i in english if i in flagged)[: SET_SIZE - len(ids)]
    ids.sort(key=lambda i: hashlib.sha256(str(i).encode()).hexdigest())
    out = []
    for n, i in enumerate(ids[:SET_SIZE]):
        es = n < SPANISH_SHARE
        src = spanish[i] if es else english[i]
        out.append({"id": i, "language": "es" if es else "en", "text": src["narrative"]})
    return sorted(out, key=lambda r: r["id"])


def load_set() -> list[dict]:
    return _rows(SET_JSONL)


class _Union:
    """Entries of several caches, so one budget sees every call any run made."""

    def __init__(self, *caches: Cache):
        self.caches = caches

    def entries(self, model: str | None = None):
        return [e for c in self.caches for e in c.entries(model)]


@dataclass
class Context:
    registry: EC.Registry
    index: Index
    embed: QueryEmbedder
    eval_cache: Cache
    agent_cache: Cache
    budget: Budget
    offline: bool

    def triage(self) -> Runner:
        provider = None if self.offline else litellm_provider
        return triage_runner(self.eval_cache, self.budget, provider)

    def judge_runner(self) -> Runner:
        provider = None if self.offline else litellm_provider
        return triage_runner(self.agent_cache, self.budget, provider)

    def drafter(self, name: str) -> Drafter:
        return Drafter(
            self.registry.models[name],
            self.index,
            self.embed,
            self.agent_cache,
            self.triage(),
            self.budget,
            self.offline,
        )


def make_context(
    offline: bool,
    eval_cache_dir: Path = EC.CACHE_DIR,
    agent_cache_dir: Path = AGENT_CACHE_DIR,
    query_cache: Path = QUERY_CACHE,
) -> Context:
    """Committed caches by default; the MCP server passes folders of its own so it writes none."""
    registry = EC.load_registry()
    eval_cache, agent_cache = Cache(eval_cache_dir), Cache(agent_cache_dir)
    budget = Budget(registry, _Union(eval_cache, agent_cache))  # type: ignore[arg-type]
    return Context(
        registry,
        load_index(),
        QueryEmbedder(query_cache, online=not offline),
        eval_cache,
        agent_cache,
        budget,
        offline,
    )


def draft_one(ctx: Context, model: str, item: dict) -> dict:
    res: DraftResult = ctx.drafter(model).draft(item["text"])
    row = {
        "id": item["id"],
        "language": item["language"],
        "model": model,
        "attempts": res.attempts,
        "delivered": res.delivered,
        "first_try_errors": res.first_check.errors,
        "first_try_cites_total": res.first_check.cites_total,
        "first_try_cites_valid": res.first_check.cites_valid,
        "errors": res.check.errors,
        "cites_total": res.check.cites_total,
        "cites_valid": res.check.cites_valid,
        "retrieved": res.retrieved,
        "raw": res.raw,
    }
    if res.delivered and res.check.draft:
        draft = res.check.draft
        row["draft"] = {
            "language": draft.language,
            "greeting": draft.greeting,
            "claims": [{"text": c.text, "cites": list(c.cites)} for c in draft.claims],
            "closing": draft.closing,
        }
    return row


def _verdict_json(verdict: J.Verdict | None) -> dict | None:
    if verdict is None:
        return None
    return {"supported": list(verdict.supported), "notes": list(verdict.notes)}


def judge_one(ctx: Context, row: dict, text: str) -> dict:
    if "draft" not in row:
        return row
    d = row["draft"]
    draft = K.Draft(
        d["language"],
        d["greeting"],
        tuple(K.Claim(c["text"], tuple(c["cites"])) for c in d["claims"]),
        d["closing"],
    )
    judge_model = J.judge_for(ctx.registry.models[row["model"]], ctx.registry)
    verdict = J.judge(ctx.judge_runner(), judge_model, text, draft, ctx.index)
    row["judge"] = judge_model.name
    row["verdict"] = _verdict_json(verdict)
    cross = J.cross_judge_for(ctx.registry.models[row["model"]], ctx.registry)
    if cross is not None:
        row["cross_judge"] = cross.name
        row["cross_verdict"] = _verdict_json(
            J.judge(ctx.judge_runner(), cross, text, draft, ctx.index)
        )
    return row


def _crashed(model: str, item: dict, error: Exception) -> dict:
    return {
        "id": item["id"],
        "language": item["language"],
        "model": model,
        "attempts": 0,
        "delivered": False,
        "first_try_errors": [f"run failed: {type(error).__name__}"],
        "first_try_cites_total": 0,
        "first_try_cites_valid": 0,
        "errors": [f"run failed: {type(error).__name__}: {str(error)[:200]}"],
        "cites_total": 0,
        "cites_valid": 0,
        "retrieved": [],
        "raw": "",
    }


def run_all(ctx: Context, models, items: list[dict], workers: int = 4) -> list[dict]:
    texts = {i["id"]: i["text"] for i in items}
    lock = threading.Lock()
    done = [0]
    jobs = [(m, it) for m in models for it in items]

    def one(job):
        model, item = job
        try:
            row = judge_one(ctx, draft_one(ctx, model, item), texts[item["id"]])
        except (CacheMiss, BudgetExceeded):
            raise
        except Exception as e:
            # A provider failure leaves one undelivered draft; answered calls are cached, so a
            # rerun resumes it.
            row = _crashed(model, item, e)
        with lock:
            done[0] += 1
            if done[0] % 10 == 0:
                print(f"{done[0]}/{len(jobs)}", flush=True)
        return row

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one, jobs))


def _is_faithful(v: dict | None) -> bool | None:
    return None if v is None else bool(v["supported"]) and all(v["supported"])


def faithful(row: dict) -> bool | None:
    return _is_faithful(row.get("verdict"))


def cross_faithful(row: dict) -> bool | None:
    return _is_faithful(row.get("cross_verdict"))


def agreement_stats(first: list[bool], second: list[bool]) -> dict:
    """Agreement and Cohen's kappa between two raters' calls on the same drafts."""
    n = len(first)
    both = sum(a and b for a, b in zip(first, second, strict=True))
    neither = sum((not a) and (not b) for a, b in zip(first, second, strict=True))
    yes_a, yes_b = sum(first), sum(second)
    observed = (both + neither) / n if n else 0.0
    expected = (yes_a / n) * (yes_b / n) + (1 - yes_a / n) * (1 - yes_b / n) if n else 0.0
    return {
        "n": n,
        "agree": both + neither,
        "agreement": observed,
        "kappa": (observed - expected) / (1 - expected) if expected < 1 else 1.0,
        "first_faithful": yes_a,
        "second_faithful": yes_b,
        "both_faithful": both,
        "both_unfaithful": neither,
    }


def cross_summary(mine: list[dict]) -> dict | None:
    """Both judges on the drafts each one could read; None when no draft has a second judge."""
    both = [r for r in mine if faithful(r) is not None and cross_faithful(r) is not None]
    if not both:
        return None
    first = [bool(faithful(r)) for r in both]
    second = [bool(cross_faithful(r)) for r in both]
    stats = agreement_stats(first, second)
    claims = [s for r in both for s in r["cross_verdict"]["supported"]]
    return {
        "judges": [both[0]["judge"], both[0]["cross_judge"]],
        "paired": stats["n"],
        "faithful_drafts": [stats["first_faithful"], stats["second_faithful"]],
        "faithful_drafts_ci95": [
            list(wilson(stats["first_faithful"], stats["n"])),
            list(wilson(stats["second_faithful"], stats["n"])),
        ],
        "cross_judge_unparsed": sum(
            r["cross_verdict"] is None for r in mine if "cross_verdict" in r
        ),
        "cross_claims": len(claims),
        "cross_supported_claims": sum(claims),
        "agreement": stats["agreement"],
        "both_faithful": stats["both_faithful"],
        "both_unfaithful": stats["both_unfaithful"],
        "kappa": stats["kappa"],
    }


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def summarize(rows: list[dict], ctx: Context) -> dict:
    out = {}
    for model in dict.fromkeys(r["model"] for r in rows):
        mine = [r for r in rows if r["model"] == model]
        delivered = [r for r in mine if r["delivered"]]
        judged = [r for r in delivered if faithful(r) is not None]
        claims = [s for r in judged for s in r["verdict"]["supported"]]
        cites_total = sum(r["first_try_cites_total"] for r in mine)
        cites_valid = sum(r["first_try_cites_valid"] for r in mine)
        first_ok = sum(not r["first_try_errors"] for r in mine)
        ents = [e for e in ctx.agent_cache.entries(model) if e.prompt_id == "agent_request_v1"]
        ok = sum(bool(faithful(r)) for r in judged)
        out[model] = {
            "n": len(mine),
            "judge": judged[0]["judge"] if judged else None,
            "first_try_clean": first_ok,
            "first_try_cite_validity": cites_valid / cites_total if cites_total else 0.0,
            "delivered": len(delivered),
            "delivered_cite_validity": (
                sum(r["cites_valid"] for r in delivered)
                / max(1, sum(r["cites_total"] for r in delivered))
            ),
            "judged": len(judged),
            "faithful_drafts": ok,
            "faithful_drafts_ci95": list(wilson(ok, len(judged))),
            "claims": len(claims),
            "supported_claims": sum(claims),
            "agent_calls_cost_usd": round(sum(e.cost_usd for e in ents), 6),
        }
        cross = cross_summary(mine)
        if cross:
            out[model]["cross"] = cross
    return out


def _judges(s: dict) -> list[str]:
    return [s["judge"], *([s["cross"]["judges"][1]] if "cross" in s else [])]


def _shared_judges(summary: dict, model: str) -> str:
    """Other draft models read by a judge that also reads `model`, with the judge named."""
    shared = [
        f"{other} ({judge})"
        for other, o in summary.items()
        if other != model
        for judge in _judges(o)
        if judge in _judges(summary[model])
    ]
    return ", ".join(shared) or "none"


def table(summary: dict) -> str:
    head = (
        "| Draft model | Judge | Drafts delivered | Citations valid, first try | "
        "Drafts needing a repair | Faithful drafts (95% CI) | Supported claims | "
        "Shares a judge with |\n"
        "|---|---|---|---|---|---|---|---|\n"
    )
    lines = []
    for model, s in summary.items():
        lo, hi = s["faithful_drafts_ci95"]
        lines.append(
            f"| {model} | {s['judge']} | {s['delivered']}/{s['n']} | "
            f"{s['first_try_cite_validity']:.1%} | {s['n'] - s['first_try_clean']} | "
            f"{s['faithful_drafts']}/{s['judged']} ({lo:.0%} to {hi:.0%}) | "
            f"{s['supported_claims']}/{s['claims']} | {_shared_judges(summary, model)} |"
        )
    out = head + "\n".join(lines) + "\n"
    for model, s in summary.items():
        c = s.get("cross")
        if not c:
            continue
        out += (
            f"\nThe {c['paired']} delivered {model} drafts that both judges rated:\n\n"
            "| Judge | Faithful drafts (95% CI) |\n|---|---|\n"
        )
        for judge, k, ci in zip(
            c["judges"], c["faithful_drafts"], c["faithful_drafts_ci95"], strict=True
        ):
            out += f"| {judge} | {k}/{c['paired']} ({ci[0]:.0%} to {ci[1]:.0%}) |\n"
        out += (
            f"\nThe judges agree on {c['both_faithful'] + c['both_unfaithful']}/{c['paired']} "
            f"drafts ({c['agreement']:.0%}); Cohen's kappa between them is {c['kappa']:.2f}.\n"
        )
    return out


def write_outputs(rows: list[dict], ctx: Context) -> dict:
    AGENT_DIR.mkdir(parents=True, exist_ok=True)
    with DRAFTS_JSONL.open("w", encoding="utf-8") as f:
        for r in sorted(rows, key=lambda r: (r["model"], r["id"])):
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    summary = summarize(rows, ctx)
    SUMMARY_JSON.write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n", "utf-8")
    TABLE_MD.write_text(table(summary), encoding="utf-8")
    return summary
