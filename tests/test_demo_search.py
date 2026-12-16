"""The agent searches cases with VECTOR_SEARCH in the cloud and with the local index in CI."""

import pytest

from bq_fake import FakeBigQuery
from triage_copilot.agent import corpus as C
from triage_copilot.agent import index as I
from triage_copilot.demo import bigquery as BQ


@pytest.fixture(scope="module")
def idx():
    return I.load_index()


@pytest.fixture(scope="module")
def cloud(idx):
    client = FakeBigQuery()
    BQ.upload_cases(client, "proj", "ds", idx)
    remote = BQ.BigQueryCases(client, "proj", "ds", 3000)
    return client, I.HybridIndex(idx, remote)


def test_the_cloud_search_ranks_the_same_cases_as_the_local_index(idx, cloud):
    _, hybrid = cloud
    cases = [d for d in idx.docs if d.kind == C.CASE]
    for doc in (cases[0], cases[1500], cases[2999]):
        query = idx.vectors[idx.docs.index(doc)]
        local = idx.search(query, C.CASE, 4)
        remote = hybrid.search(query, C.CASE, 4)
        assert [h.doc.id for h in remote] == [h.doc.id for h in local]
        # Cosine normalizes the float16 vectors, which are unit length only to about 0.005.
        assert [h.score for h in remote] == pytest.approx([h.score for h in local], abs=0.005)


def test_one_vector_search_query_runs_on_the_uploaded_table_with_cosine_and_top_k(idx, cloud):
    client, hybrid = cloud
    client.queries.clear()
    hybrid.search(idx.vectors[0], C.CASE, 4)
    (sql,) = client.queries
    assert "VECTOR_SEARCH" in sql and "`proj.ds.cases`" in sql
    assert "distance_type => 'COSINE'" in sql and "top_k => @k" in sql


def test_regulation_and_policy_search_stays_local_in_the_cloud(idx, cloud):
    client, hybrid = cloud
    client.queries.clear()
    query = idx.vectors[idx.docs.index(idx.by_id["policy:2.2"])]
    assert hybrid.search(query, C.POLICY, 1)[0].doc.id == "policy:2.2"
    assert client.queries == []


def test_a_table_with_a_different_case_count_is_refused(idx):
    client = FakeBigQuery()
    BQ.upload_cases(client, "proj", "ds", idx)
    client.tables["proj.ds.cases"].pop()
    hybrid = I.HybridIndex(idx, BQ.BigQueryCases(client, "proj", "ds", 3000))
    with pytest.raises(ValueError, match="holds 2999 cases"):
        hybrid.search(idx.vectors[0], C.CASE, 4)
