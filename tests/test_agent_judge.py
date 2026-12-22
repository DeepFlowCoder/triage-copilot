"""The faithfulness judge's answers (goal: faithfulness judged by a model of another provider)."""

import pytest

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


def _row(model, judge, verdict, cross=None, cross_verdict=None):
    row = {"model": model, "judge": judge, "verdict": {"supported": [verdict], "notes": [""]}}
    if cross:
        row["cross_judge"] = cross
        row["cross_verdict"] = {"supported": [cross_verdict], "notes": [""]}
    return row


def test_cohens_kappa_between_two_judges_matches_the_hand_worked_value():
    from triage_copilot.agent import pipeline as PL

    # Eight drafts: both say faithful on 2, both unfaithful on 4. Observed agreement 6/8 = 0.75;
    # each judge says faithful 3 times, so chance agreement is (3/8)^2 + (5/8)^2 = 34/64.
    first = [True, True, False, False, True, False, False, False]
    second = [True, False, False, False, True, False, True, False]
    stats = PL.agreement_stats(first, second)
    assert (stats["agree"], stats["both_faithful"], stats["both_unfaithful"]) == (6, 2, 4)
    assert stats["kappa"] == pytest.approx((0.75 - 34 / 64) / (1 - 34 / 64))


def test_cross_summary_uses_only_drafts_both_judges_rated():
    from triage_copilot.agent import pipeline as PL

    gem = "gemini-3.1-flash-lite"
    rows = [
        _row(gem, "gpt-6-2-sol", False, "claude-sonnet-5-5", True),
        _row(gem, "gpt-6-2-sol", False, "claude-sonnet-5-5", False),
        _row(gem, "gpt-6-2-sol", True, "claude-sonnet-5-5", True),
        {**_row(gem, "gpt-6-2-sol", False, "claude-sonnet-5-5", True), "cross_verdict": None},
    ]
    c = PL.cross_summary(rows)
    assert c["judges"] == ["gpt-6-2-sol", "claude-sonnet-5-5"]
    assert c["paired"] == 3 and c["faithful_drafts"] == [1, 2] and c["cross_judge_unparsed"] == 1
    assert PL.cross_summary([_row("claude-haiku-5-5", "gpt-6-2-sol", True)]) is None


def test_the_agent_table_names_which_draft_models_share_a_judge():
    from triage_copilot.agent import pipeline as PL

    def stats(judge, cross=None):
        s = {
            "judge": judge,
            "delivered": 1,
            "n": 1,
            "first_try_cite_validity": 1.0,
            "first_try_clean": 1,
            "faithful_drafts": 1,
            "judged": 1,
            "faithful_drafts_ci95": [0.5, 1.0],
            "supported_claims": 1,
            "claims": 1,
        }
        if cross:
            s["cross"] = {
                "judges": [judge, cross],
                "paired": 1,
                "faithful_drafts": [1, 1],
                "faithful_drafts_ci95": [[0.5, 1.0], [0.5, 1.0]],
                "both_faithful": 1,
                "both_unfaithful": 0,
                "agreement": 1.0,
                "kappa": 1.0,
            }
        return s

    summary = {
        "claude-haiku-5-5": stats("gpt-6-2-sol"),
        "gpt-6-luna": stats("claude-sonnet-5-5"),
        "gemini-3.1-flash-lite": stats("gpt-6-2-sol", "claude-sonnet-5-5"),
    }
    lines = PL.table(summary).splitlines()
    assert lines[2].endswith("| gemini-3.1-flash-lite (gpt-6-2-sol) |")
    assert lines[3].endswith("| gemini-3.1-flash-lite (claude-sonnet-5-5) |")
    assert lines[4].endswith("| claude-haiku-5-5 (gpt-6-2-sol), gpt-6-luna (claude-sonnet-5-5) |")
    assert "Cohen's kappa between them is 1.00" in PL.table(summary)
