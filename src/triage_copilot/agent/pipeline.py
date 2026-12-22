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
from triage_copilot.agent import verifier as V
from triage_copilot.agent.drafter import (
    AGENT_PROMPT_V2,
    Drafter,
    DraftResult,
    triage_runner,
)
from triage_copilot.agent.embed import QUERY_CACHE, QueryEmbedder
from triage_copilot.agent.index import Index, load_index
from triage_copilot.agent.llm import REQUEST_ID, REQUEST_ID_V2, paced
from triage_copilot.evals import config as EC
from triage_copilot.evals.budget import Budget, BudgetExceeded
from triage_copilot.evals.cache import Cache, CacheMiss
from triage_copilot.evals.providers import litellm_provider
from triage_copilot.evals.runner import Runner

AGENT_DIR = EC.RESULTS / "agent"
AGENT_CACHE_DIR = AGENT_DIR / "cache"
V1, V2 = "agent_v1", "agent_v2"
DRAFTS_JSONL = AGENT_DIR / "drafts.jsonl"
SUMMARY_JSON = AGENT_DIR / "summary.json"
TABLE_MD = AGENT_DIR / "table.md"
SPEND_CSV = AGENT_DIR / "spend.csv"
DRAFTS_V2_JSONL = AGENT_DIR / "drafts_v2.jsonl"
SUMMARY_V2_JSON = AGENT_DIR / "summary_v2.json"
BEFORE_AFTER_JSON = AGENT_DIR / "before_after.json"
BEFORE_AFTER_MD = AGENT_DIR / "before_after.md"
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
    version: str = V1

    def triage(self) -> Runner:
        provider = None if self.offline else litellm_provider
        return triage_runner(self.eval_cache, self.budget, provider)

    def judge_runner(self) -> Runner:
        provider = None if self.offline else litellm_provider
        return triage_runner(self.agent_cache, self.budget, provider)

    def verify_runner(self) -> Runner:
        provider = None if self.offline else paced(litellm_provider)
        return triage_runner(self.agent_cache, self.budget, provider)

    def drafter(self, name: str) -> Drafter:
        model = self.registry.models[name]
        extra = {}
        if self.version == V2:
            extra = {
                "prompt": AGENT_PROMPT_V2,
                "request_id": REQUEST_ID_V2,
                "verifier": V.verifier_for(model, self.registry),
                "verify_runner": self.verify_runner(),
            }
        return Drafter(
            model,
            self.index,
            self.embed,
            self.agent_cache,
            self.triage(),
            self.budget,
            self.offline,
            **extra,
        )


def make_context(
    offline: bool,
    eval_cache_dir: Path = EC.CACHE_DIR,
    agent_cache_dir: Path = AGENT_CACHE_DIR,
    query_cache: Path = QUERY_CACHE,
    version: str = V1,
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
        version,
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
    if res.verification is not None:
        row["verification"] = res.verification
        row["calls"] = res.tally.calls
        row["agent_cost_usd"] = round(res.tally.agent_cost_usd, 8)
        row["verifier_cost_usd"] = round(res.tally.verifier_cost_usd, 8)
        row["latency_s"] = round(res.tally.latency_s, 4)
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
            "faithful_of_n_ci95": list(wilson(ok, len(mine))),
            "claims": len(claims),
            "supported_claims": sum(claims),
        }
        out[model].update(_cost_and_latency(model, mine, ctx))
        cross = cross_summary(mine)
        if cross:
            out[model]["cross"] = cross
    return out


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1)] if ordered else 0.0


def _cost_and_latency(model: str, mine: list[dict], ctx: Context) -> dict:
    """Cost per 1,000 drafts attempted and seconds of model time per draft.

    A draft with a verification record carries its own tally. An agent_v1 draft has none, so its
    cost and latency are those of the model's recorded agent calls divided by the drafts.
    """
    n = len(mine)
    if any("verification" in r for r in mine):
        agent = sum(r.get("agent_cost_usd", 0.0) for r in mine)
        verifier = sum(r.get("verifier_cost_usd", 0.0) for r in mine)
        times = [r.get("latency_s", 0.0) for r in mine]
        outcomes = [r["verification"]["outcome"] for r in mine if "verification" in r]
        return {
            "agent_calls_cost_usd": round(agent + verifier, 6),
            "agent_cost_per_1000_usd": agent / n * 1000,
            "verifier_cost_per_1000_usd": verifier / n * 1000,
            "cost_per_1000_usd": (agent + verifier) / n * 1000,
            "latency_mean_s": sum(times) / n,
            "latency_p95_s": _percentile(times, 0.95),
            "model_calls_mean": sum(r.get("calls", 0) for r in mine) / n,
            "verifier": mine[0]["verification"]["verifier"] if "verification" in mine[0] else None,
            "verification": {k: outcomes.count(k) for k in ("verified", "repaired", "undelivered")}
            | {
                "claims_dropped": sum(
                    r["verification"]["dropped"] for r in mine if "verification" in r
                ),
                "repair_round_failed_checks": sum(
                    "repair_failed_checks" in r["verification"] for r in mine if "verification" in r
                ),
            },
        }
    ents = [e for e in ctx.agent_cache.entries(model) if e.prompt_id == REQUEST_ID]
    cost = sum(e.cost_usd for e in ents)
    return {
        "agent_calls_cost_usd": round(cost, 6),
        "cost_per_1000_usd": cost / n * 1000,
        "latency_mean_s": sum(e.latency_s for e in ents) / n,
    }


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


def before_after(before: dict, after: dict) -> dict:
    """Per draft model, agent_v1 beside agent_v2; every rate is over the drafts judged."""
    out = {}
    for model, b in before.items():
        if model not in after:
            continue
        a = after[model]
        out[model] = {
            "judge": a["judge"],
            "verifier": a["verifier"],
            "before": _side(b),
            "after": _side(a),
        }
    return out


def _side(s: dict) -> dict:
    keys = (
        "n",
        "delivered",
        "judged",
        "faithful_drafts",
        "faithful_drafts_ci95",
        "faithful_of_n_ci95",
        "claims",
        "supported_claims",
        "cost_per_1000_usd",
        "latency_mean_s",
    )
    out = {k: s[k] for k in keys}
    for k in ("verifier_cost_per_1000_usd", "latency_p95_s", "model_calls_mean", "verification"):
        if k in s:
            out[k] = s[k]
    return out


def before_after_table(comparison: dict) -> str:
    head = (
        "| Draft model | Prompt | Delivered | Faithful drafts, of those judged (95% CI) | "
        "Faithful, of 100 complaints (95% CI) | Supported claims | US$ per 1,000 drafts | "
        "Seconds per draft |\n|---|---|---:|---|---|---:|---:|---:|\n"
    )
    lines = []
    for model, c in comparison.items():
        for label, s in (("agent_v1", c["before"]), (c["verifier"], c["after"])):
            lo, hi = s["faithful_drafts_ci95"]
            nlo, nhi = s["faithful_of_n_ci95"]
            name = "agent_v1" if label == "agent_v1" else "agent_v2, verified by " + label
            lines.append(
                f"| {model} | {name} | {s['delivered']}/{s['n']} | "
                f"{s['faithful_drafts']}/{s['judged']} ({lo:.0%} to {hi:.0%}) | "
                f"{s['faithful_drafts']}/{s['n']} ({nlo:.0%} to {nhi:.0%}) | "
                f"{s['supported_claims']}/{s['claims']} | {s['cost_per_1000_usd']:.2f} | "
                f"{s['latency_mean_s']:.1f} |"
            )
    return head + "\n".join(lines) + "\n"


def write_outputs_v2(rows: list[dict], ctx: Context) -> dict:
    AGENT_DIR.mkdir(parents=True, exist_ok=True)
    with DRAFTS_V2_JSONL.open("w", encoding="utf-8") as f:
        for r in sorted(rows, key=lambda r: (r["model"], r["id"])):
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    summary = summarize(rows, ctx)
    SUMMARY_V2_JSON.write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n", "utf-8")
    before = json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))
    comparison = before_after(before, summary)
    BEFORE_AFTER_JSON.write_text(json.dumps(comparison, indent=1, sort_keys=True) + "\n", "utf-8")
    BEFORE_AFTER_MD.write_text(before_after_table(comparison), encoding="utf-8")
    return summary


def write_outputs(rows: list[dict], ctx: Context) -> dict:
    AGENT_DIR.mkdir(parents=True, exist_ok=True)
    with DRAFTS_JSONL.open("w", encoding="utf-8") as f:
        for r in sorted(rows, key=lambda r: (r["model"], r["id"])):
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    summary = summarize(rows, ctx)
    SUMMARY_JSON.write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n", "utf-8")
    TABLE_MD.write_text(table(summary), encoding="utf-8")
    return summary
