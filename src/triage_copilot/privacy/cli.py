"""`triage-privacy`: measure the masking, and keep the README table equal to the measurement."""

from __future__ import annotations

import argparse
import sys

from triage_copilot.evals import config as C
from triage_copilot.privacy import evaluate

README = C.ROOT / "README.md"


def cmd_eval(args) -> int:
    from triage_copilot.privacy.mask import get_masker

    result = evaluate.run(get_masker(), seed=args.seed, limit=args.limit)
    print(evaluate.table(result))
    if args.write:
        evaluate.save(result)
        README.write_text(
            evaluate.with_block(README.read_text(encoding="utf-8"), result), encoding="utf-8"
        )
        print("results/pii_masking.json and the README table rewritten")
    return 0


def cmd_check(_args) -> int:
    current = README.read_text(encoding="utf-8")
    if evaluate.with_block(current, evaluate.load()) != current:
        print(
            "README.md masking table differs from results/pii_masking.json; "
            "run `uv run triage-privacy eval --write`",
            file=sys.stderr,
        )
        return 1
    print("README.md masking table matches results/pii_masking.json")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="triage-privacy", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("eval", help="inject fake personal data and measure the masking")
    e.add_argument("--seed", type=int, default=evaluate.synthetic.SEED)
    e.add_argument("--limit", type=int, default=None, help="first N complaints per language")
    e.add_argument("--write", action="store_true", help="save results and rewrite the README table")
    e.set_defaults(fn=cmd_eval)
    sub.add_parser("check", help="README table equals the saved result").set_defaults(fn=cmd_check)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
