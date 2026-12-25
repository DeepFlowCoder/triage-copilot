"""Gemini embeddings through LiteLLM, with a committed cache of query vectors.

Document vectors live in the index. Query vectors are cached by model and text, so the agent
replays offline: CI embeds nothing and needs no key.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path

import numpy as np

from triage_copilot import telemetry
from triage_copilot.evals.config import DATA

EMBED_MODEL = "gemini/gemini-embedding-001"
# Gemini embeddings are trained to be cut to a shorter prefix; 768 keeps the committed index small.
DIMENSIONS = 768
INDEX_DIR = DATA / "index"
QUERY_CACHE = INDEX_DIR / "queries.jsonl"
# One request carries many texts; the free tier counts requests and tokens per minute.
BATCH = 50
MIN_INTERVAL_S = 1.0


class EmbedMiss(RuntimeError):
    """Offline mode and the text has no cached vector."""


def _normalize(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.where(norms == 0, 1, norms)


def _key(text: str) -> str:
    return hashlib.sha256(f"{EMBED_MODEL}\0{DIMENSIONS}\0{text}".encode()).hexdigest()


def _call(texts: list[str]) -> np.ndarray:
    import litellm

    started = time.perf_counter()
    with telemetry.llm_span(EMBED_MODEL, "embedding") as span:
        resp = litellm.embedding(
            model=EMBED_MODEL, input=texts, dimensions=DIMENSIONS, num_retries=4, timeout=120
        )
        # Embedding prices are not in config/prices.yaml, so the cost is recorded as 0.
        telemetry.record_usage(
            span, int(resp.usage.prompt_tokens), 0, 0.0, time.perf_counter() - started
        )
    return _normalize(np.array([d["embedding"] for d in resp.data], dtype=np.float32))


def embed_documents(texts: list[str], progress=None) -> np.ndarray:
    out = []
    for start in range(0, len(texts), BATCH):
        began = time.monotonic()
        out.append(_call(texts[start : start + BATCH]))
        if progress:
            progress(start + BATCH, len(texts))
        wait = MIN_INTERVAL_S - (time.monotonic() - began)
        if wait > 0:
            time.sleep(wait)
    return np.vstack(out) if out else np.zeros((0, DIMENSIONS), dtype=np.float32)


class QueryEmbedder:
    """Query vectors from the cache; `online=False` makes a cache miss an error.

    `path=None` keeps the vectors in memory only: no file is read or written.
    """

    def __init__(self, path: Path | None = QUERY_CACHE, online: bool = True):
        self.path = path
        self.online = online
        self._lock = threading.Lock()
        self._vectors: dict[str, np.ndarray] = {}
        for cached in self.files():
            for line in cached.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                self._vectors[row["key"]] = np.array(row["v"], dtype=np.float32)

    def files(self) -> list[Path]:
        """The cache files read at start."""
        return [self.path] if self.path is not None and self.path.exists() else []

    def file(self) -> Path | None:
        """The file a new vector is appended to; None keeps it in memory only."""
        return self.path

    def __call__(self, text: str) -> np.ndarray:
        key = _key(text)
        with self._lock:
            hit = self._vectors.get(key)
        if hit is not None:
            return hit
        if not self.online:
            raise EmbedMiss(f"no cached embedding for query {text[:60]!r}")
        # Round before use, not only before saving: a replay reads the rounded vector, and the
        # search scores must come out identical or a recorded request no longer matches.
        vec = np.array([round(float(x), 5) for x in _call([text])[0]], dtype=np.float32)
        with self._lock:
            self._vectors[key] = vec
            target = self.file()
            if target is not None:
                target.parent.mkdir(parents=True, exist_ok=True)
                row = {"key": key, "v": [float(x) for x in vec]}
                with target.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
        return vec
