"""Build data/neighbors_v2.json: the 8 nearest training complaints of every complaint triage_v2
is run on, by cosine similarity of local embeddings. Only the train split is searched."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from triage_copilot.data.build import read_jsonl
from triage_copilot.evals import neighbors
from triage_copilot.evals.config import ROOT
from triage_copilot.evals.sets import load_set

PROCESSED = ROOT / "data" / "processed"
EMBEDDER = "intfloat/multilingual-e5-small"
MAX_TOKENS = 256
CACHE = ROOT / ".run" / "embeddings"
QUERY_SETS = ("validation", "bank", "gold")


def train_records() -> dict[int, dict]:
    return {r["id"]: r for r in read_jsonl(PROCESSED / "train.jsonl")}


def embed(texts: list[str], role: str, model_name: str = EMBEDDER) -> np.ndarray:
    """Unit-length vectors from a local open model. E5 models expect a role prefix."""
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(model_name, device="cpu")
    model.max_seq_length = MAX_TOKENS
    return model.encode(
        [f"{role}: {t}" for t in texts],
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=False,
    ).astype(np.float32)


def cached_embed(texts: list[str], role: str, model_name: str = EMBEDDER) -> np.ndarray:
    digest = hashlib.sha256("\0".join([model_name, role, *texts]).encode()).hexdigest()[:20]
    path = CACHE / f"{digest}.npy"
    if path.exists():
        return np.load(path)
    vectors = embed(texts, role, model_name)
    CACHE.mkdir(parents=True, exist_ok=True)
    np.save(path, vectors)
    return vectors


def nearest(train_vectors: np.ndarray, query_vectors: np.ndarray, k: int) -> np.ndarray:
    """Row indices of the k most similar train vectors per query, most similar first."""
    sims = query_vectors @ train_vectors.T
    top = np.argpartition(-sims, k - 1, axis=1)[:, :k]
    order = np.argsort(-np.take_along_axis(sims, top, axis=1), axis=1)
    return np.take_along_axis(top, order, axis=1)


def build(path: Path = neighbors.NEIGHBORS_JSON, k: int = neighbors.K) -> int:
    train = read_jsonl(PROCESSED / "train.jsonl")
    train_ids = [r["id"] for r in train]
    train_vectors = cached_embed([r["narrative"] for r in train], "passage")
    queries = {i.text: i for name in QUERY_SETS for i in load_set(name)}
    texts = sorted(queries)
    top = nearest(train_vectors, cached_embed(texts, "query"), k)
    ids = {
        neighbors.text_key(t): [train_ids[j] for j in row]
        for t, row in zip(texts, top, strict=True)
    }
    meta = {
        "embedder": EMBEDDER,
        "k": k,
        "searched": "train split only",
        "train_n": len(train),
        "queries": {name: len(load_set(name)) for name in QUERY_SETS},
    }
    neighbors.dump(path, meta, ids)
    return len(ids)


if __name__ == "__main__":
    print(json.dumps({"complaints": build()}))
