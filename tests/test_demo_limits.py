"""Live-mode quotas: 10 requests a day per visitor and 200 in total (the demo part's brief)."""

import datetime as dt

from bq_fake import FakeBigQuery
from triage_copilot.demo.limits import BigQueryUsage, Limiter, MemoryUsage, visitor_id

DAY = dt.datetime(2026, 12, 20, 10, tzinfo=dt.UTC)


def limiter(store=None, **kw):
    clock = kw.pop("clock", lambda: DAY)
    return Limiter(store or MemoryUsage(), clock=clock, **kw)


def test_a_visitor_gets_ten_live_requests_a_day_and_the_eleventh_is_refused():
    lim = limiter()
    assert [lim.take("ana").allowed for _ in range(10)] == [True] * 10
    eleventh = lim.take("ana")
    assert not eleventh.allowed and "10" in eleventh.reason


def test_the_limit_is_per_visitor():
    lim = limiter()
    for _ in range(10):
        lim.take("ana")
    assert lim.take("beto").allowed


def test_the_two_hundred_and_first_request_of_the_day_is_refused_for_everyone():
    lim = limiter(per_visitor=1000)
    assert all(lim.take(f"v{i}").allowed for i in range(200))
    refused = lim.take("v-new")
    assert not refused.allowed and "200" in refused.reason


def test_counts_start_again_the_next_day():
    now = [DAY]
    lim = limiter(clock=lambda: now[0])
    for _ in range(10):
        lim.take("ana")
    now[0] = DAY + dt.timedelta(days=1)
    assert lim.take("ana").allowed


def test_a_broken_counter_closes_live_mode():
    class Broken(MemoryUsage):
        def counts(self, visitor, day):
            raise OSError("down")

    assert not limiter(Broken()).take("ana").allowed


def test_bigquery_usage_counts_survive_a_new_process():
    client = FakeBigQuery()
    table = "p.d.live_usage"
    first = limiter(BigQueryUsage(client, table))
    for _ in range(10):
        first.take("ana")
    restarted = limiter(BigQueryUsage(client, table))  # a second instance, or a cold start
    assert not restarted.take("ana").allowed
    assert restarted.take("beto").allowed
    assert client.tables[table][0].keys() == {"day", "visitor", "requested_at"}


def test_a_visitor_id_hides_the_address_and_depends_on_the_salt():
    a = visitor_id("203.0.113.7", "s1")
    assert "203" not in a and len(a) == 16
    assert a == visitor_id("203.0.113.7", "s1") and a != visitor_id("203.0.113.7", "s2")


def test_refused_attempts_cost_no_bigquery_query_once_a_limit_is_known():
    client = FakeBigQuery()
    lim = limiter(BigQueryUsage(client, "p.d.live_usage"), per_visitor=2, total=3)
    assert lim.take("ana").allowed and lim.take("ana").allowed
    before = len(client.queries)
    assert not any(lim.take("ana").allowed for _ in range(20))
    assert len(client.queries) == before  # the visitor's limit is remembered in the process
    assert lim.take("beto").allowed  # the third and last request of the day
    before = len(client.queries)
    assert not any(lim.take(f"v{i}").allowed for i in range(20))
    assert len(client.queries) == before  # so is the total
