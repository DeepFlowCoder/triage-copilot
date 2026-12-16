"""Intent: `make data` loads the splits and committed sets to BigQuery for the Cloud Run demo,
and never touches Google Cloud unless a project is named (task brief)."""

import json
from pathlib import Path

from triage_copilot.data import bigquery

ROOT = Path(__file__).resolve().parents[1]
BANK_RECORD = json.loads((ROOT / "data/bank.jsonl").read_text(encoding="utf-8").splitlines()[0])


def test_without_a_project_nothing_runs():
    calls = []
    assert bigquery.load(ROOT, env={}, run=calls.append) is False
    assert calls == []


def test_load_creates_the_dataset_then_replaces_each_of_the_five_tables():
    calls = []
    env = {"TRIAGE_BQ_PROJECT": "demo-proj"}
    assert bigquery.load(ROOT, env=env, run=calls.append) is True
    assert calls[0] == [
        "bq", "--project_id=demo-proj", "--location=US",
        "mk", "--dataset", "--force", "demo-proj:triage_copilot",
    ]  # fmt: skip
    loads = calls[1:]
    assert [c[6] for c in loads] == [
        f"triage_copilot.{t}" for t in ("train", "validation", "test", "bank", "gold_candidates")
    ]
    assert all("--replace" in c and "--source_format=NEWLINE_DELIMITED_JSON" in c for c in loads)
    assert loads[3][7] == str(ROOT / "data/bank.jsonl")


def test_dataset_and_location_can_be_overridden():
    calls = []
    env = {
        "TRIAGE_BQ_PROJECT": "p",
        "TRIAGE_BQ_DATASET": "d",
        "TRIAGE_BQ_LOCATION": "southamerica-east1",
    }
    bigquery.load(ROOT, env=env, run=calls.append)
    assert "--location=southamerica-east1" in calls[0] and calls[0][-1] == "p:d"


def test_schema_covers_every_field_of_the_jsonl_records():
    assert {f.split(":")[0] for f in bigquery.SCHEMA.split(",")} == set(BANK_RECORD)
