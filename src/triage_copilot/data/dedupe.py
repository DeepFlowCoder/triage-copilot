"""Remove near-identical complaints (form letters) so no copy can sit on both sides of a split.

Two complaints are near copies when the word 5-gram sets of their normalized text have
Jaccard similarity >= 0.8. MinHash with banding only proposes candidate pairs; every merge is
confirmed with the exact Jaccard of the pair, so a merge never rests on a MinHash estimate.
"""

import hashlib
import random
import re
from collections.abc import Callable

SHINGLE_WORDS = 5
JACCARD_MIN = 0.8
PERMUTATIONS, BANDS, ROWS = 64, 16, 4
SEED = 1
_PRIME = 2**61 - 1

_REDACTION = re.compile(r"x{2,}")
_NON_ALNUM = re.compile(r"[^a-z0-9 ]")
_SPACES = re.compile(r"\s+")


def normalize(text: str) -> str:
    """Lowercase, drop CFPB redaction runs (XXXX) and punctuation, collapse whitespace."""
    text = _REDACTION.sub(" ", text.lower())
    return _SPACES.sub(" ", _NON_ALNUM.sub(" ", text)).strip()


def shingles(text: str) -> frozenset[int]:
    """Hashes of the word 5-grams of the normalized text (one shingle if it is shorter)."""
    words = normalize(text).split()
    grams = (" ".join(words[i : i + SHINGLE_WORDS]) for i in range(max(1, len(words) - 4)))
    return frozenset(
        int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "big") for g in grams
    )


def jaccard(a: frozenset[int], b: frozenset[int]) -> float:
    return len(a & b) / len(a | b)


def _hash_params() -> list[tuple[int, int]]:
    rnd = random.Random(SEED)
    return [(rnd.randrange(1, _PRIME), rnd.randrange(0, _PRIME)) for _ in range(PERMUTATIONS)]


def drop_near_copies(
    records: list[dict], text: Callable[[dict], str] = lambda r: r["narrative"]
) -> tuple[list[dict], list[dict]]:
    """Return (kept, removed). Within each group of near copies the oldest complaint is kept.

    Age is `(date_received, id)`; the result does not depend on the input order. Groups are
    transitive: a chain of pairs, each at Jaccard >= 0.8, forms one group.
    """
    ordered = sorted(records, key=lambda r: (r["date_received"], r["id"]))
    params = _hash_params()
    sets = [shingles(text(r)) for r in ordered]
    signatures: dict[frozenset[int], list[int]] = {}

    def signature(s: frozenset[int]) -> list[int]:
        if s not in signatures:
            signatures[s] = [min((a * x + b) % _PRIME for x in s) for a, b in params]
        return signatures[s]

    parent = list(range(len(ordered)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for band in range(BANDS):
        first_in_bucket: dict[tuple[int, ...], int] = {}
        for i, s in enumerate(sets):
            key = tuple(signature(s)[band * ROWS : (band + 1) * ROWS])
            j = first_in_bucket.setdefault(key, i)
            if j != i and find(i) != find(j) and jaccard(sets[i], sets[j]) >= JACCARD_MIN:
                parent[find(i)] = find(j)

    kept, removed, seen = [], [], set()
    for i, record in enumerate(ordered):
        root = find(i)
        (removed if root in seen else kept).append(record)
        seen.add(root)
    return kept, removed
