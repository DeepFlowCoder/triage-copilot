# triage-copilot

Triage Copilot compares Gemini, Claude, GPT and a local open model on public CFPB complaint
triage, with a calibrated cascade, a RAG drafting agent and an MCP server.

**Status: piece 1 of 6 (repo, data, date splits).** No model is called yet and no API key is needed.

## Data

Source: the CFPB [Consumer Complaint Database Narratives Archive][archive] (complaints received
December 2011 through 14 August 2026; the CFPB stopped publishing narratives on that date, so the
archive is fixed). The live `complaints.csv` no longer has a narrative column.

- Product: `Money transfer, virtual currency, or money service`, complaints with a narrative,
  received 2021-01-01 to 2026-08-14 (109,232 complaints; above the 20,000 threshold, so
  `Prepaid card` is not added).
- Label: the `issue` field; issues under 1% of the training split become `Other`
  (`data/labels.json`). `sub_product` is kept as a secondary label.
- Date splits, so no model sees the future: train 2021-2024 (34,562), validation 2025 (64,863),
  test 2026 (9,807).
- Committed sets, both drawn from the test split and stratified by label: `data/bank.jsonl`
  (2,000) and `data/gold_candidates.jsonl` (200). They are disjoint, 100 to 3,000 characters
  long, and screened for card numbers (Luhn), emails, phone numbers and SSNs.
- `data/MANIFEST.json` records source checksums, counts and file hashes.

Known shift: 2025 has 64,863 complaints with narrative, about 45,000 of them
`Other transaction problem`, so the validation label mix differs sharply from train and test.
Later pieces choose thresholds on validation with that in mind.

```
make data    # download the 20 archive files (~1.5 GB), rebuild, compare with the manifest
make check   # ruff + pytest
```

`make data` prints the same counts and hashes as `data/MANIFEST.json` and fails if they differ.
The full splits land in `data/processed/` (not committed).

### BigQuery (Cloud Run demo)

After the manifest check, `make data` loads five tables (`train`, `validation`, `test`, `bank`,
`gold_candidates`) into BigQuery with the `bq` CLI, replacing them on each run. It writes to Google
Cloud only when you name a project, using your own `gcloud auth login`; the repository stores no
credentials. Without a project it prints a notice and skips the load.

```
TRIAGE_BQ_PROJECT=my-project make data         # dataset triage_copilot, location US
TRIAGE_BQ_DATASET=... TRIAGE_BQ_LOCATION=...   # optional overrides
uv run triage-data --no-bigquery               # never load
```

The load has not been run against a real project; tests check the exact `bq` commands only.

[archive]: https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/

License: MIT.
