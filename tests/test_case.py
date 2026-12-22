"""Intent: the README's case numbers are generated from the result files, never typed (the
captain's plan: "números generados desde los archivos de resultados"), and its links are reviewed
(plan: "revisión de enlaces en CI"). Expected values are worked out by hand."""

import pytest

from triage_copilot.case import links, render
from triage_copilot.evals import config as C

README = C.ROOT / "README.md"


def test_wilson_interval_of_a_share_worked_by_hand():
    # 617 of 2,000 = 30.85%; Wilson 95% with z = 1.959964 gives 28.9% to 32.9%.
    lo, hi = render.wilson(617, 2000)
    assert (round(lo, 3), round(hi, 3)) == (0.289, 0.329)


def test_spend_sums_model_rows_per_provider_and_skips_total_rows(tmp_path):
    f = tmp_path / "spend.csv"
    f.write_text(
        "provider,model,calls,input_tokens,output_tokens,spent_usd,cap_usd,price_as_of\n"
        "gemini,a,1,1,1,0.50,,x\ngemini,b,1,1,1,0.25,,x\nopenai,c,1,1,1,1.00,,x\n"
        "gemini,TOTAL,,,,0.75,8.00,\n"
    )
    assert render.spend_by_provider(f, f) == {"gemini": 1.5, "openai": 2.0}


def test_roi_row_follows_from_the_assumptions():
    test = {"rows": {"cascade_accuracy_first": {"coverage": {"value": 0.5}}}}
    cfg = {
        "complaints_per_month": 1000,
        "hourly_cost_usd": 30.0,
        "scenarios": [{"name": "S", "minutes_per_manual_triage": 6, "minutes_per_review": 1}],
    }
    # manual 1000*6*0.5 = 3,000; review 1000*1*0.5 = 500; LLM 1000*0.5*0.4/1000 = 0.2.
    row = render.roi_table(cfg, test, 0.4).splitlines()[-1]
    assert row == "| S | 6 | 1 | 3,000 | 500 | 2,500 | 83 |"


def test_the_committed_readme_block_matches_the_result_files():
    text = README.read_text(encoding="utf-8")
    assert render.with_block(text, render.block()) == text, "run `uv run triage-case render`"


def test_a_stale_number_in_the_block_is_detected():
    text = README.read_text(encoding="utf-8").replace("Cascade, coverage rule", "Cascade at limit")
    assert render.with_block(text, render.block()) != text


def test_the_documents_have_no_broken_relative_links():
    files = [README, *sorted((C.ROOT / "docs").rglob("*.md"))]
    assert [p for f in files for p in links.broken(f)] == []


def test_a_missing_file_and_a_missing_heading_are_reported(tmp_path):
    (tmp_path / "other.md").write_text("# Real heading\n")
    doc = tmp_path / "doc.md"
    doc.write_text(
        "[ok](other.md#real-heading) [gone](nope.md) [bad](other.md#missing) "
        "[web](https://example.com/x) [self](#top)\n```\n[in code](ignored.md)\n```\n# Top\n"
    )
    assert links.broken(doc) == [
        f"{doc}: nope.md does not exist",
        f"{doc}: other.md#missing has no such heading",
    ]


@pytest.mark.parametrize(
    "heading,anchor",
    [("Results, cost and ROI", "results-cost-and-roi"), ("`triage-evals` run", "triage-evals-run")],
)
def test_slug_matches_githubs_anchor_rule(heading, anchor):
    assert links.slug(heading) == anchor
