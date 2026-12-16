"""Intent: date splits, label folding, stratified sampling and copy removal behave as planned.

Copy removal and the January 2025 exclusion come from the captain's answer in the replan.
"""

import csv
import json
from pathlib import Path

import pytest

from triage_copilot.data import build
from triage_copilot.data.build import (
    PRODUCT,
    drop_excluded_months,
    label_map,
    read_jsonl,
    select_complaints,
    split_of,
    stratified_sample,
)
from triage_copilot.data.dedupe import drop_near_copies, jaccard, normalize, shingles

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"


@pytest.mark.parametrize(
    ("date", "split"),
    [
        ("2020-12-31", None),
        ("2021-01-01", "train"),
        ("2024-12-31", "train"),
        ("2025-01-01", "validation"),
        ("2025-12-31", "validation"),
        ("2026-01-01", "test"),
        ("2026-08-14", "test"),
        ("2026-08-15", None),
    ],
)
def test_split_boundaries(date, split):
    assert split_of(date) == split


def test_select_keeps_only_in_window_narratives_of_the_product_once_per_id():
    with (HERE / "fixtures/ccdb_rows.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    chosen = select_complaints(rows, {PRODUCT})
    assert [c["id"] for c in chosen] == sorted({c["id"] for c in chosen})
    assert all(c["product"] == PRODUCT and c["narrative"] for c in chosen)
    assert all(split_of(c["date_received"]) for c in chosen)
    # Fixture: 2 pre-2021 rows, 2 empty-narrative rows, 1 other-product row and 1 repeated ID.
    assert len(rows) == 12
    assert len(chosen) == 6


def test_rare_issue_becomes_other_using_training_shares_only():
    train = [{"issue": "A"}] * 990 + [{"issue": "B"}] * 9 + [{"issue": "C"}] * 1
    assert label_map(train) == {"A": "A", "B": "Other", "C": "Other"}


def test_stratified_sample_is_proportional_deterministic_and_exact_size():
    pool = read_jsonl(DATA / "bank.jsonl")
    first = stratified_sample(pool, 300)
    again = stratified_sample(list(reversed(pool)), 300)
    assert [c["id"] for c in first] == [c["id"] for c in again]
    assert len(first) == 300
    share = sum(c["label"] == "Fraud or scam" for c in pool) / len(pool)
    got = sum(c["label"] == "Fraud or scam" for c in first) / 300
    assert got == pytest.approx(share, abs=0.01)


def test_build_pipeline_fixture_rows_are_screened_for_pii():
    assert build.eligible({"narrative": "x" * 50}) is False
    assert build.eligible({"narrative": "Call me at 415-555-0132. " * 10}) is False
    assert build.eligible({"narrative": "My transfer never arrived. " * 10}) is True


def _template_pair():
    """Two real January 2025 complaints from the Cash App form letter (CFPB ids 11557688/714)."""
    pair = json.loads((HERE / "fixtures/template_pair.json").read_text(encoding="utf-8"))
    return pair["records"]


def test_fixture_pair_is_a_real_near_copy_that_is_not_an_exact_duplicate():
    first, second = _template_pair()
    assert first["narrative"] != second["narrative"]
    assert normalize(first["narrative"]) != normalize(second["narrative"])
    assert jaccard(shingles(first["narrative"]), shingles(second["narrative"])) >= 0.8


def test_near_copies_are_removed_keeping_the_oldest_whatever_the_input_order():
    first, second = _template_pair()
    other = {"id": 1, "date_received": "2025-03-01", "narrative": "My transfer never arrived. " * 6}
    for records in ([first, second, other], [other, second, first]):
        kept, removed = drop_near_copies(records)
        assert [r["id"] for r in kept] == [11557688, 1]
        assert [r["id"] for r in removed] == [11557714]


def test_a_later_cut_loses_its_copy_of_an_earlier_complaint():
    first, second = _template_pair()
    train_copy = {**first, "id": 5, "date_received": "2024-06-01"}
    test_copy = {**second, "id": 9, "date_received": "2026-02-01"}
    kept, removed = drop_near_copies([test_copy, train_copy])
    assert [r["id"] for r in kept] == [5]
    assert [r["id"] for r in removed] == [9]


def test_complaints_that_differ_are_kept():
    a = {"id": 1, "date_received": "2025-03-01", "narrative": "Cash App froze my account. " * 6}
    b = {
        "id": 2,
        "date_received": "2025-03-02",
        "narrative": "Zelle sent money to a stranger. " * 6,
    }
    kept, removed = drop_near_copies([a, b])
    assert len(kept) == 2 and removed == []


def test_january_2025_leaves_validation_and_nothing_else():
    by_split = {
        "train": [{"date_received": "2024-01-05"}, {"date_received": "2024-12-31"}],
        "validation": [
            {"date_received": "2025-01-31"},
            {"date_received": "2025-02-01"},
            {"date_received": "2025-01-02"},
        ],
        "test": [{"date_received": "2026-01-05"}],
    }
    gone = drop_excluded_months(by_split)
    assert gone == {"validation": {"2025-01": 2}}
    assert [c["date_received"] for c in by_split["validation"]] == ["2025-02-01"]
    assert len(by_split["train"]) == 2 and len(by_split["test"]) == 1


def test_selected_complaints_keep_company_and_company_response():
    with (HERE / "fixtures/ccdb_rows.csv").open(encoding="utf-8", newline="") as f:
        chosen = select_complaints(csv.DictReader(f), {PRODUCT})
    by_id = {c["id"]: c for c in chosen}
    assert by_id[4044017]["company"] == "Block, Inc."
    assert by_id[4044017]["company_response"] == "Closed with explanation"
