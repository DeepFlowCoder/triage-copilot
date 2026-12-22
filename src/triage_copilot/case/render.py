"""Build the README's customer-case block from the committed result files.

Nothing in the block is typed by hand: data counts come from `data/MANIFEST.json`, accuracy and
cost from `results/`, and the ROI table from `config/case.yaml` with the cascade's measured
coverage and the best small model's measured cost.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import yaml

from triage_copilot.demo.roi import Assumptions, compute
from triage_copilot.evals import config as C
from triage_copilot.evals.config import split_row
from triage_copilot.evals.report import output_label

START, END = "<!-- case:start -->", "<!-- case:end -->"
CASE_YAML = C.ROOT / "config" / "case.yaml"
Z95 = 1.959964


def with_block(readme: str, body: str) -> str:
    head, rest = readme.split(START, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{START}\n{body}{END}{tail}"


def wilson(k: int, n: int) -> tuple[float, float]:
    """95% Wilson score interval for a share; used for the majority-class baseline."""
    p = k / n
    centre = (p + Z95**2 / (2 * n)) / (1 + Z95**2 / n)
    half = Z95 * math.sqrt(p * (1 - p) / n + Z95**2 / (4 * n**2)) / (1 + Z95**2 / n)
    return centre - half, centre + half


def spend_by_provider(*paths: Path) -> dict[str, float]:
    """Dollars spent per provider, summed over the per-model rows of the spend files."""
    out: dict[str, float] = {}
    for path in paths:
        for row in csv.DictReader(path.read_text(encoding="utf-8").splitlines()):
            if row["model"] != "TOTAL":
                out[row["provider"]] = out.get(row["provider"], 0.0) + float(row["spent_usd"])
    return out


def _ci(i: dict) -> str:
    return f"{i['value'] * 100:.1f} [{i['low'] * 100:.1f}, {i['high'] * 100:.1f}]"


def data_text(m: dict) -> str:
    s, r = m["splits"], m["dedup"]["removed"]
    removed = sum(v["near_copy"] for v in r.values())
    return (
        f"{s['train']['count']:,} complaints to train on (2021 to 2024), "
        f"{s['validation']['count']:,} to validate (2025, January left out) and "
        f"{s['test']['count']:,} to test (2026). The build removed {removed:,} near copies of "
        f"form letters and {r['validation']['excluded_month_2025-01']:,} more complaints "
        "from January 2025.\n"
    )


def results_table(m: dict, summary: dict, test: dict) -> str:
    bank = m["sampled"]["bank"]
    top, k = max(bank["labels"].items(), key=lambda kv: kv[1])
    lo, hi = wilson(k, bank["count"])
    lines = [
        f"| Route (test bank, n={bank['count']:,}) | Accuracy % (95% CI) | US$ per 1,000 |",
        "|---|---|---:|",
        f"| Always answer `{top}` | {k / bank['count'] * 100:.1f} "
        f"[{lo * 100:.1f}, {hi * 100:.1f}] | 0.0000 |",
    ]
    local = test["rows"]["local_only"]
    lines.append(
        f"| Local TF-IDF and logistic regression | {_ci(local['accuracy'])} "
        f"| {local['cost_per_1000_usd']:.4f} |"
    )
    small = sorted(
        (n for n, sets in summary["models"].items() if "bank" in sets),
        key=lambda n: -summary["models"][n]["bank"]["accuracy"]["value"],
    )
    for name in small:
        row = summary["models"][name]["bank"]
        lines.append(
            f"| {split_row(name)[0]} ({output_label(name)}) | {_ci(row['accuracy'])} "
            f"| {row['cost_per_1000_usd']:.4f} |"
        )
    for key, label in (
        ("cascade", "coverage rule"),
        ("cascade_accuracy_first", "accuracy-first rule"),
    ):
        row = test["rows"][key]
        lines.append(
            f"| Cascade, {label}, threshold {row['threshold']:.2f} | {_ci(row['accuracy'])} "
            f"| {row['cost_per_1000_usd']:.4f} |"
        )
    return "\n".join(lines) + "\n"


def cost_text(registry_budgets: dict[str, float], spent: dict[str, float], agent: dict) -> str:
    total = sum(spent.values())
    cap = sum(registry_budgets.values())
    per = ", ".join(f"{p} US${v:.2f}" for p, v in sorted(spent.items()))
    drafts = ", ".join(
        f"{n} US${a['agent_calls_cost_usd'] / a['n'] * 1000:.2f}" for n, a in sorted(agent.items())
    )
    return (
        f"Everything in this repository, evaluations and drafting agent included, cost "
        f"US${total:.2f} of a US${cap:.0f} cap ({per}). Drafting a cited reply costs, per 1,000 "
        f"complaints: {drafts}.\n"
    )


def roi_table(cfg: dict, test: dict, llm_cost_per_1000: float) -> str:
    coverage = test["rows"]["cascade_accuracy_first"]["coverage"]["value"]
    lines = [
        f"| Scenario ({cfg['complaints_per_month']:,} complaints a month, "
        f"US${cfg['hourly_cost_usd']:.0f} an hour) | Minutes by hand | Minutes to review "
        "| Manual US$ a month | With the cascade US$ a month | Saved US$ a month "
        "| Hours saved |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for s in cfg["scenarios"]:
        r = compute(
            Assumptions(
                cfg["complaints_per_month"],
                s["minutes_per_manual_triage"],
                cfg["hourly_cost_usd"],
                s["minutes_per_review"],
                coverage,
                llm_cost_per_1000,
            )
        )
        lines.append(
            f"| {s['name']} | {s['minutes_per_manual_triage']:g} | {s['minutes_per_review']:g} "
            f"| {r.manual_cost_usd:,.0f} | {r.automated_cost_usd:,.0f} "
            f"| {r.monthly_savings_usd:,.0f} | {r.hours_saved:,.0f} |"
        )
    return "\n".join(lines) + "\n"


def block(root: Path = C.ROOT) -> str:
    def load(p: str) -> dict:
        return json.loads((root / p).read_text(encoding="utf-8"))

    m, summary, test = (
        load("data/MANIFEST.json"),
        load("results/summary.json"),
        load("results/cascade_test.json"),
    )
    agent = load("results/agent/summary.json")
    cfg = yaml.safe_load((root / "config" / "case.yaml").read_text(encoding="utf-8"))
    registry = C.load_registry(root / "config" / "prices.yaml")
    spent = spend_by_provider(
        root / "results" / "spend.csv", root / "results" / "agent" / "spend.csv"
    )
    llm_cost = test["rows"]["llm_only"]["cost_per_1000_usd"]
    return "\n".join(
        [
            "**Data.** " + data_text(m),
            results_table(m, summary, test),
            "**Cost.** " + cost_text(registry.budgets_usd, spent, agent),
            "**ROI.** " + roi_text_intro(test, llm_cost),
            roi_table(cfg, test, llm_cost),
        ]
    )


def roi_text_intro(test: dict, llm_cost: float) -> str:
    first = test["rows"]["cascade_accuracy_first"]
    cov = first["coverage"]["value"]
    return (
        f"Measured, with the accuracy-first cascade: it answers {cov * 100:.0f}% of complaints "
        f"without an LLM, so its model cost is US${first['cost_per_1000_usd']:.4f} per 1,000 "
        f"against US${llm_cost:.4f} for the LLM route alone. "
        "Assumed (the public data cannot measure them): the minutes, the hourly cost and the "
        "volume in `config/case.yaml`. Every answer is reviewed by a person, and engineering "
        "time to adopt it is not counted.\n"
    )
