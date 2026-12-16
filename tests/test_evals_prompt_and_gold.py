"""Intent: answers must follow the JSON schema (problem, product, confidence, reason) and gold
candidates are flagged where the CFPB label is not the majority of 3 providers, as the project
owner asked."""

import json

import pytest

from triage_copilot.evals import config as C
from triage_copilot.evals import prompt as P
from triage_copilot.evals.gold import flag_candidates, majority
from triage_copilot.evals.sets import Item

PROBLEMS, PRODS = C.labels(), P.products()
GOOD = {"problem": PROBLEMS[0], "product": PRODS[0], "confidence": 0.7, "reason": "Said so."}


def parse(obj):
    raw = obj if isinstance(obj, str) else json.dumps(obj)
    return P.parse_answer(raw, PROBLEMS, PRODS)


def test_valid_answer_parses_with_or_without_a_markdown_fence():
    assert parse(GOOD).problem == PROBLEMS[0]
    assert parse("```json\n" + json.dumps(GOOD) + "\n```").confidence == 0.7


@pytest.mark.parametrize(
    "bad",
    [
        {**GOOD, "problem": "Made up"},
        {**GOOD, "product": "Made up"},
        {**GOOD, "confidence": 1.5},
        {**GOOD, "confidence": True},
        {**GOOD, "reason": " "},
        {k: v for k, v in GOOD.items() if k != "reason"},
        "Sure! " + json.dumps(GOOD),
        "[]",
        "",
    ],
)
def test_invalid_answers_are_rejected(bad):
    assert parse(bad) is None


def test_render_keeps_braces_in_complaints():
    out = P.render("my card {XXXX} was charged", PROBLEMS, PRODS)
    assert "my card {XXXX} was charged" in out and "{problems}" not in out


def test_majority_needs_two_agreeing_valid_votes():
    assert majority(["a", "a", "b"]) == "a"
    assert majority(["a", "b", "c"]) is None
    assert majority(["a", None, "b"]) is None
    assert majority([None, "a", "a"]) == "a"


def test_flags_disagreement_and_no_majority_but_not_agreement():
    items = [
        Item(1, "t", "Fraud or scam", "gold"),
        Item(2, "t", "Other", "gold"),
        Item(3, "t", "Other", "gold"),
    ]
    preds = {
        "m1": {"1": "Fraud or scam", "2": "Fraud or scam", "3": "Other"},
        "m2": {"1": "Fraud or scam", "2": "Fraud or scam", "3": "Fraud or scam"},
        "m3": {"1": "Other", "2": "Other service problem", "3": "Unexpected or other fees"},
    }
    flags = {f["id"]: f["reason"] for f in flag_candidates(items, preds)}
    assert flags == {2: "disagrees", 3: "no_majority"}


def test_translation_with_personal_data_is_not_written(tmp_path):
    from triage_copilot.evals.budget import Budget
    from triage_copilot.evals.cache import Cache
    from triage_copilot.evals.gold import translate_gold
    from triage_copilot.evals.providers import Completion
    from triage_copilot.evals.runner import Runner

    registry = C.load_registry()
    cache = Cache(tmp_path / "c")
    leaked = "Escríbame a maria.lopez@example.com sobre mi transferencia."

    def provider(model, prompt, max_tokens):
        return Completion(leaked, 10, 10, 0.1, "stop")

    runner = Runner(cache, Budget(registry, cache), provider, PROBLEMS, PRODS, workers=1)
    with pytest.raises(RuntimeError, match="personal data"):
        translate_gold(runner, registry.models["gemini-3.1-flash-lite"])
