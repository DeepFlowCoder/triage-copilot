"""`triage-evals`: run models, replay the cache offline, flag gold candidates, translate gold."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

from triage_copilot.evals import config as C
from triage_copilot.evals import gold, neighbors, report
from triage_copilot.evals import prompt as P
from triage_copilot.evals.budget import Budget, BudgetExceeded, write_spend_csv
from triage_copilot.evals.cache import Cache, CacheMiss
from triage_copilot.evals.providers import litellm_provider
from triage_copilot.evals.runner import Runner
from triage_copilot.evals.sets import load_set, sample

STRONG_VOTERS = ("gemini-4-hydrogen", "claude-sonnet-5-5", "gpt-6-2-sol")


def _load_summary(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"models": {}, "spanish_drop": {}}


def _spanish(summary: dict, registry: C.Registry) -> dict:
    gold_truth = {i.id: i.label for i in load_set("gold")}
    out = {}
    for name, sets in summary["models"].items():  # name is a row key: model and output protocol
        if "gold" in sets and "gold_es" in sets:
            d = report.spanish_drop(sets["gold"], sets["gold_es"], gold_truth)
            if d:
                out[name] = d
    return out


class Unanswered(RuntimeError):
    """Some calls failed; a table would compare models on different complaints, so none is made."""


def _evaluate(runner, registry, selection: dict[str, dict[str, int | None]], summary: dict):
    problems, prods = runner.problems, runner.prods
    if runner.provider is not None:
        # Every selected triage_v2 set is checked before any set is paid for.
        for key, sets in selection.items():
            if C.split_row(key)[2] == P.PROMPT_V2:
                for set_name, n in sets.items():
                    try:
                        runner.require_neighbors(sample(load_set(set_name), n))
                    except ValueError as e:
                        sys.exit(f"{key} on {set_name}: {e}")
    for key, sets in selection.items():
        name, protocol, task = C.split_row(key)
        model = registry.models[name]
        for set_name, n in sets.items():
            items = sample(load_set(set_name), n)
            rows = runner.run(model, items, task=task, protocol=protocol)
            missing = sum(e is None for _, e in rows)
            if missing:
                raise Unanswered(
                    f"{name} {set_name}: {missing} of {len(rows)} complaints unanswered; "
                    "answered ones are cached, rerun to fill the rest"
                )
            s = report.summarize(model, rows, problems, prods)
            s["sample"] = n
            s["protocol"] = protocol
            summary["models"].setdefault(key, {})[set_name] = s
            print(f"{key} {set_name}: n={s['n']} acc={s['accuracy']['value']:.3f}", flush=True)
    summary["spanish_drop"] = _spanish(summary, registry)


def _write(summary: dict, cache: Cache, registry: C.Registry) -> None:
    C.RESULTS.mkdir(exist_ok=True)
    C.SUMMARY_JSON.write_text(
        json.dumps(summary, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    table_md = report.table(summary)
    C.TABLE_MD.write_text(table_md, encoding="utf-8")
    readme = C.ROOT / "README.md"
    readme.write_text(report.with_table(readme.read_text(encoding="utf-8"), table_md), "utf-8")
    # Reread the cache from disk: runs that overlapped may have spent since this one loaded it.
    write_spend_csv(registry, Cache(C.CACHE_DIR), C.SPEND_CSV)


def _neighbors():
    """The committed neighbour lists; their texts come from the train split only when rendering."""
    from triage_copilot.cascade import neighbors_build

    return neighbors.load(train=neighbors_build.train_records)


def _sets_for(tier: str, requested: list[str] | None) -> list[str]:
    """The sets a tier may run; validation joins only the tiers that choose the cascade route."""
    allowed = [*C.SETS_BY_TIER[tier], *(["validation"] if tier != "strong" else [])]
    return [s for s in (requested or C.SETS_BY_TIER[tier]) if s in allowed]


def cmd_run(args) -> int:
    registry = C.load_registry()
    cache = Cache(C.CACHE_DIR)
    runner = Runner(
        cache,
        Budget(registry, cache),
        None if args.offline else _paced(litellm_provider, args.min_interval),
        C.labels(),
        P.products(),
        workers=args.workers,
        neighbors=_neighbors() if neighbors.NEIGHBORS_JSON.exists() else None,
    )
    summary = _load_summary(C.SUMMARY_JSON)
    if args.offline:
        # Replay: exactly the model/set/sample combinations in the committed summary.
        selection = {
            m: {s: v.get("sample") for s, v in sets.items()}
            for m, sets in summary["models"].items()
        }
    else:
        names = args.models or [
            n
            for n, m in registry.models.items()
            if not args.free_only or m.provider in registry.free_tier_providers
        ]
        for n in names:
            if args.free_only and registry.models[n].provider not in registry.free_tier_providers:
                sys.exit(f"{n} is not free: --free-only allows {registry.free_tier_providers}")
        selection = {
            C.row_key(n, args.protocol, args.prompt): {
                s: args.sample for s in _sets_for(registry.models[n].tier, args.sets)
            }
            for n in names
        }
    try:
        fresh = {"models": {}, "spanish_drop": {}}
        _evaluate(runner, registry, selection, fresh)
    except (BudgetExceeded, CacheMiss, Unanswered) as e:
        print(f"stopped: {e}", file=sys.stderr)
        if not args.offline:
            write_spend_csv(
                registry, Cache(C.CACHE_DIR), C.SPEND_CSV
            )  # real spend, even without a table
        return 1
    if args.offline:
        if args.check:
            readme = (C.ROOT / "README.md").read_text(encoding="utf-8")
            if fresh != summary or report.with_table(readme, report.table(fresh)) != readme:
                print(
                    "replay differs from results/summary.json or the README table", file=sys.stderr
                )
                return 1
            print("replay matches results/summary.json")
            return 0
    # Reread the summary now: another run may have finished while this one worked, and only the
    # models this run answered are replaced.
    merged = _load_summary(C.SUMMARY_JSON)
    for name, sets in fresh["models"].items():
        merged["models"].setdefault(name, {}).update(sets)
    merged["spanish_drop"] = _spanish(merged, registry)
    _write(merged, cache, registry)
    print(f"provider calls this run: {runner.calls}")
    return 0


def cmd_flags(args) -> int:
    summary = _load_summary(C.SUMMARY_JSON)
    preds = {
        m: summary["models"][m]["gold"]["predictions"]
        for m in STRONG_VOTERS
        if m in summary["models"] and "gold" in summary["models"][m]
    }
    if len(preds) != 3:
        sys.exit(f"need gold answers from all of {STRONG_VOTERS}; have {sorted(preds)}")
    flags = gold.flag_candidates(load_set("gold"), preds)
    gold.write_jsonl(C.RESULTS / "gold_flags.jsonl", flags)
    print(f"{len(flags)} of 200 gold candidates flagged -> results/gold_flags.jsonl")
    return 0


def cmd_translate(args) -> int:
    registry = C.load_registry()
    cache = Cache(C.CACHE_DIR)
    runner = Runner(
        cache,
        Budget(registry, cache),
        _paced(litellm_provider, args.min_interval),
        C.labels(),
        P.products(),
        workers=1,
    )
    rows = gold.translate_gold(runner, registry.models[args.model])
    gold.write_jsonl(C.DATA / "gold_es.jsonl", rows)
    write_spend_csv(registry, cache, C.SPEND_CSV)
    print(f"wrote {len(rows)} synthetic Spanish records to data/gold_es.jsonl")
    return 0


def _paced(provider, min_interval: float):
    """Space calls out: the Gemini free tier allows 15 a minute and retries cannot absorb that."""
    last = [0.0]
    lock = threading.Lock()

    def call(model, prompt, max_tokens, *rest):
        with lock:
            wait = last[0] + min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            last[0] = time.monotonic()
        return provider(model, prompt, max_tokens, *rest)

    return call


def _redact(text: str) -> str:
    """Provider errors can echo request details; never let a key reach a log."""
    for name, value in os.environ.items():
        if name.endswith("_API_KEY") and len(value) >= 8:
            text = text.replace(value, "[redacted]")
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="triage-evals")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="evaluate models, or replay the cache with --offline")
    r.add_argument("--models", nargs="*")
    r.add_argument("--sets", nargs="*", choices=["bank", "validation", "gold", "gold_es"])
    r.add_argument(
        "--protocol",
        choices=C.PROTOCOLS,
        default=C.FREE_TEXT,
        help="json_schema sends the provider's constrained-output mode; the prompt is unchanged",
    )
    r.add_argument(
        "--prompt",
        choices=C.PROMPTS,
        default=C.PROMPT_V1,
        help="triage_v2 adds the label guide and the nearest training complaints",
    )
    r.add_argument("--sample", type=int, help="evaluate a reproducible subset of this size")
    r.add_argument("--free-only", action="store_true", help="only providers with a free tier")
    r.add_argument("--offline", action="store_true", help="no provider calls; cache misses fail")
    r.add_argument("--check", action="store_true", help="with --offline: fail if summary differs")
    r.add_argument("--workers", type=int, default=8)
    r.add_argument("--min-interval", type=float, default=0.0, help="seconds between calls")
    r.set_defaults(fn=cmd_run)
    f = sub.add_parser("flags", help="flag gold candidates the CFPB label disagrees on")
    f.set_defaults(fn=cmd_flags)
    t = sub.add_parser("translate", help="build the synthetic Spanish mirror of the gold set")
    t.add_argument("--model", default="gemini-3.1-flash-lite")
    t.add_argument("--min-interval", type=float, default=4.5, help="seconds between calls")
    t.set_defaults(fn=cmd_translate)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except Exception as e:  # noqa: BLE001 - report the cause without leaking a key
        print(f"failed: {type(e).__name__}: {_redact(str(e))[:600]}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
