"""Intent (the captain's words, part clasificador): a keep-or-revert loop on local models whose
changes are kept only if the tuning fold's macro F1 improves, logged attempt by attempt, with the
confirm fold held back and the test split never opened (decision 0004). Records are real
complaints from the committed bank and validation sample; fits are small, scores are scripted
only where the test is about the loop's decision, never about a model."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from triage_copilot.cascade import cli, tracking, validation
from triage_copilot.cascade import experiments as E
from triage_copilot.cascade import model as M
from triage_copilot.data.build import read_jsonl
from triage_copilot.evals import config as C


def test_a_complaint_is_always_in_the_same_fold_whatever_the_file_order():
    sample = validation.load_sample()
    tuning, confirm = E.split_folds(sample)
    again_t, again_c = E.split_folds(list(reversed(sample)))
    assert {r["id"] for r in tuning} == {r["id"] for r in again_t}
    assert {r["id"] for r in confirm} == {r["id"] for r in again_c}
    assert not {r["id"] for r in tuning} & {r["id"] for r in confirm}
    assert len(tuning) + len(confirm) == len(sample)
    assert 0.4 < len(tuning) / len(sample) < 0.6


def scripted(table):
    """Scores by what the spec changed; the loop is the thing under test, not the model."""

    def evaluate(spec):
        return E.Score(*table[(spec.class_weight, spec.word_ngrams, spec.alpha)])

    return evaluate


def test_a_change_is_kept_only_when_tuning_macro_f1_improves_and_the_next_builds_on_the_best():
    changes = [
        E.Change("balanced", lambda s: replace(s, class_weight="balanced")),
        E.Change("trigrams", lambda s: replace(s, word_ngrams=(1, 3))),
        E.Change("alpha 2", lambda s: replace(s, alpha=2.0)),
    ]
    start = M.Spec()
    scores = {
        (None, (1, 2), 1.0): (0.300, 0.50, 1.6),
        ("balanced", (1, 2), 1.0): (0.340, 0.45, 1.7),  # better macro F1, worse accuracy: kept
        ("balanced", (1, 3), 1.0): (0.335, 0.46, 1.7),  # worse than the kept one: reverted
        ("balanced", (1, 2), 2.0): (0.341, 0.45, 1.7),  # +0.001 over 0.340: kept
    }
    seen = []
    best, score, attempts = E.run_loop(start, changes, scripted(scores), 10, seen.append)
    assert [a.kept for a in attempts] == [True, False, True]
    # The trigram attempt started from the balanced spec; the alpha attempt skipped the trigram.
    assert attempts[1].spec == replace(start, class_weight="balanced", word_ngrams=(1, 3))
    assert best == replace(start, class_weight="balanced", alpha=2.0)
    assert score.macro_f1 == pytest.approx(0.341) and len(seen) == 3


def test_a_gain_below_the_noise_floor_is_not_kept():
    changes = [E.Change("alpha 2", lambda s: replace(s, alpha=2.0))]
    scores = {(None, (1, 2), 1.0): (0.3000, 0.5, 1.6), (None, (1, 2), 2.0): (0.30001, 0.5, 1.6)}
    best, _, attempts = E.run_loop(M.Spec(), changes, scripted(scores), 10)
    assert best == M.Spec() and not attempts[0].kept


def test_the_loop_stops_at_the_iteration_cap():
    changes = [E.Change(f"alpha {a}", lambda s, a=a: replace(s, alpha=a)) for a in (2, 3, 4, 5)]
    scores = {(None, (1, 2), a): (0.3 + a / 100, 0.5, 1.6) for a in (1.0, 2, 3, 4, 5)}
    _, _, attempts = E.run_loop(M.Spec(), changes, scripted(scores), 2)
    assert [a.change for a in attempts] == ["alpha 2", "alpha 3"]


def test_spec_round_trips_through_json_because_the_best_spec_is_stored_as_json():
    spec = M.Spec(word_ngrams=(1, 3), char_ngrams=(3, 5), class_weight="balanced", alpha=0.5)
    assert M.Spec.from_json(json.loads(json.dumps(spec.to_json()))) == spec


def test_every_attempt_is_logged_kept_or_not_and_the_test_split_is_never_opened(
    tmp_path, monkeypatch
):
    """Runs the real command on real complaints. The processed folder holds train and
    validation only, so any read of test.jsonl would fail the run."""
    bank = read_jsonl(C.DATA / "bank.jsonl")
    sample = validation.load_sample()
    processed = tmp_path / "processed"
    processed.mkdir()
    (processed / "train.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in bank[:1200]), encoding="utf-8"
    )
    pool = [{**r, "id": 9_000_000 + i} for i, r in enumerate(bank[1200:1700])]
    (processed / "validation.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in [*pool, *sample]), encoding="utf-8"
    )
    real_open = Path.open

    def guarded_open(path, *a, **k):
        # read_text and read_bytes go through Path.open, so one guard covers every way in.
        if path.name in ("bank.jsonl", "test.jsonl"):
            raise AssertionError(f"the loop opened {path.name}")
        return real_open(path, *a, **k)

    monkeypatch.setattr(Path, "open", guarded_open)
    monkeypatch.setattr(cli, "PROCESSED", processed)
    monkeypatch.setattr(E, "EXPERIMENTS_JSONL", tmp_path / "experiments.jsonl")
    monkeypatch.setattr(E, "BEST_JSON", tmp_path / "best.json")
    monkeypatch.setattr(tracking, "TRACKING_URI", f"sqlite:///{tmp_path / 'mlflow.db'}")
    monkeypatch.setattr(E, "CHANGES", E.CHANGES[:2])

    assert cli.main(["experiment", "--max-iterations", "2"]) == 0

    rows = E.read(tmp_path / "experiments.jsonl")
    attempts = [r for r in rows if "final" not in r]
    assert [r["iteration"] for r in attempts] == [1, 2]
    assert all(isinstance(r["kept"], bool) and r["tuning_macro_f1"] > 0 for r in attempts)
    best = json.loads((tmp_path / "best.json").read_text(encoding="utf-8"))
    assert best["run"] == attempts[0]["run"] and best["tuning_n"] + best["confirm_n"] == 500
    from mlflow import MlflowClient

    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    client = MlflowClient(uri, uri)
    experiment = client.get_experiment_by_name(tracking.EXPERIMENTS)
    assert len(client.search_runs([experiment.experiment_id])) == 2
