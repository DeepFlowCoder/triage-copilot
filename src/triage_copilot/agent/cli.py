"""`triage-agent`: build the index, run the drafting agent and judge, and score the judge."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import sys
from pathlib import Path

from triage_copilot.agent import pipeline as PL
from triage_copilot.agent.index import build_index
from triage_copilot.evals import config as EC
from triage_copilot.evals.budget import write_spend_csv
from triage_copilot.evals.cache import Cache

TRAIN = EC.DATA / "processed" / "train.jsonl"
DEFAULT_CASES = 3000
README_START, README_END = "<!-- agent-table:start -->", "<!-- agent-table:end -->"
V2_START, V2_END = "<!-- agent-v2:start -->", "<!-- agent-v2:end -->"


def cmd_index(args) -> int:
    if not args.train.exists():
        sys.exit(f"{args.train} is missing; run `uv run triage-data` first")
    idx = build_index(
        args.train, args.cases, lambda done, total: print(f"embedded {min(done, total)}/{total}")
    )
    print(f"index: {len(idx.docs)} documents")
    return 0


def cmd_regulation(args) -> int:
    from triage_copilot.agent import corpus as C

    docs = C.fetch_reg_e()
    C.write_docs(C.REG_E_JSONL, docs)
    print(f"wrote {len(docs)} paragraphs of 12 CFR part 1005 as of {C.ECFR_DATE}")
    return 0


def cmd_select(args) -> int:
    rows = PL.build_set()
    with PL.SET_JSONL.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"wrote {len(rows)} complaints to {PL.SET_JSONL}")
    return 0


def with_readme(
    readme: str, table_md: str, start: str = README_START, end: str = README_END
) -> str:
    block = f"{start}\n{table_md}{end}"
    if start in readme:
        head, rest = readme.split(start, 1)
        return head + block + rest.split(end, 1)[1]
    return readme.rstrip("\n") + "\n\n" + block + "\n"


def cmd_run(args) -> int:
    version = PL.V2 if args.prompt == PL.V2 else PL.V1
    ctx = PL.make_context(offline=args.offline, version=version)
    items = PL.load_set()
    if args.limit:
        items = items[: args.limit]
    models = args.models or list(PL.DRAFT_MODELS)
    rows = PL.run_all(ctx, models, items, workers=args.workers)
    if args.limit or args.models:
        for r in rows:
            print(r["model"], r["id"], "delivered" if r["delivered"] else "FAILED", r["errors"])
        return 0
    crashed = [r for r in rows if r["errors"] and r["errors"][0].startswith("run failed")]
    if crashed:
        print(f"{len(crashed)} drafts failed to run; rerun to resume, nothing was written")
        print(crashed[0]["errors"][0])
        return 1
    if args.check:
        return replay_differences(version, rows, ctx)
    if version == PL.V2:
        return finish_v2(rows, ctx)
    summary = PL.write_outputs(rows, ctx)
    write_agent_spend(ctx)
    print(PL.TABLE_MD.read_text(encoding="utf-8"))
    readme = EC.ROOT / "README.md"
    readme.write_text(with_readme(readme.read_text(encoding="utf-8"), PL.table(summary)), "utf-8")
    return 0


def finish_v2(rows: list[dict], ctx: PL.Context) -> int:
    PL.write_outputs_v2(rows, ctx)
    write_agent_spend(ctx)
    table = PL.BEFORE_AFTER_MD.read_text(encoding="utf-8")
    print(table)
    readme = EC.ROOT / "README.md"
    readme.write_text(
        with_readme(readme.read_text(encoding="utf-8"), table, V2_START, V2_END), "utf-8"
    )
    return 0


def _as_committed(value):
    """`value` as it reads back from a JSON file, so it compares equal to the committed one."""
    return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True))


def replay_differences(version: str, rows: list[dict], ctx: PL.Context) -> int:
    """Compare a replay with the committed outputs without writing any file; 1 on a difference."""
    v2 = version == PL.V2
    drafts = PL.DRAFTS_V2_JSONL if v2 else PL.DRAFTS_JSONL
    summary_path = PL.SUMMARY_V2_JSON if v2 else PL.SUMMARY_JSON
    summary = _as_committed(PL.summarize(rows, ctx))
    wanted = {
        "drafts": PL._rows(drafts),
        "summary": json.loads(summary_path.read_text(encoding="utf-8")),
    }
    got = {
        "drafts": _as_committed(sorted(rows, key=lambda r: (r["model"], r["id"]))),
        "summary": summary,
    }
    if v2:
        before = json.loads(PL.SUMMARY_JSON.read_text(encoding="utf-8"))
        wanted["before_after"] = json.loads(PL.BEFORE_AFTER_JSON.read_text(encoding="utf-8"))
        got["before_after"] = _as_committed(PL.before_after(before, summary))
    differing = [name for name in wanted if wanted[name] != got[name]]
    for name in differing:
        print(f"the replay differs from the committed {name}")
    return 1 if differing else 0


def write_agent_spend(ctx: PL.Context) -> None:
    write_spend_csv(ctx.registry, Cache(PL.AGENT_CACHE_DIR), PL.SPEND_CSV)


REVIEW_UNFAITHFUL_PER_MODEL = 4


def cmd_review_sample(args) -> int:
    """10 drafts per model, up to 4 of them the judge calls unfaithful, so agreement can fail."""
    rows = [r for r in PL._rows(PL.DRAFTS_JSONL) if PL.faithful(r) is not None]
    rng = random.Random(23)
    per_model = PL.REVIEW_SIZE // len({r["model"] for r in rows})
    pick = []
    for m in sorted({r["model"] for r in rows}):
        mine = sorted((r for r in rows if r["model"] == m), key=lambda r: r["id"])
        bad = [r for r in mine if not PL.faithful(r)]
        good = [r for r in mine if PL.faithful(r)]
        chosen = rng.sample(bad, min(REVIEW_UNFAITHFUL_PER_MODEL, len(bad)))
        chosen += rng.sample(good, per_model - len(chosen))
        pick += chosen
    pick.sort(key=lambda r: hashlib.sha256(f"{r['id']}{r['model']}".encode()).hexdigest())
    out = Path(args.out)
    out.write_text(json.dumps([{"id": r["id"], "model": r["model"]} for r in pick]), "utf-8")
    print(f"{len(pick)} drafts to rate, written to {out}")
    return 0


def agreement(rows: list[dict], ratings: dict[tuple[int, str], bool]) -> dict:
    judged = [(r, ratings[(r["id"], r["model"])]) for r in rows if (r["id"], r["model"]) in ratings]
    judged = [(r, h) for r, h in judged if PL.faithful(r) is not None]
    stats = PL.agreement_stats([bool(PL.faithful(r)) for r, _ in judged], [h for _, h in judged])
    return {
        "n": stats["n"],
        "agree": stats["agree"],
        "agreement": stats["agreement"],
        "kappa": stats["kappa"],
        "judge_faithful": stats["first_faithful"],
        "human_faithful": stats["second_faithful"],
        "both_faithful": stats["both_faithful"],
        "both_unfaithful": stats["both_unfaithful"],
    }


def cmd_agreement(args) -> int:
    if not PL.RATINGS_JSONL.exists():
        print("no ratings yet: follow docs/judge-review.md and write data/judge_ratings.jsonl")
        return 1
    rows = PL._rows(PL.DRAFTS_JSONL)
    ratings = {(r["id"], r["model"]): r["faithful"] for r in PL._rows(PL.RATINGS_JSONL)}
    result = agreement(rows, ratings)
    print(json.dumps(result, indent=1))
    return 0


def cmd_spend(args) -> int:
    with PL.SPEND_CSV.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            print(row)
    return 0


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="triage-agent")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("index", help="sample training cases, embed every source, save the index")
    s.add_argument("--train", type=Path, default=TRAIN)
    s.add_argument("--cases", type=int, default=DEFAULT_CASES, help="training cases; 0 for all")
    s.set_defaults(fn=cmd_index)
    s = sub.add_parser("regulation", help="download 12 CFR part 1005 from the eCFR")
    s.set_defaults(fn=cmd_regulation)
    s = sub.add_parser("select", help="write data/agent_set.jsonl, the 100 gold complaints")
    s.set_defaults(fn=cmd_select)
    s = sub.add_parser("run", help="draft and judge; --offline replays the committed caches")
    s.add_argument("--offline", action="store_true")
    s.add_argument(
        "--check", action="store_true", help="fail if the replay differs from the commit"
    )
    s.add_argument(
        "--prompt",
        choices=[PL.V1, PL.V2],
        default=PL.V1,
        help="agent_v2 adds the verify-and-repair step and writes drafts_v2.jsonl",
    )
    s.add_argument("--models", nargs="*")
    s.add_argument("--limit", type=int, default=0)
    s.add_argument("--workers", type=int, default=4)
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("review-sample", help="pick the 30 drafts the captain rates")
    s.add_argument("--out", default="review_sample.json")
    s.set_defaults(fn=cmd_review_sample)
    s = sub.add_parser(
        "agreement", help="judge against the human ratings in data/judge_ratings.jsonl"
    )
    s.set_defaults(fn=cmd_agreement)
    s = sub.add_parser("spend")
    s.set_defaults(fn=cmd_spend)
    args = p.parse_args(argv)
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
