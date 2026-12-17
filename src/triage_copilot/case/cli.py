"""`triage-case`: regenerate the README's case block and review links."""

from __future__ import annotations

import argparse
import sys

from triage_copilot.case import links, render
from triage_copilot.evals import config as C

README = C.ROOT / "README.md"


def cmd_render(args) -> int:
    current = README.read_text(encoding="utf-8")
    new = render.with_block(current, render.block())
    if args.check:
        if new != current:
            print(
                "README.md case block differs from results/; run `uv run triage-case render`",
                file=sys.stderr,
            )
            return 1
        print("README.md case block matches results/")
        return 0
    README.write_text(new, encoding="utf-8")
    print("README.md case block rewritten")
    return 0


def cmd_links(args) -> int:
    files = [README, *sorted((C.ROOT / "docs").rglob("*.md"))]
    problems = [p for f in files for p in links.broken(f)]
    for p in problems:
        print(p, file=sys.stderr)
    if not problems:
        print(f"{len(files)} Markdown files: every relative link and anchor resolves")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="triage-case")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="rewrite the case block of README.md from results/")
    r.add_argument("--check", action="store_true", help="fail if the README differs")
    r.set_defaults(fn=cmd_render)
    k = sub.add_parser("links", help="check relative links and anchors in README.md and docs/")
    k.set_defaults(fn=cmd_links)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
