"""Live-mode quotas: 10 requests a day per visitor and, in total, what the free Gemini quota
allows (the demo part's brief, and the quota check of the verify-and-repair part)."""

import datetime as dt

from bq_fake import FakeBigQuery
from triage_copilot.demo.limits import (
    MAX_MODEL_CALLS,
    TOTAL_PER_DAY,
    BigQueryUsage,
    Limiter,
    MemoryUsage,
    quota_day,
    visitor_id,
)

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


def test_the_request_after_the_daily_total_is_refused_for_everyone():
    lim = limiter(per_visitor=1000)
    assert all(lim.take(f"v{i}").allowed for i in range(TOTAL_PER_DAY))
    refused = lim.take("v-new")
    assert not refused.allowed and str(TOTAL_PER_DAY) in refused.reason


def test_a_day_of_live_requests_at_the_call_cap_stays_inside_the_free_gemini_quota():
    # 500 requests a day is gemini-3.1-flash-lite's free limit, read in Google AI Studio.
    assert TOTAL_PER_DAY == 35
    assert TOTAL_PER_DAY * MAX_MODEL_CALLS <= 500


def test_the_quota_day_is_the_pacific_date_google_resets_on():
    # Midnight Pacific is 08:00 UTC in December: 07:59 UTC is still the day before.
    before = dt.datetime(2026, 12, 21, 7, 59, tzinfo=dt.UTC)
    assert quota_day(before) == dt.date(2026, 12, 20)
    assert quota_day(before + dt.timedelta(minutes=1)) == dt.date(2026, 12, 21)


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
