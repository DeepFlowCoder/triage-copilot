"""The ROI tab: editable assumptions in, monthly cost and savings out."""

import pytest

from triage_copilot.demo.roi import Assumptions, compute


def test_savings_follow_from_the_assumptions():
    # 1,000 complaints, 6 min manual at US$30/h = 3,000; review 1 min = 500;
    # 40% reach the LLM at US$0.50 per 1,000 = 0.20; saved 3,000 - 500.20.
    r = compute(Assumptions(1000, 6, 30, 1, 0.6, 0.5))
    assert r.manual_cost_usd == pytest.approx(3000)
    assert r.llm_cost_usd == pytest.approx(0.2)
    assert r.automated_cost_usd == pytest.approx(500.2)
    assert r.monthly_savings_usd == pytest.approx(2499.8)
    assert r.savings_pct == pytest.approx(83.327, abs=0.001)
    assert r.hours_saved == pytest.approx(1000 * 5 / 60)


@pytest.mark.parametrize(
    "bad",
    [
        Assumptions(complaints_per_month=-1),
        Assumptions(local_share=1.5),
        Assumptions(hourly_cost_usd=float("nan")),
    ],
)
def test_impossible_assumptions_are_rejected(bad):
    with pytest.raises(ValueError):
        compute(bad)
