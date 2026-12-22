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
    sweep_ends: dict = field(default_factory=dict)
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
    t["jan_removed"] = f"{rem['validation']['excluded_month_2025-01']:,}"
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
        f.routes.append(
            dict(kind="llm", name=n, acc=a, lo=lo_, hi=h, cost=row["cost_per_1000_usd"])
        )
    llms = [r for r in f.routes if r["kind"] == "llm"]
    best_llm, best_local = llms[0], f.routes[1]
    t["local_acc"], t["local_lo"], t["local_hi"] = (
        f"{best_local[x]:.1f}" for x in ("acc", "lo", "hi")
    )
    t["best_llm"] = best_llm["name"]
    t["best_llm_acc"] = f"{best_llm['acc']:.1f}"
    t["best_llm_cost"] = f"{best_llm['cost']:.4f}"
    t["local_minus_llm"] = f"{best_local['acc'] - best_llm['acc']:.1f}"
    t["n_llms"] = str(len(llms))
    casc = test["rows"]["cascade"]
    t["cascade_threshold"] = f"{casc['threshold']:.2f}"
    t["cascade_acc"] = f"{casc['accuracy']['value'] * 100:.1f}"
    t["cascade_coverage"] = f"{casc['coverage']['value'] * 100:.0f}"

    f.sweep = sorted(sweep["points"], key=lambda p: p["threshold"])
    f.sweep_chosen = sweep["chosen"]
    f.sweep_ends = {
        "local": sweep["local_accuracy"]["value"] * 100,
        "llm": sweep["llm_accuracy"]["value"] * 100,
        "llm_cost": max(p["cost_per_1000_usd"] for p in sweep["points"]),
    }
    t["chosen_threshold"] = f"{sweep['chosen']['threshold']:.2f}"
    t["chosen_coverage"] = f"{sweep['chosen']['coverage'] * 100:.0f}"
    t["chosen_cost"] = f"{sweep['chosen']['cost_per_1000_usd']:g}"
    t["local_cost"] = f"{local['cost_per_1000_usd']:g}"
    t["n_decisions"] = str(len(list((root / "docs" / "decisions").glob("0*.md"))))
    t["sweep_n"] = f"{sweep['n']:,}"
    t["sweep_best"] = f"{max(p['accuracy'] for p in sweep['points']) * 100:.1f}"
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
    t["kept"] = str(f.gold["n"] - f.gold["flagged"])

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
                cost=a_["agent_calls_cost_usd"] / a_["n"] * 1000,
                first_try_clean=a_["first_try_clean"],
                n=a_["n"],
            )
        )
    hi_a, lo_a = max(f.agent, key=lambda x: x["share"]), min(f.agent, key=lambda x: x["share"])
    t["faith_hi_name"], t["faith_hi"] = hi_a["name"], f"{hi_a['share']:.0f}"
    t["faith_hi_judge"] = hi_a["judge"]
    t["faith_lo_name"], t["faith_lo"] = lo_a["name"], f"{lo_a['share']:.0f}"
    t["faith_lo_judge"] = lo_a["judge"]
    t["drafts_n"] = str(hi_a["n"])
    t["cite_valid"] = f"{min(a_['delivered_cite_validity'] for a_ in agent.values()) * 100:.0f}"
    t["draft_cost_min"] = f"{min(x['cost'] for x in f.agent):.2f}"
    t["draft_cost_max"] = f"{max(x['cost'] for x in f.agent):.2f}"

    spent = render.spend_by_provider(root / "results/spend.csv", root / "results/agent/spend.csv")
    cap = sum(registry.budgets_usd.values())
    f.spend = dict(total=sum(spent.values()), cap=cap, by=spent)
    t["spend_total"], t["spend_cap"] = f"{sum(spent.values()):.2f}", f"{cap:.0f}"
    t["spend_pct"] = f"{sum(spent.values()) / cap * 100:.0f}"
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
    base = next((x for x in f.roi if x["name"] == "Base"), f.roi[len(f.roi) // 2])
    t["roi_saved"], t["roi_hours"] = f"{base['saved']:,.0f}", f"{base['hours']:,.0f}"
    t["roi_manual"], t["roi_auto"] = f"{base['manual']:,.0f}", f"{base['auto']:,.0f}"
    t["roi_manual_min"], t["roi_review_min"] = f"{base['manual_min']:g}", f"{base['review_min']:g}"
    t["roi_low"] = f"{min(x['saved'] for x in f.roi):,.0f}"
    t["roi_high"] = f"{max(x['saved'] for x in f.roi):,.0f}"
    t["llm_model_cost"] = f"{llm_cost:.4f}"
    for name in [r["name"] for r in f.routes] + [x["name"] for x in f.agent + f.spanish]:
        f.extra |= numbers_in(name)
    for name in {x["judge"] for x in f.agent}:
        f.extra |= numbers_in(name)
    return f
