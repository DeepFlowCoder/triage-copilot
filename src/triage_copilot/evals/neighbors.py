"""The nearest training complaints triage_v2 shows beside each complaint.

The lists are built once from local embeddings of the train split alone (`triage-cascade
neighbors`) and committed, so a replay needs neither the train split nor the embedding model. Each
list is keyed by the complaint's text, because that is all the runner is handed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from triage_copilot.evals.config import DATA

NEIGHBORS_JSON = DATA / "neighbors_v2.json"
K = 8
# One neighbour is at most 3,000 characters; eight of them would triple the prompt for no gain.
SNIPPET_CHARS = 600


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def snippet(narrative: str, limit: int = SNIPPET_CHARS) -> str:
    flat = " ".join(narrative.split())
    return flat if len(flat) <= limit else flat[:limit].rsplit(" ", 1)[0] + " ..."


@dataclass
class Neighbors:
    ids: dict[str, list[int]]  # text_key -> train ids, nearest first
    fingerprint: str
    train: Callable[[], dict[int, dict]] | None = (
        None  # train id -> record; only rendering needs it
    )
    _train: dict[int, dict] = field(default_factory=dict, repr=False)

    def render(self, text: str) -> str:
        key = text_key(text)
        if key not in self.ids:
            raise KeyError(f"no neighbours for complaint {key}: rerun `triage-cascade neighbors`")
        if not self._train:
            if self.train is None:
                raise RuntimeError("rendering neighbours needs the train split: run `make data`")
            self._train.update(self.train())
        lines = []
        for n, tid in enumerate(self.ids[key], 1):
            r = self._train[tid]
            lines.append(f'{n}. Label "{r["label"]}": """{snippet(r["narrative"])}"""')
        return "\n".join(lines)


def load(path: Path = NEIGHBORS_JSON, train: Callable[[], dict[int, dict]] | None = None):
    raw = path.read_bytes()
    obj = json.loads(raw)
    return Neighbors(obj["neighbors"], hashlib.sha256(raw).hexdigest()[:16], train)


def dump(path: Path, meta: dict, ids: dict[str, list[int]]) -> None:
    path.write_text(
        json.dumps({**meta, "neighbors": ids}, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
