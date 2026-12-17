"""The local vector index: document vectors in one array, documents in the corpus files."""

from __future__ import annotations

import json
import random
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from triage_copilot.agent import corpus as C
from triage_copilot.agent.embed import INDEX_DIR, QueryEmbedder, embed_documents
from triage_copilot.data.pii import find_pii

VECTORS_NPZ = INDEX_DIR / "vectors.npz"
CASE_SEED = 11
MIN_CHARS, MAX_CHARS = 100, 3000
# What an index entry embeds: the document body plus its title, so a regulation paragraph is
# findable by its section name.
EMBED_CHARS = 2000


def embed_text(doc: C.Doc) -> str:
    return f"{doc.title}\n{doc.text}"[:EMBED_CHARS]


@dataclass(frozen=True)
class Hit:
    doc: C.Doc
    score: float


class Index:
    def __init__(self, docs: list[C.Doc], vectors: np.ndarray):
        if len(docs) != len(vectors):
            raise ValueError(f"{len(docs)} documents but {len(vectors)} vectors")
        self.docs = docs
        self.vectors = vectors.astype(np.float32)
        self.by_id = {d.id: d for d in docs}
        self._rows = {k: [i for i, d in enumerate(docs) if d.kind == k] for k in C.KINDS}

    def search(self, query: np.ndarray, kind: str, k: int = 5) -> list[Hit]:
        rows = self._rows[kind]
        if not rows:
            return []
        # float64: float32 sums differ by platform and BLAS, and a score shown to the model at three
        # decimals is part of the cached request key.
        scores = self.vectors[rows].astype(np.float64) @ query.astype(np.float64)
        order = np.argsort(-scores, kind="stable")[:k]
        return [Hit(self.docs[rows[i]], float(scores[i])) for i in order]

    def __contains__(self, doc_id: str) -> bool:
        return doc_id in self.by_id


class RemoteCases(Protocol):
    """Case search that runs outside the process, such as BigQuery VECTOR_SEARCH."""

    def search(self, query: np.ndarray, k: int) -> list[tuple[str, float]]:
        """Ids of the `k` nearest cases with their cosine similarity, best first."""
        ...


class HybridIndex(Index):
    """The local index with case search sent to `remote`; Regulation E and policy stay local.

    Documents still come from the committed corpus files, so the ids the remote returns must be
    among them; a draft may cite only ids that exist here.
    """

    def __init__(self, local: Index, remote: RemoteCases):
        super().__init__(local.docs, local.vectors)
        self.remote = remote

    def search(self, query: np.ndarray, kind: str, k: int = 5) -> list[Hit]:
        if kind != C.CASE:
            return super().search(query, kind, k)
        hits = []
        for doc_id, score in self.remote.search(query, k):
            if doc_id not in self.by_id:
                raise ValueError(f"the remote index returned {doc_id}, which is not in the corpus")
            hits.append(Hit(self.by_id[doc_id], score))
        return hits


def load_docs() -> list[C.Doc]:
    return C.read_docs(C.CASES_JSONL) + C.load_static()


def load_index(vectors_path: Path = VECTORS_NPZ) -> Index:
    """Read the committed index; the ids saved with the vectors must match the corpus files."""
    docs = load_docs()
    saved = np.load(vectors_path, allow_pickle=False)
    ids = [str(i) for i in saved["ids"]]
    if ids != [d.id for d in docs]:
        raise ValueError("data/index/vectors.npz does not match the corpus files; run `index`")
    return Index(docs, saved["vectors"])


def save_index(docs: list[C.Doc], vectors: np.ndarray, path: Path = VECTORS_NPZ) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path, ids=np.array([d.id for d in docs]), vectors=vectors.astype(np.float16)
    )


def sample_cases(train_path: Path, n: int) -> list[C.Doc]:
    """`n` training complaints stratified by label (all of them when n is 0), no personal data."""
    by_label: dict[str, list[dict]] = defaultdict(list)
    with train_path.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if MIN_CHARS <= len(r["narrative"]) <= MAX_CHARS and not find_pii(r["narrative"]):
                by_label[r["label"]].append(r)
    rng = random.Random(CASE_SEED)
    chosen: list[dict] = []
    total = sum(len(v) for v in by_label.values())
    for label in sorted(by_label):
        rows = sorted(by_label[label], key=lambda r: r["id"])
        take = len(rows) if n == 0 else max(1, round(n * len(rows) / total))
        chosen.extend(rng.sample(rows, min(take, len(rows))))
    chosen.sort(key=lambda r: r["id"])
    return [C.case_doc(r) for r in chosen]


def build_index(train_path: Path, n_cases: int, progress=None) -> Index:
    cases = sample_cases(train_path, n_cases)
    C.write_docs(C.CASES_JSONL, cases)
    docs = load_docs()
    vectors = embed_documents([embed_text(d) for d in docs], progress)
    save_index(docs, vectors)
    return Index(docs, vectors)


__all__ = ["Hit", "Index", "QueryEmbedder", "build_index", "load_index"]
