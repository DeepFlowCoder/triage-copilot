"""The before-and-after table of agent_v1 and agent_v2 (task goal: cost per 1,000, latency and
95% intervals, published with the same judges before and after)."""

import pytest

from triage_copilot.agent import pipeline as PL


def row(i, outcome, faithful, agent, verifier, latency, dropped=0):
    return {
        "id": i,
        "model": "gpt-6-luna",
        "delivered": outcome != "undelivered",
        "first_try_errors": [],
        "first_try_cites_total": 4,
        "first_try_cites_valid": 4,
        "cites_total": 4,
        "cites_valid": 4,
        "judge": "claude-sonnet-5-5",
        "verdict": None if outcome == "undelivered" else {"supported": [faithful], "notes": [""]},
        "verification": {
            "verifier": "gemini-3.1-flash-lite",
            "outcome": outcome,
            "dropped": dropped,
        },
        "calls": 5,
        "agent_cost_usd": agent,
        "verifier_cost_usd": verifier,
        "latency_s": latency,
    }


ROWS = [
    row(1, "verified", True, 0.001, 0.0002, 10.0),
    row(2, "repaired", True, 0.003, 0.0004, 20.0, dropped=1),
    row(3, "verified", False, 0.001, 0.0002, 12.0),
    row(4, "undelivered", False, 0.002, 0.0004, 30.0),
]


def test_cost_per_1000_and_latency_are_worked_out_from_each_drafts_own_calls():
    s = PL.summarize(ROWS, None)["gpt-6-luna"]
    # Agent calls cost 0.007 and verifier calls 0.0012 over 4 drafts: US$ per 1,000 drafts.
    assert s["agent_cost_per_1000_usd"] == pytest.approx(1.75)
    assert s["verifier_cost_per_1000_usd"] == pytest.approx(0.3)
    assert s["cost_per_1000_usd"] == pytest.approx(2.05)
    assert s["latency_mean_s"] == pytest.approx(18.0)
    assert s["latency_p95_s"] == 30.0


def test_a_draft_that_was_not_delivered_is_not_judged_and_counts_in_the_denominator_of_100():
    s = PL.summarize(ROWS, None)["gpt-6-luna"]
    assert (s["delivered"], s["judged"], s["faithful_drafts"], s["n"]) == (3, 3, 2, 4)
    assert s["verification"] == {
        "verified": 2,
        "repaired": 1,
        "undelivered": 1,
        "not_reached": 0,
        "claims_dropped": 1,
        "repair_round_failed_checks": 0,
    }
    lo, hi = s["faithful_drafts_ci95"]
    assert (lo, hi) == pytest.approx(PL.wilson(2, 3))
    assert s["faithful_of_n_ci95"] == pytest.approx(list(PL.wilson(2, 4)))


def test_wilson_interval_matches_the_worked_value():
    # 14 of 98: p = 0.1429; the Wilson 95% interval is 8.7% to 22.6%, as in the committed table.
    lo, hi = PL.wilson(14, 98)
    assert (round(lo, 3), round(hi, 3)) == (0.087, 0.226)


def test_a_draft_that_never_reached_the_verifier_still_counts_its_cost_and_names_the_verifier():
    unreached = row(5, "not_reached", False, 0.004, 0.0, 25.0)
    unreached["delivered"] = False
    s = PL.summarize([unreached, *ROWS[:3]], None)["gpt-6-luna"]
    assert s["verifier"] == "gemini-3.1-flash-lite"
    assert s["verification"]["not_reached"] == 1
    assert s["agent_cost_per_1000_usd"] == pytest.approx((0.004 + 0.001 + 0.003 + 0.001) / 4 * 1000)


def test_the_committed_v2_replay_matches_and_a_changed_draft_is_a_difference(monkeypatch):
    from triage_copilot.agent.cli import replay_differences

    rows = PL._rows(PL.DRAFTS_V2_JSONL)
    assert replay_differences(PL.V2, rows, None) == 0
    rows[0]["verdict"]["supported"][0] = not rows[0]["verdict"]["supported"][0]
    assert replay_differences(PL.V2, rows, None) == 1
