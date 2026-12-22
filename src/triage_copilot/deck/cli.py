"""`triage-deck`: build the presentation from results/ and keep the post drafts in step."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from triage_copilot.deck import build, facts, posts
from triage_copilot.evals import config as C


def cmd_build(args) -> int:
    fx = facts.load()
    made = build.build(fx, Path(args.out), jobs=args.jobs, png=not args.no_png)
    print(f"{len(made)} files under {args.out}")
    return 0


def cmd_posts(args) -> int:
    fx = facts.load()
    out = posts.render_all(fx)
    stale = [
        p for p, text in out.items() if not p.exists() or p.read_text(encoding="utf-8") != text
    ]
    if args.check:
        for p in stale:
            print(
                f"{p.relative_to(C.ROOT)} differs from results/; run `uv run triage-deck posts`",
                file=sys.stderr,
            )
        if not stale:
            print("docs/social drafts match results/")
        return 1 if stale else 0
    for p, text in out.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    print(f"{len(out)} post drafts written")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="triage-deck")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="render HTML, PDF and PNG files into a folder")
    b.add_argument("--out", default="site/presentation")
    b.add_argument("--jobs", type=int, default=4)
    b.add_argument("--no-png", action="store_true", help="skip screenshots (HTML and PDF only)")
    b.set_defaults(fn=cmd_build)
    p = sub.add_parser("posts", help="rewrite docs/social from results/")
    p.add_argument("--check", action="store_true", help="fail if the drafts differ")
    p.set_defaults(fn=cmd_posts)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
