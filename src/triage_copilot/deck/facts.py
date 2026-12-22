"""Every number the presentation shows, read from the result files and nothing else.

`Facts.t` holds the formatted values the copy templates use. Figures format their own labels
through `Facts.num`, which records the text. `Facts.allowed` is therefore the complete set of
numbers a rendered page may show; tests compare the rendered text against it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from triage_copilot.cascade.llm import route_label
from triage_copilot.case import render
from triage_copilot.demo import limits
from triage_copilot.demo.roi import Assumptions, compute
from triage_copilot.evals import config as C

NUMBER = re.compile(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> set[str]:
    return {n.rstrip(",") for n in NUMBER.findall(text)}


@dataclass
class Facts:
    t: dict[str, str] = field(default_factory=dict)
    routes: list[dict] = field(default_factory=list)
    sweep: list[dict] = field(default_factory=list)
    sweep_chosen: dict = field(default_factory=dict)
    spanish: list[dict] = field(default_factory=list)
    agent: list[dict] = field(default_factory=list)
    roi: list[dict] = field(default_factory=list)
    gold: dict = field(default_factory=dict)
    spend: dict = field(default_factory=dict)
    extra: set[str] = field(default_factory=set)

    def num(self, value: float, nd: int = 0) -> str:
        text = f"{value:,.{nd}f}"
        self.extra |= numbers_in(text)
        return text

    @property
    def allowed(self) -> set[str]:
        out = set(self.extra)
        for v in self.t.values():
            out |= numbers_in(v)
        return out


def _pct(i: dict) -> tuple[float, float, float]:
    return i["value"] * 100, i["low"] * 100, i["high"] * 100


class ClaimError(ValueError):
    """A sentence in copy.py or copy_social.py no longer matches the results."""


def _check_claims(f: Facts, local: dict, llm: dict, sweep: dict, test: dict) -> None:
    """Fail when a comparison the copy states stops being true, naming the sentence to rewrite.

    Numbers refresh from results/ on their own; these sentences do not.
    """
    ch = sweep["chosen"]
    af = sweep["accuracy_first"]
    top_other = max(r["acc"] for r in f.routes if r["kind"] == "llm")
    zero_ci = sum(x["lo"] <= 0 <= x["hi"] for x in f.spanish)
    hi_judge = max(f.agent, key=lambda a: a["share"])["judge"]
    lo_judge = min(f.agent, key=lambda a: a["share"])["judge"]
    problems = {
        "'the local model scored above every language model' (slide evals, local carousel)": (
            local["acc"] > top_other
        ),
        "'the intervals overlap' between the local model and the best language model": (
            local["lo"] <= llm["hi"]
        ),
        "'the chosen rule sends nothing to a language model, at no cost' (slide cascade)": (
            ch["coverage"] == 1.0 and ch["cost_per_1000_usd"] == 0
        ),
        "'middle thresholds scored higher on validation' (slide cascade, local carousel)": (
            max(p["accuracy"] for p in sweep["points"]) > ch["accuracy"]
        ),
        "'the chosen point sits at or above the language-model-only point' (curve alt text)": (
            ch["accuracy"] >= sweep["llm_accuracy"]["value"]
        ),
        "'the always-one-label baseline is last' (eval alt text)": (
            f.routes[0]["kind"] == "baseline"
            and all(f.routes[0]["acc"] < r["acc"] for r in f.routes[1:])
        ),
        "'the language model priced in the ROI is the cascade's own route' (ROI slide, ROI post)": (
            test["llm"] in {r["name"] for r in f.routes if r["kind"] == "llm"}
        ),
        "'the cascade's model cost equals the local model's' (ROI slide, ROI post)": (
            test["rows"]["cascade"]["cost_per_1000_usd"] == local["cost"]
        ),
        "'the accuracy-first rule gained on validation and lost on test' (slide cascade, posts)": (
            af["accuracy"] > ch["accuracy"]
            and test["rows"]["cascade_accuracy_first"]["accuracy"]["value"] < local["acc"] / 100
        ),
        "'most Spanish intervals include zero' (slide spanish)": zero_ci * 2 > len(f.spanish),
        "'the highest and lowest faithful rows have different judges' (slide faithful)": (
            hi_judge != lo_judge
        ),
    }
    broken = [claim for claim, holds in problems.items() if not holds]
    if broken:
        raise ClaimError("results no longer support: " + "; ".join(broken))


def load(root: Path = C.ROOT) -> Facts:
    def read(p: str) -> dict:
        return json.loads((root / p).read_text(encoding="utf-8"))

    manifest, summary = read("data/MANIFEST.json"), read("results/summary.json")
    test, sweep = read("results/cascade_test.json"), read("results/cascade_sweep.json")
    agent = read("results/agent/summary.json")
    cfg = yaml.safe_load((root / "config" / "case.yaml").read_text(encoding="utf-8"))
    registry = C.load_registry(root / "config" / "prices.yaml")
    flags = [
        json.loads(line)
        for line in (root / "results/gold_flags.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    labels = read("data/labels.json")
    f = Facts()
    t = f.t

    s, rem = manifest["splits"], manifest["dedup"]["removed"]
    t["n_train"], t["n_val"], t["n_test"] = (
        f"{s[k]['count']:,}" for k in ("train", "validation", "test")
    )
    t["near_copies"] = f"{sum(v['near_copy'] for v in rem.values()):,}"
    t["n_labels"] = str(len(set(labels.values())))
    t["per_k"], t["ci_level"] = "1,000", "95"

    bank = manifest["sampled"]["bank"]
    t["n_bank"] = f"{bank['count']:,}"
    top, k = max(bank["labels"].items(), key=lambda kv: kv[1])
    lo, hi = render.wilson(k, bank["count"])
    f.routes.append(
        dict(
            kind="baseline",
            name=top,
            acc=k / bank["count"] * 100,
            lo=lo * 100,
            hi=hi * 100,
            cost=0.0,
        )
    )
    local = test["rows"]["local_only"]
    a, lo_, h = _pct(local["accuracy"])
    f.routes.append(
        dict(kind="local", name="tfidf", acc=a, lo=lo_, hi=h, cost=local["cost_per_1000_usd"])
    )
    small = sorted(
        (n for n, sets in summary["models"].items() if "bank" in sets),
        key=lambda n: -summary["models"][n]["bank"]["accuracy"]["value"],
    )
    for n in small:
        row = summary["models"][n]["bank"]
        a, lo_, h = _pct(row["accuracy"])
        model, protocol, prompt = C.split_row(n)
        f.routes.append(
            dict(
                kind="llm",
                model=model,
                name=route_label(model, prompt, protocol),
                acc=a,
                lo=lo_,
                hi=h,
                cost=row["cost_per_1000_usd"],
            )
        )
    llms = [r for r in f.routes if r["kind"] == "llm"]
    best_llm, best_local = llms[0], f.routes[1]
    t["local_acc"] = f"{best_local['acc']:.1f}"
    t["best_llm_acc"] = f"{best_llm['acc']:.1f}"
    t["best_llm_cost"] = f"{best_llm['cost']:.4f}"
    t["n_llms"] = str(len({r["model"] for r in llms}))
    casc = test["rows"]["cascade"]

    f.sweep = sorted(sweep["points"], key=lambda p: p["threshold"])
    f.sweep_chosen = sweep["chosen"]
    t["chosen_threshold"] = f"{sweep['chosen']['threshold']:.2f}"
    t["chosen_coverage"] = f"{sweep['chosen']['coverage'] * 100:.0f}"
    t["chosen_cost"] = f"{sweep['chosen']['cost_per_1000_usd']:g}"
    t["local_cost"] = f"{local['cost_per_1000_usd']:g}"
    t["n_decisions"] = str(len(list((root / "docs" / "decisions").glob("0*.md"))))
    t["sweep_n"] = f"{sweep['n']:,}"
    t["sweep_best"] = f"{max(p['accuracy'] for p in sweep['points']) * 100:.1f}"
    af = sweep["accuracy_first"]
    t["af_val_acc"] = f"{af['accuracy'] * 100:.1f}"
    t["af_test_acc"] = f"{test['rows']['cascade_accuracy_first']['accuracy']['value'] * 100:.1f}"
    t["sweep_chosen_acc"] = f"{sweep['chosen']['accuracy'] * 100:.1f}"

    for name, v in sorted(summary["spanish_drop"].items()):
        f.spanish.append(dict(name=name, v=v["value"], lo=v["low"], hi=v["high"]))
    t["gold_n"] = f"{summary['models'][small[0]]['gold']['n']:,}"
    drops = [x["v"] for x in f.spanish]
    t["es_drop_min"], t["es_drop_max"] = f"{min(drops):.1f}", f"{max(drops):.1f}"

    reasons = [x["reason"] for x in flags]
    f.gold = dict(
        n=int(t["gold_n"].replace(",", "")),
        flagged=len(flags),
        disagree=reasons.count("disagrees"),
        none=reasons.count("no_majority"),
    )
    t["flagged"], t["disagree"], t["no_majority"] = (
        str(f.gold[k]) for k in ("flagged", "disagree", "none")
    )

    for name, a_ in sorted(agent.items()):
        lo_, hi_ = a_["faithful_drafts_ci95"]
        f.agent.append(
            dict(
                name=name,
                judge=a_["judge"],
                faithful=a_["faithful_drafts"],
                judged=a_["judged"],
                share=a_["faithful_drafts"] / a_["judged"] * 100,
                lo=lo_ * 100,
                hi=hi_ * 100,
            )
        )
    drafted = {
        r["id"]
        for r in (
            json.loads(x)
            for x in (root / "results/agent/drafts.jsonl").read_text(encoding="utf-8").splitlines()
            if x
        )
        if r.get("draft")
    }
    t["n_drafted"] = str(len(drafted))
    hi_a, lo_a = max(f.agent, key=lambda x: x["share"]), min(f.agent, key=lambda x: x["share"])
    t["faith_hi_name"], t["faith_hi"] = hi_a["name"], f"{hi_a['share']:.0f}"
    t["faith_hi_judge"] = hi_a["judge"]
    t["faith_lo_name"], t["faith_lo"] = lo_a["name"], f"{lo_a['share']:.0f}"
    t["faith_lo_judge"] = lo_a["judge"]
    t["cite_valid"] = f"{min(a_['delivered_cite_validity'] for a_ in agent.values()) * 100:.0f}"

    spent = render.spend_by_provider(root / "results/spend.csv", root / "results/agent/spend.csv")
    cap = sum(registry.budgets_usd.values())
    f.spend = dict(total=sum(spent.values()), cap=cap)
    t["spend_total"], t["spend_cap"] = f"{sum(spent.values()):.2f}", f"{cap:.0f}"
    t["n_providers"] = str(len(spent))
    t["per_visitor"], t["per_day_total"] = (
        str(limits.PER_VISITOR_PER_DAY),
        str(limits.TOTAL_PER_DAY),
    )

    llm_cost = test["rows"]["llm_only"]["cost_per_1000_usd"]
    cov = casc["coverage"]["value"]
    t["complaints_month"] = f"{cfg['complaints_per_month']:,}"
    t["hourly"] = f"{cfg['hourly_cost_usd']:.0f}"
    for sc in cfg["scenarios"]:
        r = compute(
            Assumptions(
                cfg["complaints_per_month"],
                sc["minutes_per_manual_triage"],
                cfg["hourly_cost_usd"],
                sc["minutes_per_review"],
                cov,
                llm_cost,
            )
        )
        f.roi.append(
            dict(
                name=sc["name"],
                manual_min=sc["minutes_per_manual_triage"],
                review_min=sc["minutes_per_review"],
                manual=r.manual_cost_usd,
                auto=r.automated_cost_usd,
                saved=r.monthly_savings_usd,
                hours=r.hours_saved,
            )
        )
    base = next(x for x in f.roi if x["name"] == "Base")
    t["roi_saved"], t["roi_hours"] = f"{base['saved']:,.0f}", f"{base['hours']:,.0f}"
    t["roi_manual_min"], t["roi_review_min"] = f"{base['manual_min']:g}", f"{base['review_min']:g}"
    t["roi_low"] = f"{min(x['saved'] for x in f.roi):,.0f}"
    t["roi_high"] = f"{max(x['saved'] for x in f.roi):,.0f}"
    _check_claims(f, best_local, best_llm, sweep, test)
    for name in [r["name"] for r in f.routes] + [x["name"] for x in f.agent + f.spanish]:
        f.extra |= numbers_in(name)
    for name in {x["judge"] for x in f.agent}:
        f.extra |= numbers_in(name)
    return f
