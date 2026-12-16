"""Sources the agent cites (goal: training complaints with outcome, Regulation E, PayCo policy)."""

import json

from triage_copilot.agent import corpus as C


def test_regulation_e_has_the_error_resolution_and_liability_paragraphs():
    docs = C.read_docs(C.REG_E_JSONL)
    ids = {d.id for d in docs}
    # 12 CFR 1005.11 is the error-resolution procedure and 1005.6 consumer liability; the
    # agent's unauthorized-transfer answers depend on both.
    assert {"reg_e:1005.11(c)", "reg_e:1005.6(b)"} <= ids
    assert len(ids) == len(docs)
    assert all(d.text.strip() and d.meta["ecfr_date"] == C.ECFR_DATE for d in docs)


def test_regulation_e_paragraph_text_matches_the_rule():
    by_id = {d.id: d for d in C.read_docs(C.REG_E_JSONL)}
    assert "10 business days" in by_id["reg_e:1005.11(c)"].text


def test_policy_is_marked_synthetic_and_every_section_is_citable():
    docs = C.parse_policy(C.POLICY_MD.read_text(encoding="utf-8"))
    assert "(SYNTHETIC)" in C.POLICY_MD.read_text(encoding="utf-8").splitlines()[0]
    assert {"policy:2.2", "policy:7.2"} <= {d.id for d in docs}
    assert all(d.meta == {"synthetic": True} for d in docs)


def test_every_case_in_the_index_carries_the_company_outcome():
    cases = C.read_docs(C.CASES_JSONL)
    assert len(cases) >= 1000
    assert all(d.id.startswith("case:") and d.meta["company_response"] for d in cases)


def test_cases_come_from_the_training_split_only():
    manifest = json.loads((C.DATA / "MANIFEST.json").read_text(encoding="utf-8"))
    first, last = manifest["parameters"]["split_years"]["train"]
    years = {int(d.meta["date_received"][:4]) for d in C.read_docs(C.CASES_JSONL)}
    assert years and first <= min(years) and max(years) <= last
