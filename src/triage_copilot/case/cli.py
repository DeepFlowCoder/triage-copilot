"""`triage-case`: regenerate the README's case blocks and the video script, and review links."""

from __future__ import annotations

import argparse
import sys

from triage_copilot.case import links, render, video
from triage_copilot.evals import config as C

README = C.ROOT / "README.md"


def rendered() -> dict:
    """Each generated document and the text `render` would write to it."""
    d = render.inputs()
    return {
        README: render.readme(README.read_text(encoding="utf-8"), src=d),
        video.PATH: video.script(d),
    }


def cmd_render(args) -> int:
    out = rendered()
    stale = [p for p, text in out.items() if not p.exists() or p.read_text("utf-8") != text]
    if args.check:
        for p in stale:
            print(
                f"{p.relative_to(C.ROOT)} differs from results/; run `uv run triage-case render`",
                file=sys.stderr,
            )
        if not stale:
            print("README.md case blocks and docs/video-script.md match results/")
        return 1 if stale else 0
    for p, text in out.items():
        p.write_text(text, encoding="utf-8")
    print("README.md case blocks and docs/video-script.md rewritten")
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
    r = sub.add_parser(
        "render", help="rewrite the case blocks of README.md and docs/video-script.md from results/"
    )
    r.add_argument("--check", action="store_true", help="fail if either file differs")
    r.set_defaults(fn=cmd_render)
    k = sub.add_parser("links", help="check relative links and anchors in README.md and docs/")
    k.set_defaults(fn=cmd_links)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
