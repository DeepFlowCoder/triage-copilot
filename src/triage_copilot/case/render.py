"""Build the README's generated case blocks from the committed result files.

Nothing in the blocks is typed by hand: data counts come from `data/MANIFEST.json`, accuracy and
cost from `results/`, and the ROI table from `config/case.yaml` with the cascade's measured
coverage and the best small model's measured cost. The prose blocks ("What the numbers say",
"Limits", "Next steps") are templates filled from `numbers`, and `check_claims` fails when a
comparison a sentence states stops being true, naming the sentence to rewrite.
"""

from __future__ import annotations

import csv
import json
import math
import re
import textwrap
from pathlib import Path

import yaml

from triage_copilot.demo.roi import Assumptions, compute
from triage_copilot.evals import config as C
from triage_copilot.evals.config import split_row
from triage_copilot.evals.report import output_label

START, END = "<!-- case:start -->", "<!-- case:end -->"
README_BLOCKS = ("case", "case-headline", "case-findings", "case-limits", "case-next")
CASE_YAML = C.ROOT / "config" / "case.yaml"
Z95 = 1.959964


def with_named(text: str, name: str, body: str) -> str:
    """Replace what lies between `<!-- name:start -->` and `<!-- name:end -->`."""
    start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
    head, rest = text.split(start, 1)
    _, tail = rest.split(end, 1)
    return f"{head}{start}\n{body}{end}{tail}"


def with_block(readme: str, body: str) -> str:
    return with_named(readme, "case", body)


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


def cost_text(
    registry_budgets: dict[str, float],
    spent: dict[str, float],
    agent: dict,
    agent_v2: dict | None = None,
) -> str:
    total = sum(spent.values())
    cap = sum(registry_budgets.values())
    per = ", ".join(f"{p} US${v:.2f}" for p, v in sorted(spent.items()))
    drafts = ", ".join(
        f"{n} US${a['agent_calls_cost_usd'] / a['n'] * 1000:.2f}" for n, a in sorted(agent.items())
    )
    out = (
        f"Everything in this repository, evaluations and drafting agent included, cost "
        f"US${total:.2f} of a US${cap:.0f} cap ({per}). Drafting a cited reply costs, per 1,000 "
        f"complaints: {drafts}"
    )
    if agent_v2:
        v2 = ", ".join(f"{n} US${a['cost_per_1000_usd']:.2f}" for n, a in sorted(agent_v2.items()))
        out += f"; with `agent_v2`'s verifier and repair round: {v2}"
    return out + ".\n"


def roi_table(cfg: dict, test: dict, llm_cost_per_1000: float) -> str:
    coverage = test["rows"]["cascade"]["coverage"]["value"]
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


def inputs(root: Path = C.ROOT) -> dict:
    """Every file the generated blocks read, parsed once."""

    def load(p: str) -> dict:
        return json.loads((root / p).read_text(encoding="utf-8"))

    flags = [
        json.loads(x)
        for x in (root / "results" / "gold_flags.jsonl").read_text(encoding="utf-8").splitlines()
        if x
    ]
    return dict(
        root=root,
        manifest=load("data/MANIFEST.json"),
        summary=load("results/summary.json"),
        test=load("results/cascade_test.json"),
        sweep=load("results/cascade_sweep.json"),
        experiments=load("results/experiments_best.json"),
        agent=load("results/agent/summary.json"),
        agent_v2=load("results/agent/summary_v2.json"),
        before_after=load("results/agent/before_after.json"),
        flags=flags,
        cfg=yaml.safe_load((root / "config" / "case.yaml").read_text(encoding="utf-8")),
        registry=C.load_registry(root / "config" / "prices.yaml"),
        prices=yaml.safe_load((root / "config" / "prices.yaml").read_text(encoding="utf-8")),
        spent=spend_by_provider(
            root / "results" / "spend.csv", root / "results" / "agent" / "spend.csv"
        ),
    )


def block(root: Path = C.ROOT, src: dict | None = None) -> str:
    d = src or inputs(root)
    m, summary, test, cfg = d["manifest"], d["summary"], d["test"], d["cfg"]
    llm_cost = test["rows"]["llm_only"]["cost_per_1000_usd"]
    return "\n".join(
        [
            "**Data.** " + data_text(m),
            results_table(m, summary, test),
            "**Cost.** "
            + cost_text(d["registry"].budgets_usd, d["spent"], d["agent"], d["agent_v2"]),
            "**ROI.** " + roi_text_intro(test, llm_cost),
            roi_table(cfg, test, llm_cost),
        ]
    )


def roi_text_intro(test: dict, llm_cost: float) -> str:
    first = test["rows"]["cascade"]
    cov = first["coverage"]["value"]
    return (
        f"Measured, with the coverage-rule cascade: it answers {cov * 100:.0f}% of complaints "
        f"without an LLM, so its model cost is US${first['cost_per_1000_usd']:g} "
        f"against US${llm_cost:.4f} per 1,000 for the LLM route alone. "
        "Assumed (the public data cannot measure them): the minutes, the hourly cost and the "
        "volume in `config/case.yaml`. Every answer is reviewed by a person, and engineering "
        "time to adopt it is not counted.\n"
    )


# --- The prose blocks: "What the numbers say", "Limits" and "Next steps" ---------------------


class ClaimError(ValueError):
    """A sentence of a generated block no longer matches the results."""


def _p(x: float) -> str:
    return f"{x * 100:.1f}"


def _row_name(key: str) -> str:
    return f"{split_row(key)[0]} ({output_label(key)})"


def _date(iso: str) -> str:
    y, mo, dd = (int(x) for x in iso.split("-"))
    months = (
        "January February March April May June July August September October November December"
    ).split()
    return f"{dd} {months[mo - 1]} {y}"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def numbers(d: dict) -> dict:
    """Formatted values and pre-joined lists the prose templates use, all read from `d`."""
    from triage_copilot.agent import pipeline as PL

    summary, test, sweep, exp = d["summary"], d["test"], d["sweep"], d["experiments"]
    models, reg = summary["models"], d["registry"].models
    n: dict = {"_raw": {}}
    raw = n["_raw"]

    bank_n = d["manifest"]["sampled"]["bank"]["count"]
    n["n_bank"] = f"{bank_n:,}"
    local = test["rows"]["local_only"]["accuracy"]
    n["local"], n["local_lo"], n["local_hi"] = (
        _p(local["value"]),
        _p(local["low"]),
        _p(local["high"]),
    )
    bank = sorted(
        (k for k, s in models.items() if "bank" in s),
        key=lambda k: -models[k]["bank"]["accuracy"]["value"],
    )
    best = models[bank[0]]["bank"]["accuracy"]
    n["best_llm"] = _row_name(bank[0])
    n["best_llm_acc"], n["best_llm_lo"], n["best_llm_hi"] = (
        _p(best["value"]),
        _p(best["low"]),
        _p(best["high"]),
    )
    raw["local"], raw["bank"] = local, {k: models[k]["bank"]["accuracy"] for k in bank}

    lifts = []
    raw["lifts"] = []
    for k in sorted(bank):
        model, protocol, prompt = split_row(k)
        if prompt != C.PROMPT_V1 and model in models and "bank" in models[model]:
            before, after = models[model]["bank"]["accuracy"], models[k]["bank"]["accuracy"]
            lifts.append(f"{model} from {_p(before['value'])}% to {_p(after['value'])}%")
            raw["lifts"].append((before["value"], after["value"]))
    n["v2_lifts"] = _join(lifts)

    n["f1_start"], n["f1_end"] = (
        _p(exp["confirm_macro_f1_start"]),
        _p(exp["confirm_macro_f1_loop_best"]),
    )
    n["cacc_start"], n["cacc_end"] = (
        _p(exp["confirm_accuracy_start"]),
        _p(exp["confirm_accuracy_loop_best"]),
    )
    raw["exp"] = exp

    cov, af = test["rows"]["cascade"], test["rows"]["cascade_accuracy_first"]
    n["cov"] = f"{cov['coverage']['value'] * 100:.0f}"
    n["af_threshold"] = f"{af['threshold']:.2f}"
    n["af_cov"] = _p(af["coverage"]["value"])
    n["af_test"] = _p(af["accuracy"]["value"])
    n["af_val"] = _p(sweep["accuracy_first"]["accuracy"])
    n["chosen_val"] = _p(sweep["chosen"]["accuracy"])
    raw["cov"], raw["af"], raw["sweep"] = cov, af, sweep

    gold = {k: s["gold"] for k, s in models.items() if "gold" in s}
    tier = {k: reg[split_row(k)[0]].tier for k in gold}
    best_gold = max(gold, key=lambda k: gold[k]["accuracy"]["value"])
    n["best_gold"], n["best_gold_acc"] = (
        _row_name(best_gold),
        _p(gold[best_gold]["accuracy"]["value"]),
    )
    strong = [k for k in gold if tier[k] == "strong"]
    small = [k for k in gold if tier[k] == "small"]
    s_cost = [gold[k]["cost_per_1000_usd"] for k in strong]
    m_cost = [gold[k]["cost_per_1000_usd"] for k in small]
    n["strong_lo"], n["strong_hi"] = f"{min(s_cost):.2f}", f"{max(s_cost):.2f}"
    n["small_lo"], n["small_hi"] = f"{min(m_cost):.2f}", f"{max(m_cost):.2f}"
    n["ratio_lo"] = f"{min(s_cost) / max(m_cost):.0f}"
    n["ratio_hi"] = f"{max(s_cost) / min(m_cost):.0f}"
    bs = max(strong, key=lambda k: gold[k]["accuracy"]["value"])
    bm = max(small, key=lambda k: gold[k]["accuracy"]["value"])
    for tag, k in (("best_strong", bs), ("best_small", bm)):
        a = gold[k]["accuracy"]
        n[tag] = _row_name(k)
        n[tag + "_acc"], n[tag + "_lo"], n[tag + "_hi"] = (
            _p(a["value"]),
            _p(a["low"]),
            _p(a["high"]),
        )
    raw["gold"] = dict(strong=gold[bs]["accuracy"], small=gold[bm]["accuracy"])
    raw["costs"] = dict(strong=s_cost, small=m_cost)

    n["flagged"] = str(len(d["flags"]))
    n["gold_n"] = f"{d['manifest']['sampled']['gold_candidates']['count']:,}"

    ba = d["before_after"]
    rises, costs, raw["ba"] = [], [], ba
    for model, c in sorted(ba.items()):
        b, a = c["before"], c["after"]
        same = b["judged"] == a["judged"]
        rises.append(
            f"from {b['faithful_drafts']}{'' if same else ' of ' + str(b['judged'])} to "
            f"{a['faithful_drafts']} of {a['judged']} for {model}"
        )
        costs.append(
            f"from US${b['cost_per_1000_usd']:.2f} to US${a['cost_per_1000_usd']:.2f} ({model})"
        )
    n["ba_rises"], n["ba_costs"] = _join(rises), _join(costs)

    cross1 = next(s["cross"] for s in d["agent"].values() if s.get("cross"))
    cross2_model, cross2 = next((m, s["cross"]) for m, s in d["agent_v2"].items() if s.get("cross"))
    n["cross_model"] = cross2_model
    n["v2_paired"] = str(cross2["paired"])
    (n["j1"], n["j2"]), (n["j1_k"], n["j2_k"]) = (
        cross2["judges"],
        map(str, cross2["faithful_drafts"]),
    )
    for tag, c in (("v1", cross1), ("v2", cross2)):
        agree = (c["both_faithful"] + c["both_unfaithful"]) / c["paired"]
        n["agree_" + tag], n["kappa_" + tag] = f"{agree * 100:.0f}", f"{c['kappa']:.2f}"
    n["review_n"] = str(PL.REVIEW_SIZE)

    shared = []
    for model, c in sorted(ba.items()):
        judges = [c["judge"], *(d["agent_v2"][model].get("cross", {}).get("judges", []))]
        for j in dict.fromkeys(judges):
            if reg[c["verifier"]].provider == reg[j].provider:
                shared.append((model, c["verifier"], j))
    raw["shared"] = shared

    casc_cost = cov["cost_per_1000_usd"]
    n["casc_cost"] = f"{casc_cost:g}"
    n["llm_cost"] = f"{test['rows']['llm_only']['cost_per_1000_usd']:.4f}"
    cfg = d["cfg"]
    saved = []
    for sc in cfg["scenarios"]:
        r = compute(
            Assumptions(
                cfg["complaints_per_month"],
                sc["minutes_per_manual_triage"],
                cfg["hourly_cost_usd"],
                sc["minutes_per_review"],
                cov["coverage"]["value"],
                test["rows"]["llm_only"]["cost_per_1000_usd"],
            )
        )
        saved.append(r.monthly_savings_usd)
    n["roi_low"], n["roi_high"] = f"{min(saved):,.0f}", f"{max(saved):,.0f}"

    params = d["manifest"]["parameters"]
    n["product"] = _join(params["products"])
    n["end_date"] = _date(params["window"][1])

    json_rows = [k for k in gold if split_row(k)[1] == C.JSON_SCHEMA and tier[k] == "strong"]
    sonnet = json_rows[0]
    free = split_row(sonnet)[0]
    n["sonnet"] = free
    n["sonnet_free"], n["sonnet_free_valid"] = (
        _p(gold[free]["accuracy"]["value"]),
        f"{gold[free]['valid_json'] * 100:.1f}",
    )
    n["sonnet_json"], n["sonnet_json_valid"] = (
        _p(gold[sonnet]["accuracy"]["value"]),
        f"{gold[sonnet]['valid_json'] * 100:.1f}",
    )
    others = sorted({split_row(k)[0] for k in strong} - {free})
    n["free_text_strong"] = _join(others)
    raw["sonnet"] = (gold[free], gold[sonnet])
    raw["other_strong_json"] = [k for k in json_rows if split_row(k)[0] != free]

    priced = d["prices"]["models"]
    priced = list(priced.values()) if isinstance(priced, dict) else priced
    secondary = sum(m.get("verified") == "secondary" for m in priced)
    n["n_secondary"], n["n_priced"] = str(secondary), str(len(priced))
    root = d["root"]
    raw["gold_review_done"] = (root / "data" / "gold_review.jsonl").exists()
    raw["judge_review_done"] = (root / "data" / "judge_ratings.jsonl").exists()
    return n


def check_claims(n: dict) -> None:
    """Fail when a comparison the prose states stops being true, naming the sentence."""
    r = n["_raw"]
    best = max(r["bank"].values(), key=lambda a: a["value"])
    sweep, af = r["sweep"], r["af"]
    ba = r["ba"].values()
    holds = {
        "'a small local model still beats every language model on the bank' (findings)": (
            r["local"]["value"] > best["value"]
        ),
        "'the two intervals overlap' on the bank (findings)": r["local"]["low"] <= best["high"],
        "'the loop raised macro F1 ... while accuracy moved' (findings, next steps)": (
            r["exp"]["confirm_macro_f1_loop_best"] > r["exp"]["confirm_macro_f1_start"]
            and r["exp"]["confirm_accuracy_loop_best"] <= r["exp"]["confirm_accuracy_start"]
        ),
        "'the richer triage_v2 prompt moved' each model up (findings)": bool(r["lifts"])
        and all(a > b for b, a in r["lifts"]),
        "'the coverage rule ... equals the local model' (findings)": (
            r["cov"]["coverage"]["value"] == 1.0
            and r["cov"]["accuracy"]["value"] == r["local"]["value"]
        ),
        "'the accuracy-first rule gained on validation and lost on test' (findings)": (
            sweep["accuracy_first"]["accuracy"] > sweep["chosen"]["accuracy"]
            and af["accuracy"]["value"] < r["local"]["value"]
        ),
        "'strong models cost more ... and are not clearly better' (findings)": (
            min(r["costs"]["strong"]) > max(r["costs"]["small"])
            and r["gold"]["strong"]["low"] <= r["gold"]["small"]["high"]
            and r["gold"]["small"]["low"] <= r["gold"]["strong"]["high"]
        ),
        "'faithful drafts rose ... none of the after intervals overlaps' (findings)": all(
            c["after"]["faithful_drafts_ci95"][0] > c["before"]["faithful_drafts_ci95"][1]
            for c in ba
        ),
        "'cost per 1,000 drafts rose' (findings)": all(
            c["after"]["cost_per_1000_usd"] > c["before"]["cost_per_1000_usd"] for c in ba
        ),
        "'the gold review by a person has not been done' (limits, next steps)": not r[
            "gold_review_done"
        ],
        "'the judge has not been checked against a person' (limits, next steps)": not r[
            "judge_review_done"
        ],
        "'the free-text row understates the model' (limits)": (
            r["sonnet"][0]["accuracy"]["value"] < r["sonnet"][1]["accuracy"]["value"]
        ),
        "'the other strong models' rows are still free text' (limits)": not r["other_strong_json"],
        "'some prices come from third-party listings' (limits)": int(n["n_secondary"]) > 0,
    }
    broken = [claim for claim, ok in holds.items() if not ok]
    if broken:
        raise ClaimError("results no longer support: " + "; ".join(broken))


FINDINGS = """\
- **A small local model still beats every language model on the bank, and the cascade did not
  change that.** On the {n_bank}-complaint test bank the local model scores {local}%
  [{local_lo}, {local_hi}] and the best language model, {best_llm}, {best_llm_acc}%
  [{best_llm_lo}, {best_llm_hi}]; the two intervals overlap, so the lead is small. The
  keep-or-revert loop ([decision](docs/decisions/0009-keep-or-revert-loop-and-triage-v2.md))
  raised macro F1 on its confirm fold from {f1_start}% to {f1_end}%, while accuracy there moved
  from {cacc_start}% to {cacc_end}%. The richer `triage_v2` prompt moved {v2_lifts}. The coverage
  rule answers {cov}% of the bank locally, so that cascade equals the local model. The
  accuracy-first rule (threshold {af_threshold}) answered {af_cov}% of the bank locally, sent the
  rest to the LLM and scored {af_test}%, below the local model alone: it won on validation
  ({af_val}% against {chosen_val}% for the coverage rule) and lost on test.
- **All accuracies are modest.** The best route reaches {local}% on the bank, and the best row on
  the gold set, {best_gold}, {best_gold_acc}%. The label is what a consumer chose from a menu, and
  the models see no sub-product. For {flagged} of {gold_n} gold candidates the three strong
  models' majority disagrees with that label or has none, so much of the gap may be label noise
  rather than model weakness; the reviewed gold set will show how much.
- **Strong models cost more per complaint and are not clearly better.** On the gold set the
  strong models cost US${strong_lo} to US${strong_hi} per 1,000 complaints, about {ratio_lo} to
  {ratio_hi} times the US${small_lo} to US${small_hi} of the small ones. The best strong row,
  {best_strong} at {best_strong_acc}% [{best_strong_lo}, {best_strong_hi}], and the best small
  row, {best_small} at {best_small_acc}% [{best_small_lo}, {best_small_hi}], have overlapping
  intervals (Evals table below).
- **Verify and repair made the cited drafts far more faithful, at a higher cost.** With the same
  judges as before, faithful drafts rose {ba_rises}; no after interval overlaps its before
  interval (table under "Verify and repair" below). Cost per 1,000 drafts rose
  {ba_costs}. The judges still differ in strictness: on the same {v2_paired} `agent_v2`
  {cross_model} drafts, {j1} marks {j1_k} faithful and {j2} {j2_k} (Cohen's kappa {kappa_v2}), so
  the rates stay provisional until a person rates {review_n} drafts
  ([`docs/judge-review.md`](docs/judge-review.md)).
- **The ROI is an assumption, not a measurement.** The model cost is measured: US${casc_cost} per
  1,000 complaints for the coverage-rule cascade against US${llm_cost} for the LLM route alone.
  The value, US${roi_low} to US${roi_high} a month across the scenarios above, is the minutes a
  reviewer saves, which only the client's inbox can measure.
"""

LIMITS = """\
- One product (`{product}`) and one regulator's data. The CFPB stopped publishing narratives on
  {end_date}, so there is no live stream to test on.
- Labels are the consumer's pick, not a ruling. The gold review by a person has not been done, so
  gold and Spanish rows are provisional ([`docs/gold-review.md`](docs/gold-review.md)).
- The Spanish set is machine translation of English text, not real Spanish complaints.
- The faithfulness judge has not been checked against a person. On the {cross_model} drafts both
  judges read, they agree on {agree_v1}% of the `agent_v1` drafts (Cohen's kappa {kappa_v1}) and
  {agree_v2}% of the `agent_v2` drafts (kappa {kappa_v2}).
{shared}- {n_secondary} of the {n_priced} model prices come from third-party listings, marked
  `verified: secondary` in `config/prices.yaml`.
- {sonnet} in free text returned valid JSON for {sonnet_free_valid}% of the gold set, and the
  parser counts the rest as wrong; that row ({sonnet_free}% on gold) understates the model. Asked
  through the provider's JSON-schema output mode with the same prompt it scores {sonnet_json}%
  with {sonnet_json_valid}% valid, so compare it on the JSON schema row. The other strong models
  ({free_text_strong}) were asked in free text only.
- The drafting agent's policy is a synthetic company policy, not a real one.
- The ROI time figures are assumptions.
"""

SHARED = (
    "- The verifier is never the drafter's provider nor one of the judges, but {verifier} "
    "verifies {model}'s\n  drafts and shares a provider with {judge}, one of its judges.\n"
)

NEXT = """\
1. Run the gold review of the {flagged} flagged candidates and the {review_n}-draft judge review
   in the Bandeja, then rescore offline at no cost.
2. Replay the same pipeline on the client's labelled sample and replace the assumptions in
   `config/case.yaml` with measured minutes.
3. Add features (sub-product, company) for the labels the local model confuses: on its confirm
   fold the loop's spec lifted macro F1 but not accuracy, and the CPU encoder fine-tune was not
   kept.
4. Add the company's response as a target, to predict resolution as well as category.
5. Keep the drift report on a monthly schedule once a live feed exists.
"""


def _wrap(md: str, width: int = 100) -> str:
    """Rewrap each list item of a block to `width`, with its continuation lines indented."""
    items: list[list[str]] = []
    for line in md.splitlines():
        if re.match(r"^(- |\d+\. )", line):
            items.append([line])
        else:
            items[-1].append(line.strip())
    out = []
    for item in items:
        bullet = re.match(r"^(- |\d+\. )", item[0]).group(1)
        body = " ".join(x.strip() for x in [item[0][len(bullet) :], *item[1:]])
        out.append(
            textwrap.fill(
                body,
                width,
                initial_indent=bullet,
                subsequent_indent=" " * len(bullet),
                break_long_words=False,
                break_on_hyphens=False,
            )
        )
    return "\n".join(out) + "\n"


def headline(d: dict) -> str:
    """The three numbers at the top of the README, each read from the result files."""
    test, bank = d["test"]["rows"], d["manifest"]["sampled"]["bank"]
    majority = max(bank["labels"].values()) / bank["count"] * 100
    local = test["local_only"]["accuracy"]["value"] * 100
    coverage = test["cascade"]["coverage"]["value"] * 100
    return (
        f"- **{local:.1f}%** accuracy of the local model on a test bank of {bank['count']:,} "
        f"complaints; always answering the most common label scores {majority:.1f}%.\n"
        f"- **{coverage:.0f}%** of complaints answered by the cascade's local model, with no "
        "language model call.\n"
        f"- **US${test['cascade']['cost_per_1000_usd']:.4f}** model cost per 1,000 complaints "
        f"with the cascade, against US${test['llm_only']['cost_per_1000_usd']:.4f} for the "
        "language-model route alone.\n"
    )


def prose(d: dict) -> dict[str, str]:
    """The prose blocks of the README and the headline numbers, keyed by block name."""
    n = numbers(d)
    check_claims(n)
    shared = "".join(SHARED.format(model=m, verifier=v, judge=j) for m, v, j in n["_raw"]["shared"])
    return {
        "case-headline": _wrap(headline(d)),
        "case-findings": _wrap(FINDINGS.format_map(n)),
        "case-limits": _wrap(LIMITS.format_map({**n, "shared": shared})),
        "case-next": _wrap(NEXT.format_map(n)),
    }


def readme(text: str, root: Path = C.ROOT, src: dict | None = None) -> str:
    """The README with every generated case block rewritten from the result files."""
    d = src or inputs(root)
    out = with_block(text, block(root, d))
    for name, body in prose(d).items():
        out = with_named(out, name, body)
    return out
