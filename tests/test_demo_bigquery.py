"""The upload sends the index's cases with outcome and embedding, and nothing else; the same deploy
step makes BigQuery delete each day of live_usage after 35 days (approved privacy plan: the table
keeps salted address hashes, and the deploy reaches the live project with no bootstrap run)."""

import numpy as np
import pytest
from google.auth.credentials import AnonymousCredentials
from google.cloud import bigquery

from bq_fake import FakeBigQuery, TableApi
from triage_copilot.agent import corpus as C
from triage_copilot.agent import index as I
from triage_copilot.demo import bigquery as BQ
from triage_copilot.demo import cli

USAGE = "proj.ds.live_usage"
DAYS_35_MS = 3_024_000_000


@pytest.fixture(scope="module")
def idx():
    return I.load_index()


def test_every_case_is_uploaded_once_with_its_outcome_and_768_dimensional_embedding(idx):
    client = FakeBigQuery()
    assert BQ.upload_cases(client, "proj", "ds", idx) == 3000
    rows = client.tables["proj.ds.cases"]
    assert {r["id"] for r in rows} == {d.id for d in idx.docs if d.kind == C.CASE}
    row = rows[0]
    doc = idx.by_id[row["id"]]
    assert row["company_response"] == doc.meta["company_response"]
    assert row["label"] == doc.meta["label"] and row["text"] == doc.text
    assert (
        np.allclose(row["embedding"], idx.vectors[idx.docs.index(doc)])
        and len(row["embedding"]) == 768
    )
    # Regulation E and policy stay out of BigQuery, and the table is replaced, not appended to.
    assert all(r["id"].startswith("case:") for r in rows)
    assert client.load_calls[0][1].write_disposition == "WRITE_TRUNCATE"


def test_a_vector_of_the_wrong_size_stops_the_upload(idx):
    bad = I.Index(idx.docs, idx.vectors[:, :10])
    with pytest.raises(ValueError, match="expected 768"):
        BQ.case_rows(bad)


def test_an_upload_that_leaves_a_different_row_count_fails(idx):
    class Lossy(FakeBigQuery):
        def load_table_from_json(self, rows, target, job_config=None):
            return super().load_table_from_json(rows[:-1], target, job_config)

    with pytest.raises(RuntimeError, match="holds 2999 rows after loading 3000"):
        BQ.upload_cases(Lossy(), "proj", "ds", idx)


def test_the_deploy_upload_step_makes_live_usage_delete_each_day_after_35_days(monkeypatch, capsys):
    client = FakeBigQuery()
    # As infra/main.tf creates it before this change: day partitions, kept forever.
    client.partitioning[USAGE] = bigquery.TimePartitioning(type_="DAY", field="day")
    monkeypatch.setattr(bigquery, "Client", lambda project: client)

    assert cli.main(["upload", "--project", "proj", "--dataset", "ds"]) == 0

    kept = client.partitioning[USAGE]
    assert (kept.type_, kept.field, kept.expiration_ms) == ("DAY", "day", DAYS_35_MS)
    assert "proj.ds.live_usage deletes each day's rows after 35 days" in capsys.readouterr().out


def test_an_expiry_bigquery_did_not_keep_stops_the_deploy_step():
    class Ignoring(FakeBigQuery):
        def update_table(self, table, fields):
            return table

    client = Ignoring()
    client.partitioning[USAGE] = bigquery.TimePartitioning(type_="DAY", field="day")
    with pytest.raises(RuntimeError, match="keeps its partitions forever"):
        BQ.expire_usage_partitions(client, "proj", "ds")


def test_the_real_client_patches_only_the_partition_expiry_of_live_usage():
    api = TableApi(
        {
            "tableReference": {"projectId": "proj", "datasetId": "ds", "tableId": "live_usage"},
            "etag": "e1",
            "timePartitioning": {"type": "DAY", "field": "day"},
            "schema": {"fields": [{"name": "day", "type": "DATE", "mode": "REQUIRED"}]},
        }
    )
    client = bigquery.Client(project="proj", credentials=AnonymousCredentials(), _http=api)

    assert BQ.expire_usage_partitions(client, "proj", "ds") == 35

    patches = [(url, body) for method, url, body in api.requests if method == "PATCH"]
    assert patches == [
        (
            "https://bigquery.googleapis.com/bigquery/v2/projects/proj/datasets/ds/tables/live_usage",
            {"timePartitioning": {"type": "DAY", "field": "day", "expirationMs": "3024000000"}},
        )
    ]
