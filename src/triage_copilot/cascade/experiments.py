"""The keep-or-revert loop: one change at a time to the local model, kept only if it helps.

Complaints in validation but outside the committed threshold sample are split into a tuning fold
and a confirm fold. Every attempt is fitted on the train split and scored on the tuning fold; it is
kept only when that fold's macro F1 beats the best so far. The confirm fold is read twice, once for
the starting model and once for the final one, so a run of lucky keeps shows up as a drop there.
The test split is never opened here: choosing on it would void decision 0004.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from triage_copilot.cascade.model import Spec
from triage_copilot.evals.config import RESULTS

EXPERIMENTS_JSONL = RESULTS / "experiments.jsonl"
BEST_JSON = RESULTS / "experiments_best.json"
FOLD_SEED = "20260822"
DEFAULT_CAP = 12
# Sampling noise on a fold of about 8,000 complaints dwarfs a change in the fifth decimal.
MIN_GAIN = 1e-4


@dataclass(frozen=True)
class Score:
    macro_f1: float
    accuracy: float
    log_loss: float


@dataclass(frozen=True)
class Change:
    name: str  # what this attempt changes, in words
    apply: Callable[[Spec], Spec]


# One thing each, in the order they are tried. A later change is applied to the best spec so far.
CHANGES: tuple[Change, ...] = (
    Change("class weights balanced", lambda s: replace(s, class_weight="balanced")),
    Change("word n-grams 1 to 3", lambda s: replace(s, word_ngrams=(1, 3))),
    Change("add character n-grams 3 to 5", lambda s: replace(s, char_ngrams=(3, 5))),
    Change("alpha 0.5", lambda s: replace(s, alpha=0.5)),
    Change("alpha 2.0", lambda s: replace(s, alpha=2.0)),
    Change("min_df 2", lambda s: replace(s, min_df=2)),
    Change("max_features 200000", lambda s: replace(s, max_features=200_000)),
    Change("word n-grams 1 only", lambda s: replace(s, word_ngrams=(1, 1))),
    Change("raw term frequency", lambda s: replace(s, sublinear=False)),
)


def split_folds(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Tuning and confirm folds: the same complaint always lands in the same fold, whatever the
    file order, because the side is decided by a hash of its id."""
    tuning, confirm = [], []
    for r in records:
        side = hashlib.sha256(f"{FOLD_SEED}:{r['id']}".encode()).digest()[0] & 1
        (confirm if side else tuning).append(r)
    return tuning, confirm


Evaluate = Callable[[Spec], Score]


@dataclass(frozen=True)
class Attempt:
    iteration: int
    change: str
    spec: Spec
    score: Score
    best_before: float
    kept: bool
    seconds: float


def run_loop(
    start: Spec,
    changes: Iterable[Change],
    evaluate: Evaluate,
    cap: int,
    on_attempt: Callable[[Attempt], None] = lambda a: None,
) -> tuple[Spec, Score, list[Attempt]]:
    """Try up to `cap` changes in order; each is applied to the best spec so far."""
    best, best_score = start, evaluate(start)
    attempts = []
    for i, change in enumerate(changes, 1):
        if i > cap:
            break
        candidate = change.apply(best)
        started = time.perf_counter()
        score = evaluate(candidate)
        kept = score.macro_f1 > best_score.macro_f1 + MIN_GAIN
        attempt = Attempt(
            i,
            change.name,
            candidate,
            score,
            best_score.macro_f1,
            kept,
            time.perf_counter() - started,
        )
        attempts.append(attempt)
        on_attempt(attempt)
        if kept:
            best, best_score = candidate, score
    return best, best_score, attempts


def attempt_record(run: str, a: Attempt) -> dict:
    return {
        "run": run,
        "iteration": a.iteration,
        "change": a.change,
        "spec": a.spec.to_json(),
        "tuning_macro_f1": round(a.score.macro_f1, 5),
        "tuning_accuracy": round(a.score.accuracy, 5),
        "tuning_log_loss": round(a.score.log_loss, 5),
        "best_before": round(a.best_before, 5),
        "kept": a.kept,
        "seconds": round(a.seconds, 1),
    }


def append(path: Path, rows: list[dict]) -> None:
    with path.open("a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, sort_keys=True) + "\n")


def read(path: Path = EXPERIMENTS_JSONL) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def evaluate_on(train: list[dict], fold: list[dict]) -> Evaluate:
    """Fit a spec on `train`, score it on `fold`. Imports are local: the loop's tests never fit."""
    from sklearn.metrics import accuracy_score, f1_score, log_loss

    from triage_copilot.cascade.model import pipeline

    texts, labels = [r["narrative"] for r in train], [r["label"] for r in train]
    fold_texts, truth = [r["narrative"] for r in fold], [r["label"] for r in fold]

    def evaluate(spec: Spec) -> Score:
        fitted = pipeline(spec).fit(texts, labels)
        proba = fitted.predict_proba(fold_texts)
        pred = fitted.classes_[proba.argmax(axis=1)]
        return Score(
            float(f1_score(truth, pred, average="macro")),
            float(accuracy_score(truth, pred)),
            float(log_loss(truth, proba, labels=fitted.classes_)),
        )

    return evaluate
