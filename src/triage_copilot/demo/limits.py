"""Live-mode quotas: a few requests a day per visitor and a daily total, kept outside the process.

Cloud Run stops and starts the demo's instance at will, so an in-memory count would reset. The
deployed app keeps one row per allowed request in BigQuery and counts those rows.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import threading
from dataclasses import dataclass
from typing import Protocol
from zoneinfo import ZoneInfo

MSG_VISITOR = "Llegaste al límite de {} solicitudes en vivo por día."
MSG_TOTAL = "La demo alcanzó hoy su límite de {} solicitudes en vivo."
MSG_BROKEN = "No pude verificar el límite de uso; el modo en vivo está en pausa."
# Every model call of one live request, the draft's steps, the verifier and the one repair round.
MAX_MODEL_CALLS = 14
# The free tier's requests a day for gemini-3.1-flash-lite, read in Google AI Studio on
# 22 December 2026. The quota resets at midnight Pacific time.
GEMINI_FREE_REQUESTS_PER_DAY = 500
PER_VISITOR_PER_DAY = 10
# Even if every request used the whole call cap, the day's counted calls stay inside the free
# quota; a failed call's automatic retries are not counted.
TOTAL_PER_DAY = GEMINI_FREE_REQUESTS_PER_DAY // MAX_MODEL_CALLS
PACIFIC = ZoneInfo("America/Los_Angeles")


def quota_day(now: dt.datetime) -> dt.date:
    """The day Google counts a free-tier request in: the Pacific date, not the UTC one."""
    return now.astimezone(PACIFIC).date()


# BigQuery bills every query at least 10 MB; a usage job reads one day's rows, far less.
USAGE_MAX_BYTES = 16 * 2**20


class UsageStore(Protocol):
    def counts(self, visitor: str, day: dt.date) -> tuple[int, int]:
        """(requests by this visitor, requests by everyone) on `day`."""
        ...

    def add(self, visitor: str, day: dt.date) -> None: ...


class MemoryUsage:
    def __init__(self):
        self._lock = threading.Lock()
        self._rows: list[tuple[str, dt.date]] = []

    def counts(self, visitor: str, day: dt.date) -> tuple[int, int]:
        with self._lock:
            today = [v for v, d in self._rows if d == day]
        return today.count(visitor), len(today)

    def add(self, visitor: str, day: dt.date) -> None:
        with self._lock:
            self._rows.append((visitor, day))


class BigQueryUsage:
    """One row per allowed request in the `live_usage` table (day, visitor, requested_at).

    Rows are added with an INSERT query, which counts against BigQuery's free query tier; a
    streaming insert (`insert_rows_json`) has no free tier and is billed from its first row.
    """

    def __init__(self, client, table: str):
        self.client, self.table = client, table

    def _run(self, sql: str, *params):
        from google.cloud import bigquery

        return self.client.query(
            sql,
            job_config=bigquery.QueryJobConfig(
                query_parameters=list(params), maximum_bytes_billed=USAGE_MAX_BYTES
            ),
        ).result()

    def counts(self, visitor: str, day: dt.date) -> tuple[int, int]:
        from google.cloud import bigquery

        rows = self._run(
            f"SELECT COUNTIF(visitor = @visitor) AS mine, COUNT(*) AS total "
            f"FROM `{self.table}` WHERE day = @day",
            bigquery.ScalarQueryParameter("visitor", "STRING", visitor),
            bigquery.ScalarQueryParameter("day", "DATE", day),
        )
        row = next(iter(rows))
        return int(row["mine"]), int(row["total"])

    def add(self, visitor: str, day: dt.date) -> None:
        from google.cloud import bigquery

        self._run(
            f"INSERT INTO `{self.table}` (day, visitor, requested_at) "
            "VALUES (@day, @visitor, @requested_at)",
            bigquery.ScalarQueryParameter("day", "DATE", day),
            bigquery.ScalarQueryParameter("visitor", "STRING", visitor),
            bigquery.ScalarQueryParameter("requested_at", "TIMESTAMP", dt.datetime.now(dt.UTC)),
        )


def visitor_id(ip: str, salt: str) -> str:
    """A visitor is a salted hash of the client address; the address itself is never stored."""
    return hashlib.sha256(f"{salt}\0{ip}".encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""  # shown to the visitor when not allowed


class Limiter:
    def __init__(
        self,
        store: UsageStore,
        per_visitor: int = PER_VISITOR_PER_DAY,
        total: int = TOTAL_PER_DAY,
        clock=lambda: dt.datetime.now(dt.UTC),
    ):
        self.store, self.per_visitor, self.total, self.clock = store, per_visitor, total, clock
        self._lock = threading.Lock()
        # What this process already knows is full today. A refused attempt then costs no store
        # query, so scripted calls cannot run up BigQuery charges once a limit is reached.
        self._day: dt.date | None = None
        self._total_full = False
        self._visitors_full: set[str] = set()

    def take(self, visitor: str) -> Decision:
        """Count one live request if the visitor and the day still have room."""
        day = quota_day(self.clock())
        with self._lock:
            if day != self._day:
                self._day, self._total_full, self._visitors_full = day, False, set()
            if self._total_full:
                return Decision(False, MSG_TOTAL.format(self.total))
            if visitor in self._visitors_full:
                return Decision(False, MSG_VISITOR.format(self.per_visitor))
            try:
                mine, everyone = self.store.counts(visitor, day)
                if everyone >= self.total:
                    self._total_full = True
                    return Decision(False, MSG_TOTAL.format(self.total))
                if mine >= self.per_visitor:
                    self._visitors_full.add(visitor)
                    return Decision(False, MSG_VISITOR.format(self.per_visitor))
                self.store.add(visitor, day)
            except Exception:
                # A broken counter must close live mode, never open it.
                return Decision(False, MSG_BROKEN)
            if mine + 1 >= self.per_visitor:
                self._visitors_full.add(visitor)
            if everyone + 1 >= self.total:
                self._total_full = True
        return Decision(True)
