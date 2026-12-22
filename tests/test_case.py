"""Intent: the README's case numbers are generated from the result files, never typed (the
captain's plan: "números generados desde los archivos de resultados"), and its links are reviewed
(plan: "revisión de enlaces en CI"). Expected values are worked out by hand."""

import json
import shutil

import pytest

from triage_copilot.case import links, render, video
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
    test = {"rows": {"cascade": {"coverage": {"value": 0.5}}}}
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


# The prose blocks ("What the numbers say", "Limits", "Next steps") and the video script are
# generated too (TRC-41: "every number in them must come from the render commands").

RESULT_FILES = (
    "data/MANIFEST.json",
    "results/summary.json",
    "results/cascade_test.json",
    "results/cascade_sweep.json",
    "results/experiments_best.json",
    "results/gold_flags.jsonl",
    "results/spend.csv",
    "results/agent/summary.json",
    "results/agent/summary_v2.json",
    "results/agent/before_after.json",
    "results/agent/spend.csv",
    "config/case.yaml",
    "config/prices.yaml",
)


@pytest.fixture
def results_copy(tmp_path):
    for rel in RESULT_FILES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(C.ROOT / rel, tmp_path / rel)
    return tmp_path


def _edit(path, change):
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))


def test_the_committed_readme_and_video_script_match_the_result_files():
    from triage_copilot.case import cli

    for path, text in cli.rendered().items():
        assert path.read_text(encoding="utf-8") == text, f"{path.name}: run `triage-case render`"


def test_a_changed_result_file_changes_the_findings_limits_and_video(results_copy):
    readme = README.read_text(encoding="utf-8")

    def more_faithful(d):
        d["claude-haiku-5-5"]["after"]["faithful_drafts"] = 61

    _edit(results_copy / "results/agent/before_after.json", more_faithful)

    def other_kappa(d):
        d["gemini-3.1-flash-lite"]["cross"]["kappa"] = 0.31

    _edit(results_copy / "results/agent/summary_v2.json", other_kappa)
    out = render.readme(readme, results_copy)
    findings = out.split("<!-- case-findings:start -->")[1].split("<!-- case-findings:end -->")[0]
    limits = out.split("<!-- case-limits:start -->")[1].split("<!-- case-limits:end -->")[0]
    assert "from 8 to 61 of 100 for claude-haiku-5-5" in " ".join(findings.split())
    assert "(kappa 0.31)" in " ".join(limits.split())
    spoken = video.script(render.inputs(results_copy))
    assert "from 8 to 61 for Haiku" in spoken


def test_a_finding_that_stops_being_true_fails_naming_the_sentence(results_copy):
    def local_below(d):
        d["rows"]["local_only"]["accuracy"] = {"value": 0.30, "low": 0.28, "high": 0.32}

    _edit(results_copy / "results/cascade_test.json", local_below)
    with pytest.raises(render.ClaimError, match="beats every language model"):
        render.readme(README.read_text(encoding="utf-8"), results_copy)


def test_a_finished_gold_review_fails_the_limits_sentence_that_says_it_is_not_done(results_copy):
    (results_copy / "data" / "gold_review.jsonl").write_text("{}\n")
    with pytest.raises(render.ClaimError, match="gold review by a person has not been done"):
        render.prose(render.inputs(results_copy))


def test_each_video_section_fits_its_time_and_the_sections_fill_three_minutes():
    text = video.PATH.read_text(encoding="utf-8")
    paces = video.pace(text)
    assert len(paces) == len(video.SECTIONS)
    assert all(rate <= video.MAX_WORDS_PER_SECOND for _, rate in paces), paces
    spans = [(a, b) for a, b, *_ in video.SECTIONS]
    assert spans[0][0] == 0 and spans[-1][1] == 180
    assert all(b == a2 for (_, b), (a2, _) in zip(spans, spans[1:], strict=False))


def test_a_spoken_number_counts_by_how_long_it_takes_to_say():
    # "34,457" is said in about five words, "51.4" in about four, "10" in two, "7" in one.
    assert video.words("removed 34,457") == 1 + 5
    assert video.words("51.4 percent") == 4 + 1
    assert video.words("10 and 7") == 2 + 1 + 1
