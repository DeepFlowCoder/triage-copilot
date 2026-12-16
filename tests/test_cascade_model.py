"""Intent (plan piece 3, the captain's words): a TF-IDF logistic regression calibrated on
validation and registered in MLflow; the threshold is chosen on validation complaints, never test;
and with confidence at or above the threshold no provider is called. Records are real complaints
from the committed bank and validation sample; providers are scripted, so no key is used."""

import itertools
import json
from pathlib import Path

import numpy as np
import pytest

from triage_copilot.cascade import model as M
from triage_copilot.cascade import tracking, validation
from triage_copilot.cascade.router import Router
from triage_copilot.data.build import read_jsonl, split_of
from triage_copilot.data.dedupe import JACCARD_MIN, jaccard, shingles
from triage_copilot.data.pii import find_pii
from triage_copilot.evals import config as C
from triage_copilot.evals import prompt as P
from triage_copilot.evals.budget import Budget
from triage_copilot.evals.cache import Cache
from triage_copilot.evals.providers import Completion
from triage_copilot.evals.runner import Runner
from triage_copilot.evals.sets import load_set

REGISTRY = C.load_registry()
LLM = REGISTRY.models["gemini-3.1-flash-lite"]
RESULTS = Path(C.RESULTS)
THRESHOLD = 0.6


class Scripted:
    def __init__(self):
        self.calls = 0

    def __call__(self, model, prompt, max_tokens):
        self.calls += 1
        raw = {"problem": "Other", "product": P.products()[0], "confidence": 0.5, "reason": "x"}
        return Completion(json.dumps(raw), 300, 40, 0.5, "stop")


class Forbidden:
    def __call__(self, model, prompt, max_tokens):
        raise AssertionError("a provider was called")


def router(tmp_path, provider):
    cache = Cache(tmp_path / "cache")
    runner = Runner(cache, Budget(REGISTRY, cache), provider, C.labels(), P.products(), workers=1)
    return Router(M.load(), THRESHOLD, LLM, runner), runner


@pytest.fixture(scope="module")
def bank_confidence():
    items = load_set("bank")
    pred = M.load().predict([i.text for i in items])
    return items, pred


def test_committed_model_is_the_one_the_results_describe():
    described = json.loads((RESULTS / "cascade_model.json").read_text(encoding="utf-8"))
    assert M.file_sha256(M.MODEL_PATH) == described["sha256"]


def test_confidence_at_or_above_the_threshold_calls_no_provider(tmp_path, bank_confidence):
    items, pred = bank_confidence
    sure = [i for i, c in zip(items, pred.confidence, strict=True) if c >= THRESHOLD][:25]
    assert len(sure) == 25
    r, runner = router(tmp_path, Forbidden())
    routed = [r.route(i.text) for i in sure]
    assert {x.source for x in routed} == {"local"}
    assert runner.calls == 0 and all(x.cost_usd == 0.0 for x in routed)


def test_confidence_below_the_threshold_asks_the_llm_once_per_complaint(tmp_path, bank_confidence):
    items, pred = bank_confidence
    unsure = [i for i, c in zip(items, pred.confidence, strict=True) if c < THRESHOLD][:5]
    provider = Scripted()
    r, _ = router(tmp_path, provider)
    routed = [r.route(i.text) for i in unsure]
    assert {x.source for x in routed} == {"llm"} and provider.calls == 5
    assert all(x.label == "Other" and x.cost_usd > 0 for x in routed)


def test_calibrated_probabilities_are_a_distribution_over_the_twelve_labels(bank_confidence):
    items, _ = bank_confidence
    proba = M.load().probabilities([i.text for i in items[:50]])
    assert proba.shape == (50, 12)
    assert np.allclose(proba.sum(axis=1), 1.0)
    assert set(M.load().classes) == set(C.labels())


def test_fit_save_load_and_register_in_mlflow(tmp_path):
    records = read_jsonl(C.DATA / "bank.jsonl")
    model = M.fit(records[:1500], records[1500:], alpha=M.ALPHA)
    path = tmp_path / "m.joblib"
    sha = M.save(model, path)
    texts = [r["narrative"] for r in records[1500:1520]]
    assert M.load(path).predict(texts).labels == model.predict(texts).labels
    assert sha == M.file_sha256(path)

    info = tracking.register(
        model,
        {"alpha": M.ALPHA},
        {"sample_accuracy": 0.5},
        tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        artifact_root=tmp_path / "artifacts",
    )
    from mlflow import MlflowClient

    client = MlflowClient(info["tracking_uri"], info["tracking_uri"])
    versions = client.search_model_versions(f"name='{tracking.REGISTERED_MODEL}'")
    assert [int(v.version) for v in versions] == [1] and versions[0].run_id == info["run_id"]
    assert client.get_run(info["run_id"]).data.metrics["sample_accuracy"] == 0.5


def test_validation_sample_is_clean_validation_complaints_without_copies():
    sample = validation.load_sample()
    assert validation.SAMPLE_DRAWN - 10 <= len(sample) <= validation.SAMPLE_DRAWN
    assert len({r["id"] for r in sample}) == len(sample)
    for r in sample:
        assert split_of(r["date_received"]) == "validation"
        assert not r["date_received"].startswith(
            "2025-01"
        )  # January 2025 is left out of validation
        assert find_pii(r["narrative"]) == []
        assert r["company"] and r["company_response"]
    sets = [shingles(r["narrative"]) for r in sample]
    copies = [
        (i, j)
        for (i, a), (j, b) in itertools.combinations(enumerate(sets), 2)
        if jaccard(a, b) >= JACCARD_MIN
    ]
    assert copies == []


def test_validation_sample_shares_no_complaint_with_the_test_sets():
    sample_ids = {r["id"] for r in validation.load_sample()}
    test_ids = {
        r["id"]
        for name in ("bank", "gold_candidates")
        for r in read_jsonl(C.DATA / f"{name}.jsonl")
    }
    assert sample_ids.isdisjoint(test_ids)


def test_calibration_set_excludes_the_threshold_sample():
    val = [{"id": i} for i in range(10)]
    sample = [{"id": 3}, {"id": 7}]
    rest = validation.split_calibration(val, sample)
    assert [r["id"] for r in rest] == [0, 1, 2, 4, 5, 6, 8, 9]
