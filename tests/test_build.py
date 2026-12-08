"""Intent: date splits, label folding and stratified sampling behave as the plan says."""

import csv
from pathlib import Path

import pytest

from triage_copilot.data import build
from triage_copilot.data.build import (
    PRODUCT,
    label_map,
    read_jsonl,
    select_complaints,
    split_of,
    stratified_sample,
)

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
