"""`triage-privacy`: measure the masking, and keep its table in the technical reference equal."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from triage_copilot.evals import config as C
from triage_copilot.privacy import evaluate, gliner_eval, independent, report

TECH_REF = C.TECH_REF


def cmd_eval(args) -> int:
    from triage_copilot.privacy.mask import get_masker

    problem = independent.pinned_problem()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    result = evaluate.measure(get_masker(), seed=args.seed, limit=args.limit)
    print(report.block(result))
    if args.write:
        evaluate.save(result)
        TECH_REF.write_text(
            report.with_block(TECH_REF.read_text(encoding="utf-8"), result), encoding="utf-8"
        )
        print("results/pii_masking.json and the technical reference table rewritten")
        print("run `uv run triage-deck posts` to rewrite docs/social/pii.md")
    return 0


def cmd_gliner_eval(args) -> int:
    problem = independent.pinned_problem()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    try:
        result = gliner_eval.measure()
    except gliner_eval.gliner.GlinerUnavailable as exc:
        print(exc, file=sys.stderr)
        return 1
    default = evaluate.load()
    print(gliner_eval.block(result, default))
    if args.write:
        gliner_eval.save(result)
        TECH_REF.write_text(
            gliner_eval.with_block(TECH_REF.read_text(encoding="utf-8"), result, default),
            encoding="utf-8",
        )
        print("results/pii_masking_gliner.json and its technical reference row rewritten")
    return 0


def cmd_build_independent(args) -> int:
    entry = independent.build(args.raw)
    independent.pin(C.DATA / "MANIFEST.json", entry)
    print(
        f"{entry['file']}: {entry['rows']} rows, sha256 {entry['sha256']}, pinned in the manifest"
    )
    return 0


def cmd_check(args) -> int:
    problem = independent.pinned_problem()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    saved = evaluate.load()
    if not args.saved_only:
        from triage_copilot.privacy.mask import get_masker

        if evaluate.measure(get_masker(), seed=saved["smoke"]["seed"]) != saved:
            print(
                "results/pii_masking.json differs from a fresh measurement; "
                "run `uv run triage-privacy eval --write`",
                file=sys.stderr,
            )
            return 1
    current = TECH_REF.read_text(encoding="utf-8")
    if report.with_block(current, saved) != current:
        print(
            "docs/technical-reference.md masking table differs from results/pii_masking.json; "
            "run `uv run triage-privacy eval --write`",
            file=sys.stderr,
        )
        return 1
    if gliner_eval.RESULT.exists():
        gliner_saved = gliner_eval.load()
        if gliner_eval.with_block(current, gliner_saved, saved) != current:
            print(
                "docs/technical-reference.md GLiNER row differs from "
                "results/pii_masking_gliner.json; "
                "run `uv run --group gliner triage-privacy gliner-eval --write`",
                file=sys.stderr,
            )
            return 1
    print(
        "independent set matches its pin; the technical reference masking tables match the results"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="triage-privacy", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser(
        "eval", help="measure the masking on the independent set and on injected fake data"
    )
    e.add_argument("--seed", type=int, default=evaluate.synthetic.SEED)
    e.add_argument("--limit", type=int, default=None, help="first N complaints per language")
    e.add_argument(
        "--write",
        action="store_true",
        help="save results and rewrite the technical reference table",
    )
    e.set_defaults(fn=cmd_eval)
    g = sub.add_parser(
        "gliner-eval",
        help="measure the optional GLiNER recognizer (downloads about 1.1 GB on first use)",
    )
    g.add_argument(
        "--write",
        action="store_true",
        help="save the result and rewrite its technical reference row",
    )
    g.set_defaults(fn=cmd_gliner_eval)
    b = sub.add_parser(
        "build-independent", help="rebuild the independent set from its pinned public source"
    )
    b.add_argument("--raw", type=Path, default=C.ROOT / "data/raw/pii", help="download folder")
    b.set_defaults(fn=cmd_build_independent)
    c = sub.add_parser(
        "check", help="a fresh measurement and the technical reference table equal the saved result"
    )
    c.add_argument("--saved-only", action="store_true", help="skip the fresh measurement")
    c.set_defaults(fn=cmd_check)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
