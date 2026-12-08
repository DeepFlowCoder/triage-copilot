"""Intent: the committed datasets are clean, date-split and match MANIFEST.json (plan, piece 1)."""

import hashlib
import json
from pathlib import Path

import pytest

from triage_copilot.data.build import END, MAX_CHARS, MIN_CHARS, read_jsonl, split_of
from triage_copilot.data.pii import find_pii

DATA = Path(__file__).resolve().parents[1] / "data"
MANIFEST = json.loads((DATA / "MANIFEST.json").read_text(encoding="utf-8"))
LABELS = json.loads((DATA / "labels.json").read_text(encoding="utf-8"))
SETS = {"bank": 2_000, "gold_candidates": 200}


@pytest.fixture(scope="module", params=SETS)
def dataset(request):
    return request.param, read_jsonl(DATA / f"{request.param}.jsonl")


def test_no_card_email_phone_or_ssn_in_any_committed_file(dataset):
    _, records = dataset
    hits = {r["id"]: find_pii(r["narrative"]) for r in records if find_pii(r["narrative"])}
    assert hits == {}


def test_sizes_match_the_plan(dataset):
    name, records = dataset
    assert len(records) == SETS[name]


def test_every_record_is_a_2026_test_complaint_with_a_known_label(dataset):
    _, records = dataset
    for r in records:
        assert split_of(r["date_received"]) == "test"
        assert r["date_received"] <= END
        assert r["label"] in set(LABELS.values())
        assert LABELS[r["issue"]] == r["label"]
        assert MIN_CHARS <= len(r["narrative"]) <= MAX_CHARS


def test_bank_and_gold_candidates_share_no_complaint():
    bank = {r["id"] for r in read_jsonl(DATA / "bank.jsonl")}
    gold = {r["id"] for r in read_jsonl(DATA / "gold_candidates.jsonl")}
    assert bank.isdisjoint(gold)


def test_rare_issues_are_folded_into_other():
    assert "Other" in LABELS.values()
    assert LABELS["Incorrect exchange rate"] == "Other"
    assert LABELS["Fraud or scam"] == "Fraud or scam"


def test_manifest_hashes_match_the_committed_files():
    for rel, digest in MANIFEST["committed_files"].items():
        assert hashlib.sha256((DATA.parent / rel).read_bytes()).hexdigest() == digest


def test_manifest_split_counts_follow_the_date_cuts():
    splits = MANIFEST["splits"]
    assert {n: s["count"] for n, s in splits.items()} == {
        "train": 34_562,
        "validation": 64_863,
        "test": 9_807,
    }
    assert MANIFEST["parameters"]["window"] == ["2021-01-01", END]
