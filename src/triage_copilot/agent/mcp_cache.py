"""The MCP server's caches on disk: one file per model and UTC day, deleted after 30 days.

The server masks personal data before any call, so these files hold only masked text. The cache
lets a repeated call cost nothing and seeds the spend brake (evals/budget.py), which therefore
counts the calls of the last 30 days. Naming each file by the day it was written lets expiry delete
whole files instead of rewriting one that another server process may be appending to.

Files with no day in their name are the layout of earlier versions, which cached calls on text
that was never masked; `prune` deletes them too.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from triage_copilot.agent.embed import QueryEmbedder
from triage_copilot.evals.cache import Cache, Entry

MAX_AGE_DAYS = 30
_DAY = re.compile(r"\.(\d{4}-\d{2}-\d{2})\.jsonl$")


def today() -> dt.date:
    return dt.datetime.now(dt.UTC).date()


def written_on(path: Path) -> dt.date | None:
    m = _DAY.search(path.name)
    if m is None:
        return None
    try:
        return dt.date.fromisoformat(m.group(1))
    except ValueError:
        return None


def cache_files(root: Path) -> list[Path]:
    """Every file the server's caches read or write under `root`, and nothing else there."""
    return sorted(
        [*root.glob("evals/*.jsonl"), *root.glob("agent/*.jsonl"), *root.glob("queries*.jsonl")]
    )


def prune(root: Path, on: dt.date | None = None) -> list[Path]:
    """Delete cache files written `MAX_AGE_DAYS` or more days before `on`, and undated ones.

    A file dated D holds only calls made during day D, all of them 30 days old once day D + 30
    begins; the server prunes at start and before each call, so an idle server deletes it late.
    """
    on = on or today()
    gone = []
    for path in cache_files(root):
        day = written_on(path)
        if day is None or (on - day).days >= MAX_AGE_DAYS:
            path.unlink(missing_ok=True)
            gone.append(path)
    return gone


class DailyCache(Cache):
    """Reads every file in its folder; appends each new entry to `<model>.<UTC day>.jsonl`."""

    def file_for(self, entry: Entry) -> Path:
        return self.directory / f"{entry.model}.{today().isoformat()}.jsonl"


class DailyQueries(QueryEmbedder):
    """Query vectors in `<root>/queries.<UTC day>.jsonl`, every such file read at start."""

    def __init__(self, root: Path, online: bool = True):
        self.root = root  # set before the base class reads files()
        super().__init__(None, online)

    def files(self) -> list[Path]:
        return sorted(self.root.glob("queries.*.jsonl"))

    def file(self) -> Path:
        return self.root / f"queries.{today().isoformat()}.jsonl"
