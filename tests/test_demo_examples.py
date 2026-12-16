"""The Probar tab shows at least 12 real, precomputed complaints (the demo part's brief)."""

from triage_copilot.agent.index import load_index
from triage_copilot.demo import examples as EX


def test_twelve_or_more_real_complaints_each_with_a_cascade_answer_and_a_cited_reply():
    rows = EX.load()
    assert len(rows) >= 12
    assert len({r["id"] for r in rows}) == len(rows)
    assert {r["language"] for r in rows} == {"en", "es"}
    index = load_index()
    for r in rows:
        assert r["cascade"]["label"] and 0 < r["cascade"]["confidence"] <= 1
        assert r["reply"]["claims"]
        cited = {i for c in r["reply"]["claims"] for i in c["cites"]} - {"complaint"}
        assert cited and cited <= set(r["sources"]) and cited <= set(index.by_id)


def test_the_committed_file_is_what_the_build_produces_from_the_committed_results():
    assert EX.build() == EX.load()
