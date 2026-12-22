"""Verify-and-repair before delivery (task goal: an unsupported claim is repaired once or dropped,
and a draft left with no supported claim is not delivered; decision 0005 keeps the judge apart)."""

import json

import pytest

from scripted_llm import script, tool_call, verifier
from triage_copilot.agent import index as I
from triage_copilot.agent import judge as J
from triage_copilot.agent import verifier as V
from triage_copilot.agent.drafter import Drafter
from triage_copilot.agent.llm import CallLimit
from triage_copilot.cascade import model as M
from triage_copilot.demo.live import LIVE_MODEL, MAX_MODEL_CALLS, LiveService
from triage_copilot.evals import config as EC

COMPLAINT = (
    "My account was limited after I provided the requested documents and the company is "
    "holding my money without explaining when I can withdraw it."
)
HELD = "You say the company holds your money."
DEADLINE = "The company will release the funds in 5 business days."


def draft(*texts, cites=("complaint",)):
    return {
        "role": "assistant",
        "content": json.dumps(
            {
                "language": "en",
                "greeting": "Hello,",
                "claims": [{"text": t, "cites": list(cites)} for t in texts],
                "closing": "Regards",
            }
        ),
    }


def service(tmp_path, provider):
    svc = LiveService(
        I.load_index(), M.load(), 0.0, EC.load_registry(), tmp_path, provider=provider, online=False
    )
    return svc


def start(*later):
    return [tool_call("classify_complaint", {}), *later]


def test_a_draft_whose_claims_are_all_supported_is_delivered_after_one_check(tmp_path, monkeypatch):
    script(monkeypatch, start(draft(HELD, DEADLINE)))
    check = verifier([True, True])
    result = service(tmp_path, check).run(COMPLAINT)
    assert result.reply and [c["text"] for c in result.claims] == [HELD, DEADLINE]
    assert len(check.prompts) == 1
    assert result.calls == 2 + 1  # classify step, final draft, one verifier call


def test_an_unsupported_claim_is_rewritten_once_and_the_rewrite_is_verified_again(
    tmp_path, monkeypatch
):
    seen = script(
        monkeypatch, start(draft(HELD, DEADLINE), draft(HELD, "The company reviews the hold."))
    )
    check = verifier([True, False], [True, True])
    result = service(tmp_path, check).run(COMPLAINT)
    assert [c["text"] for c in result.claims] == [HELD, "The company reviews the hold."]
    assert len(check.prompts) == 2
    repair_request = json.dumps(seen[-1])
    assert DEADLINE in repair_request and "no source states the deadline" in repair_request


def test_a_claim_still_unsupported_after_the_one_repair_is_dropped_not_repaired_again(
    tmp_path, monkeypatch
):
    seen = script(
        monkeypatch,
        start(draft(HELD, DEADLINE), draft(HELD, "The company will release the funds soon.")),
    )
    check = verifier([True, False], [True, False])
    result = service(tmp_path, check).run(COMPLAINT)
    assert [c["text"] for c in result.claims] == [HELD]
    assert len(check.prompts) == 2
    assert len(seen) == 3  # classify step, first draft, the one repair


def test_a_draft_with_no_supported_claim_is_not_delivered(tmp_path, monkeypatch):
    script(monkeypatch, start(draft(DEADLINE), draft(DEADLINE)))
    result = service(tmp_path, verifier([False], [False])).run(COMPLAINT)
    assert result.reply is None
    assert result.errors == ["no claim is supported by its cited text"]


def test_a_rewrite_that_fails_the_citation_checks_leaves_the_first_draft_minus_its_bad_claims(
    tmp_path, monkeypatch
):
    bad_cite = draft(HELD, cites=("policy:9.9",))
    script(monkeypatch, start(draft(HELD, DEADLINE), bad_cite))
    check = verifier([True, False])
    result = service(tmp_path, check).run(COMPLAINT)
    assert [c["text"] for c in result.claims] == [HELD]
    assert len(check.prompts) == 1  # the invalid rewrite is never sent to the verifier


def test_a_verifier_that_gives_no_verdict_delivers_nothing(tmp_path, monkeypatch):
    script(monkeypatch, start(draft(HELD)))
    result = service(tmp_path, verifier(None)).run(COMPLAINT)
    assert result.reply is None
    assert result.errors == ["the verifier gave no usable verdict"]


def test_a_request_never_makes_more_model_calls_than_the_cap(tmp_path, monkeypatch):
    calls = script(monkeypatch, [tool_call("classify_complaint", {}, n) for n in range(50)])
    with pytest.raises(CallLimit):
        service(tmp_path, verifier([True])).run(COMPLAINT)
    assert len(calls) == MAX_MODEL_CALLS


def test_the_demo_verifies_with_gemini_the_only_key_it_has(tmp_path, monkeypatch):
    script(monkeypatch, start(draft(HELD)))
    check = verifier([True])
    service(tmp_path, check).run(COMPLAINT)
    assert check.models == [LIVE_MODEL]
    assert EC.load_registry().models[LIVE_MODEL].provider == "gemini"


def test_a_draft_that_fails_the_citation_checks_is_not_verified_but_keeps_its_tally(
    tmp_path, monkeypatch
):
    script(monkeypatch, start(draft(HELD, cites=("policy:9.9",))))
    svc = service(tmp_path, verifier([True]))
    res = Drafter(
        svc.model,
        svc.index,
        svc.embed,
        svc.cache,
        svc.runner,
        svc.budget,
        offline=False,
        classify=lambda _: {"problem": "x"},
        verifier=svc.model,
        verify_runner=svc.verify_runner,
    ).draft(COMPLAINT)
    assert not res.delivered
    assert res.verification["outcome"] == "not_reached"
    assert res.verification["verifier"] == LIVE_MODEL
    assert res.tally.calls == 4 and res.tally.cost_usd > 0  # classify, then three answers


@pytest.mark.parametrize("name", V.VERIFIER_FOR_MODEL)
def test_no_verifier_is_the_drafters_provider_or_one_of_its_judges(name):
    registry = EC.load_registry()
    draft_model = registry.models[name]
    verifier_model = V.verifier_for(draft_model, registry)
    judges = {J.judge_for(draft_model, registry).name}
    if J.cross_judge_for(draft_model, registry):
        judges.add(J.cross_judge_for(draft_model, registry).name)
    assert verifier_model.provider != draft_model.provider
    assert verifier_model.name not in judges
