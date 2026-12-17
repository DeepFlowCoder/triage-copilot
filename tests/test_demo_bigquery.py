"""The upload sends the index's cases with outcome and embedding, and nothing else."""

import numpy as np
import pytest

from bq_fake import FakeBigQuery
from triage_copilot.agent import corpus as C
from triage_copilot.agent import index as I
from triage_copilot.demo import bigquery as BQ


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
