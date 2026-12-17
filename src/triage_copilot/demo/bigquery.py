"""Training cases and their embeddings in BigQuery, and the VECTOR_SEARCH that reads them.

`make data` loads nothing here. This module uploads only what the agent searches: the sampled
training complaints with their outcome and the document vectors of the committed index.
"""

from __future__ import annotations

import numpy as np

from triage_copilot.agent import corpus as C
from triage_copilot.agent.embed import DIMENSIONS
from triage_copilot.agent.index import Index

CASES_TABLE = "cases"
USAGE_TABLE = "live_usage"
# A case search reads the id and embedding columns of the 3,000 cases, about 18 MB. BigQuery
# refuses a job that would bill more than its cap, so a larger table cannot run up query bytes.
SEARCH_MAX_BYTES = 24 * 2**20

CASE_SCHEMA = [
    ("id", "STRING", "REQUIRED"),
    ("company_response", "STRING", "REQUIRED"),
    ("label", "STRING", "REQUIRED"),
    ("company", "STRING", "NULLABLE"),
    ("date_received", "STRING", "NULLABLE"),
    ("text", "STRING", "REQUIRED"),
    ("embedding", "FLOAT64", "REPEATED"),
]

# Cosine distance on unit vectors is 1 - dot product, the score the local index returns.
SEARCH_SQL = """
SELECT base.id AS id, distance
FROM VECTOR_SEARCH(
  TABLE `{table}`, 'embedding', (SELECT @query AS embedding),
  top_k => @k, distance_type => 'COSINE')
ORDER BY distance, id
"""


def table_id(project: str, dataset: str, table: str = CASES_TABLE) -> str:
    return f"{project}.{dataset}.{table}"


def case_rows(index: Index) -> list[dict]:
    """One row per case document of the index, with the vector the local search uses."""
    rows = []
    for i, doc in enumerate(index.docs):
        if doc.kind != C.CASE:
            continue
        vec = index.vectors[i]
        if len(vec) != DIMENSIONS:
            raise ValueError(f"{doc.id}: vector has {len(vec)} values, expected {DIMENSIONS}")
        rows.append(
            {
                "id": doc.id,
                "company_response": doc.meta["company_response"],
                "label": doc.meta["label"],
                "company": doc.meta.get("company", ""),
                "date_received": doc.meta.get("date_received", ""),
                "text": doc.text,
                "embedding": [float(x) for x in vec],
            }
        )
    return rows


def upload_cases(client, project: str, dataset: str, index: Index) -> int:
    """Replace the cases table with the index's cases; returns the rows the table holds."""
    from google.cloud import bigquery

    rows = case_rows(index)
    if not rows:
        raise ValueError("the index holds no cases to upload")
    target = table_id(project, dataset)
    job = client.load_table_from_json(
        rows,
        target,
        job_config=bigquery.LoadJobConfig(
            schema=[bigquery.SchemaField(n, t, mode=m) for n, t, m in CASE_SCHEMA],
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        ),
    )
    job.result()
    loaded = client.get_table(target).num_rows
    if loaded != len(rows):
        raise RuntimeError(f"{target} holds {loaded} rows after loading {len(rows)}")
    return loaded


class BigQueryCases:
    """`RemoteCases` over one table; the table must hold exactly the local index's cases."""

    def __init__(self, client, project: str, dataset: str, expected_cases: int):
        self.client, self.table = client, table_id(project, dataset)
        self.expected = expected_cases
        self._checked = False

    def _check_count(self) -> None:
        held = self.client.get_table(self.table).num_rows
        if held != self.expected:
            raise ValueError(f"{self.table} holds {held} cases, the local index {self.expected}")
        self._checked = True

    def search(self, query: np.ndarray, k: int) -> list[tuple[str, float]]:
        from google.cloud import bigquery

        if not self._checked:
            self._check_count()
        job = self.client.query(
            SEARCH_SQL.format(table=self.table),
            job_config=bigquery.QueryJobConfig(
                query_parameters=[
                    bigquery.ArrayQueryParameter("query", "FLOAT64", [float(x) for x in query]),
                    bigquery.ScalarQueryParameter("k", "INT64", k),
                ],
                maximum_bytes_billed=SEARCH_MAX_BYTES,
            ),
        )
        return [(row["id"], 1.0 - float(row["distance"])) for row in job.result()]
