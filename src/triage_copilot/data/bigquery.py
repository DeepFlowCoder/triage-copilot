"""Load the splits and committed sets into BigQuery through the `bq` CLI.

The load is the only remote write in the data piece, so it runs only when a project is named
(`TRIAGE_BQ_PROJECT`) and uses whatever `gcloud` sign-in the caller already has; nothing here
reads or stores credentials. The `bq` CLI keeps the package free of dependencies.
"""

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

DEFAULT_DATASET = "triage_copilot"
# Cloud Run is the chosen demo host; BigQuery's US multi-region keeps the dataset free to query
# from any Cloud Run region.
DEFAULT_LOCATION = "US"
SCHEMA = (
    "id:INTEGER,date_received:DATE,product:STRING,sub_product:STRING,"
    "issue:STRING,narrative:STRING,label:STRING"
)
# table name -> JSONL path under the repository root
TABLES = {
    "train": "data/processed/train.jsonl",
    "validation": "data/processed/validation.jsonl",
    "test": "data/processed/test.jsonl",
    "bank": "data/bank.jsonl",
    "gold_candidates": "data/gold_candidates.jsonl",
}

Runner = Callable[[list[str]], None]


def bq_commands(project: str, dataset: str, location: str, root: Path) -> list[list[str]]:
    base = ["bq", f"--project_id={project}", f"--location={location}"]
    cmds = [base + ["mk", "--dataset", "--force", f"{project}:{dataset}"]]
    for table, rel in TABLES.items():
        cmds.append(
            base
            + [
                "load",
                "--replace",
                "--source_format=NEWLINE_DELIMITED_JSON",
                f"{dataset}.{table}",
                str(root / rel),
                SCHEMA,
            ]
        )
    return cmds


def load(root: Path, env: dict[str, str] | None = None, run: Runner | None = None) -> bool:
    """Load every table; return False (and write nothing) when no project is configured."""
    env = os.environ if env is None else env
    project = env.get("TRIAGE_BQ_PROJECT", "")
    if not project:
        return False
    dataset = env.get("TRIAGE_BQ_DATASET", DEFAULT_DATASET)
    location = env.get("TRIAGE_BQ_LOCATION", DEFAULT_LOCATION)
    run = run or (lambda cmd: subprocess.run(cmd, check=True))
    for cmd in bq_commands(project, dataset, location, root):
        run(cmd)
    return True
