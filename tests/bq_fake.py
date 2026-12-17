"""A BigQuery client stand-in for tests: it stores loaded rows and answers the queries the demo
sends (VECTOR_SEARCH over the cases table, request counts and inserts on the usage table).

It reads the query parameters the code passes and ranks by cosine distance itself, so a test
fails if the code sends the wrong table, parameters or column names; it cannot prove that the
real service accepts the SQL.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np


class _Job:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def result(self):
        return iter(self._rows)


class FakeBigQuery:
    def __init__(self):
        self.tables: dict[str, list[dict]] = {}
        self.load_calls: list[tuple[str, object]] = []
        self.queries: list[str] = []
        self.job_configs: list[object] = []
        self.streamed: list[dict] = []

    def load_table_from_json(self, rows, target, job_config=None):
        self.load_calls.append((target, job_config))
        if job_config.write_disposition == "WRITE_TRUNCATE":
            self.tables[target] = []
        self.tables.setdefault(target, []).extend(rows)
        return _Job()

    def get_table(self, target):
        return SimpleNamespace(num_rows=len(self.tables.get(target, [])))

    def insert_rows_json(self, table, rows):
        self.streamed.extend(rows)
        self.tables.setdefault(table, []).extend(rows)
        return []

    def query(self, sql, job_config=None):
        self.queries.append(sql)
        self.job_configs.append(job_config)
        params = {
            p.name: p.values if hasattr(p, "values") else p.value
            for p in job_config.query_parameters
        }
        if sql.lstrip().startswith("INSERT"):
            table = sql.split("INTO `")[1].split("`")[0]
            columns = sql.split("(")[1].split(")")[0].split(",")
            values = sql.split("VALUES (")[1].split(")")[0].split(",")
            pairs = zip(columns, values, strict=True)
            row = {c.strip(): params[v.strip().removeprefix("@")] for c, v in pairs}
            self.tables.setdefault(table, []).append(row)
            return _Job()
        if "VECTOR_SEARCH" in sql:
            table = sql.split("TABLE `")[1].split("`")[0]
            rows = self.tables[table]
            q = np.array(params["query"], dtype=np.float64)
            m = np.array([r["embedding"] for r in rows], dtype=np.float64)
            dist = 1 - (m @ q) / (np.linalg.norm(m, axis=1) * np.linalg.norm(q))
            order = sorted(range(len(rows)), key=lambda i: (dist[i], rows[i]["id"]))[: params["k"]]
            return _Job({"id": rows[i]["id"], "distance": float(dist[i])} for i in order)
        table = sql.split("FROM `")[1].split("`")[0]
        today = [r for r in self.tables.get(table, []) if str(r["day"]) == str(params["day"])]
        mine = sum(r["visitor"] == params["visitor"] for r in today)
        return _Job([{"mine": mine, "total": len(today)}])
