"""Live mode's BigQuery use stays inside the always-free tier, so the public demo cannot cost its
owner money through queries (the demo's free-tier requirement)."""

import datetime as dt
import json

import pytest

from bq_fake import FakeBigQuery
from scripted_llm import script, tool_call, verifier
from triage_copilot.agent import corpus as C
from triage_copilot.agent import index as I
from triage_copilot.cascade import model as M
from triage_copilot.demo import bigquery as BQ
from triage_copilot.demo.limits import TOTAL_PER_DAY, USAGE_MAX_BYTES, BigQueryUsage, Limiter
from triage_copilot.demo.live import MAX_CASE_SEARCHES, LiveService
from triage_copilot.evals import config as EC

# BigQuery's always-free tier: 1 TiB of query bytes a month (cloud.google.com/free).
FREE_QUERY_BYTES_PER_MONTH = 2**40
COMPLAINT = (
    "My account was limited after I provided the requested documents and the company is "
    "holding my money without explaining when I can withdraw it."
)


@pytest.fixture(scope="module")
def idx():
    return I.load_index()


def cloud_index(idx):
    client = FakeBigQuery()
    BQ.upload_cases(client, "proj", "ds", idx)
    return client, I.HybridIndex(idx, BQ.BigQueryCases(client, "proj", "ds", 3000))


def test_a_month_at_the_daily_live_limit_stays_inside_the_free_query_bytes():
    # Each allowed request runs one count and one insert on the usage table, then its searches.
    per_request = 2 * USAGE_MAX_BYTES + MAX_CASE_SEARCHES * BQ.SEARCH_MAX_BYTES
    assert 31 * TOTAL_PER_DAY * per_request < FREE_QUERY_BYTES_PER_MONTH


def test_the_search_byte_cap_leaves_room_for_the_whole_cases_table(idx):
    # VECTOR_SEARCH reads the id and embedding columns of every case: a STRING is 2 bytes plus
    # its UTF-8 length and each FLOAT64 is 8 bytes. A cap below that would fail every search.
    read = sum(
        2 + len(d.id.encode()) + 8 * idx.vectors.shape[1] for d in idx.docs if d.kind == C.CASE
    )
    assert read <= BQ.SEARCH_MAX_BYTES


def take(client, visitor="ana"):
    day = dt.datetime(2026, 12, 20, 10, tzinfo=dt.UTC)
    return Limiter(BigQueryUsage(client, "proj.ds.live_usage"), clock=lambda: day).take(visitor)


def test_an_allowed_request_is_recorded_by_a_query_not_a_billed_streaming_insert():
    # Streaming inserts have no free tier: BigQuery bills them from the first row.
    client = FakeBigQuery()
    assert take(client).allowed
    assert client.streamed == []
    assert [r["visitor"] for r in client.tables["proj.ds.live_usage"]] == ["ana"]


def test_every_bigquery_job_of_a_live_request_caps_the_bytes_it_may_bill(idx):
    client, hybrid = cloud_index(idx)
    assert take(client).allowed
    hybrid.search(idx.vectors[0], C.CASE, 4)
    jobs = zip(client.queries, client.job_configs, strict=True)
    caps = [(sql.split()[0], cfg.maximum_bytes_billed) for sql, cfg in jobs]
    assert caps == [
        ("SELECT", USAGE_MAX_BYTES),
        ("INSERT", USAGE_MAX_BYTES),
        ("SELECT", BQ.SEARCH_MAX_BYTES),
    ]


def test_a_live_request_sends_at_most_the_allowed_case_searches_to_bigquery(
    idx, tmp_path, monkeypatch
):
    client, hybrid = cloud_index(idx)
    final = {
        "language": "en",
        "greeting": "Hello,",
        "claims": [{"text": "You say your funds are held.", "cites": ["complaint"]}],
        "closing": "Regards",
    }
    asked = MAX_CASE_SEARCHES + 2
    seen = script(
        monkeypatch,
        [tool_call("classify_complaint", {})]
        + [tool_call("search_cases", {"query": f"funds held {n}"}, n) for n in range(asked)]
        + [{"role": "assistant", "content": json.dumps(final)}],
    )
    svc = LiveService(
        hybrid, M.load(), 0.0, EC.load_registry(), tmp_path, provider=verifier([True]), online=False
    )
    first_case = next(i for i, d in enumerate(idx.docs) if d.kind == C.CASE)
    svc.embed = lambda text: idx.vectors[first_case]
    result = svc.run(COMPLAINT)
    assert result.reply
    assert sum("VECTOR_SEARCH" in q for q in client.queries) == MAX_CASE_SEARCHES
    refused = [m for m in seen[-1] if m.get("role") == "tool"][-1]
    assert "case searches are allowed" in json.loads(refused["content"])["error"]
