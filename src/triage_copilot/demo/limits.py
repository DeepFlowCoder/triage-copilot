"""Live-mode quotas: a few requests a day per visitor and a daily total, kept outside the process.

Cloud Run may run two instances and restarts them at will, so an in-memory count would reset and
split. The deployed app keeps one row per allowed request in BigQuery and counts those rows.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import threading
from dataclasses import dataclass
from typing import Protocol

MSG_VISITOR = "Llegaste al límite de {} solicitudes en vivo por día."
MSG_TOTAL = "La demo alcanzó hoy su límite de {} solicitudes en vivo."
MSG_BROKEN = "No pude verificar el límite de uso; el modo en vivo está en pausa."
PER_VISITOR_PER_DAY = 10
TOTAL_PER_DAY = 200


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
    """One row per allowed request in the `live_usage` table (day, visitor, requested_at)."""

    def __init__(self, client, table: str):
        self.client, self.table = client, table

    def counts(self, visitor: str, day: dt.date) -> tuple[int, int]:
        from google.cloud import bigquery

        job = self.client.query(
            f"SELECT COUNTIF(visitor = @visitor) AS mine, COUNT(*) AS total "
            f"FROM `{self.table}` WHERE day = @day",
            job_config=bigquery.QueryJobConfig(
                query_parameters=[
                    bigquery.ScalarQueryParameter("visitor", "STRING", visitor),
                    bigquery.ScalarQueryParameter("day", "DATE", day),
                ]
            ),
        )
        row = next(iter(job.result()))
        return int(row["mine"]), int(row["total"])

    def add(self, visitor: str, day: dt.date) -> None:
        errors = self.client.insert_rows_json(
            self.table,
            [
                {
                    "day": day.isoformat(),
                    "visitor": visitor,
                    "requested_at": dt.datetime.now(dt.UTC).isoformat(),
                }
            ],
        )
        if errors:
            raise RuntimeError(f"could not record the live request: {errors}")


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
        day = self.clock().date()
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
