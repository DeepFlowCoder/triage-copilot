"""BigQuery stand-ins for tests.

`FakeBigQuery` replaces the client: it stores loaded rows, answers the queries the demo sends
(VECTOR_SEARCH over the cases table, request counts and inserts on the usage table) and keeps each
table's partitioning. It reads the query parameters the code passes and ranks by cosine distance
itself, so a test fails if the code sends the wrong table, parameters or column names; it cannot
prove that the real service accepts the SQL.

`TableApi` replaces only the HTTP session under the real `google.cloud.bigquery.Client`: it answers
tables.get and tables.patch for one table and keeps every request, so a test sees the exact bytes
the library would send to BigQuery.
"""

from __future__ import annotations

import copy
import json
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
        self.partitioning: dict[str, object] = {}  # table id -> bigquery.TimePartitioning

    def load_table_from_json(self, rows, target, job_config=None):
        self.load_calls.append((target, job_config))
        if job_config.write_disposition == "WRITE_TRUNCATE":
            self.tables[target] = []
        self.tables.setdefault(target, []).extend(rows)
        return _Job()

    def get_table(self, target):
        return SimpleNamespace(
            table_id=target,
            num_rows=len(self.tables.get(target, [])),
            time_partitioning=copy.deepcopy(self.partitioning.get(target)),
        )

    def update_table(self, table, fields):
        if "time_partitioning" in fields:
            self.partitioning[table.table_id] = copy.deepcopy(table.time_partitioning)
        return table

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


class _Response:
    def __init__(self, body: dict):
        self.status_code, self.headers = 200, {"content-type": "application/json"}
        self.content = json.dumps(body).encode()

    def json(self):
        return json.loads(self.content)


class TableApi:
    """One table resource behind the BigQuery REST API, as `_http` of a real client."""

    is_mtls = False  # the client reads it to choose between the API's plain and mTLS hosts

    def __init__(self, resource: dict):
        self.resource = resource
        self.requests: list[tuple[str, str, dict | None]] = []

    def request(self, method, url, data=None, headers=None, timeout=None, **_):
        body = json.loads(data) if data else None
        self.requests.append((method, url.split("?")[0], body))
        if method == "PATCH":
            self.resource = {**self.resource, **body}
        return _Response(self.resource)
