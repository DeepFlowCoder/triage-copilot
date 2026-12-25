"""Response cache keyed by model, prompt and complaint text.

One JSON-lines file per model under results/cache/. It is committed, so CI replays a run
without any key. The cost recorded in an entry is what the call cost when it was made; it is
the source the budget brake and results/spend.csv read.
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import asdict, dataclass
from pathlib import Path


class CacheMiss(RuntimeError):
    """Raised in offline mode when a response is not cached."""


def cache_key(model: str, prompt_id: str, text: str) -> str:
    h = hashlib.sha256()
    for part in (model, prompt_id, text):
        h.update(part.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()


@dataclass(frozen=True)
class Entry:
    key: str
    model: str
    prompt_id: str
    raw: str
    input_tokens: int
    output_tokens: int
    latency_s: float
    cost_usd: float
    finish_reason: str


class Cache:
    """`directory=None` keeps entries in memory only: no file is read or written."""

    def __init__(self, directory: Path | None):
        self.directory = directory
        self._lock = threading.Lock()
        self._entries: dict[str, Entry] = {}
        if directory is not None and directory.exists():
            for path in sorted(directory.glob("*.jsonl")):
                for line in path.read_text(encoding="utf-8").splitlines():
                    e = Entry(**json.loads(line))
                    self._entries[e.key] = e

    def get(self, key: str) -> Entry | None:
        with self._lock:
            return self._entries.get(key)

    def file_for(self, entry: Entry) -> Path | None:
        """The file `put` appends an entry to; None keeps it in memory only."""
        if self.directory is None:
            return None
        return self.directory / f"{entry.model}.jsonl"

    def put(self, entry: Entry) -> None:
        with self._lock:
            self._entries[entry.key] = entry
            path = self.file_for(entry)
            if path is None:
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(entry), sort_keys=True) + "\n")

    def entries(self, model: str | None = None) -> list[Entry]:
        with self._lock:
            return [e for e in self._entries.values() if model is None or e.model == model]
