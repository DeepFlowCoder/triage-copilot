"""Offline link review: relative links and heading anchors in the Markdown documents.

External links are checked by the `links` job in CI; this part needs no network, so it runs in
every test run.
"""

from __future__ import annotations

import re
from pathlib import Path

LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|!\[[^\]]*\]\(([^)\s]+)\)")
REF = re.compile(r"^\[[^\]]+\]:\s*(\S+)", re.M)
FENCE = re.compile(r"^```.*?^```", re.M | re.S)
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$", re.M)


def slug(heading: str) -> str:
    """GitHub's anchor for a heading: lowercase, punctuation dropped, spaces to hyphens."""
    text = re.sub(r"[`*_]", "", heading.lower())
    text = re.sub(r"[^\w\- ]", "", text)
    return text.strip().replace(" ", "-")


def anchors(markdown: str) -> set[str]:
    seen: dict[str, int] = {}
    out = set()
    for h in HEADING.findall(FENCE.sub("", markdown)):
        s = slug(h)
        n = seen.get(s, 0)
        seen[s] = n + 1
        out.add(s if n == 0 else f"{s}-{n}")
    return out


def targets(markdown: str) -> list[str]:
    body = FENCE.sub("", markdown)
    inline = [a or b for a, b in LINK.findall(body)]
    return inline + REF.findall(body)


def broken(path: Path) -> list[str]:
    """Problems with the relative links of one Markdown file; empty when all resolve."""
    problems = []
    text = path.read_text(encoding="utf-8")
    for target in targets(text):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target):  # http, https, mailto
            continue
        name, _, anchor = target.partition("#")
        dest = path if not name else (path.parent / name)
        if not dest.exists():
            problems.append(f"{path}: {target} does not exist")
        elif anchor and dest.suffix == ".md":
            if anchor not in anchors(dest.read_text(encoding="utf-8")):
                problems.append(f"{path}: {target} has no such heading")
    return problems
