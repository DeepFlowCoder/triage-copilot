"""The faithfulness judge's answers (goal: faithfulness judged by a model of another provider)."""

from triage_copilot.agent import judge as J
from triage_copilot.evals import config as EC

GOOD = (
    '{"verdicts": [{"claim": 1, "supported": true, "note": "stated in 2.2"}, '
    '{"claim": 2, "supported": false, "note": "no deadline cited"}]}'
)


def test_a_verdict_per_claim_is_parsed():
    v = J.parse_verdict(GOOD, 2)
    assert v.supported == (True, False) and not v.faithful


def test_the_draft_is_faithful_only_if_every_claim_is():
    all_yes = GOOD.replace("false", "true")
    assert J.parse_verdict(all_yes, 2).faithful


def test_a_broken_object_followed_by_a_fixed_one_uses_the_fixed_one():
    # Claude Sonnet 5.5 writes this way (see the README's note on its valid-JSON rate).
    raw = '{"verdicts": [{"claim": 1, "supported": tru\nWait, fixing.\n' + GOOD
    assert J.parse_verdict(raw, 2).supported == (True, False)


def test_wrong_number_of_verdicts_is_not_a_verdict():
    assert J.parse_verdict(GOOD, 3) is None


def test_no_provider_judges_its_own_drafts():
    registry = EC.load_registry()
    for name in ("claude-haiku-5-5", "gpt-6-luna", "gemini-3.1-flash-lite"):
        draft_model = registry.models[name]
        assert J.judge_for(draft_model, registry).provider != draft_model.provider
        assert J.judge_for(draft_model, registry).tier == "strong"
