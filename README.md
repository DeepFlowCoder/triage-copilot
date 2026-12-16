# triage-copilot

Triage Copilot compares Gemini, Claude, GPT and a local open model on public CFPB complaint
triage, with a calibrated cascade, a RAG drafting agent and an MCP server.

**Status: piece 1 of 6 (repo, data, date splits, copy removal).** No model is called yet and no API key is needed.

## Data

Source: the CFPB [Consumer Complaint Database Narratives Archive][archive] (complaints received
December 2011 through 14 August 2026; the CFPB stopped publishing narratives on that date, so the
archive is fixed). The live `complaints.csv` no longer has a narrative column.

- Product: `Money transfer, virtual currency, or money service`, complaints with a narrative,
  received 2021-01-01 to 2026-08-14 (109,232 complaints; above the 20,000 threshold, so
  `Prepaid card` is not added).
- Label: the `issue` field; issues under 1% of the training split become `Other`
  (`data/labels.json`). `sub_product` is kept as a secondary label.
- Date splits, so no model sees the future: train 2021-2024 (33,791), validation 2025 (18,922),
  test 2026 (9,662). These are the counts after the copy removal described below.
- Each record carries `company` and `company_response` (the CFPB field "Company response to
  consumer"), which later pieces use as the outcome of the case.
- Committed sets, both drawn from the test split and stratified by label: `data/bank.jsonl`
  (2,000) and `data/gold_candidates.jsonl` (200). They are disjoint, 100 to 3,000 characters
  long, and screened for card numbers (Luhn), emails, phone numbers and SSNs.
- `data/MANIFEST.json` records source checksums, the copy-removal rule, what was removed from
  each split and why, counts and file hashes.

### Near-copy removal and the January 2025 wave

January 2025 holds 41,618 narratives; a normal month has 1,500 to 2,600. About 29,000 of them
are near copies of two form letters, one against Cash App (Block) and one against Zelle (Early
Warning Services). Left in, they make `Other transaction problem` 70% of validation, against
16% of train and test, and a model could score well on validation by memorizing two templates.

The build therefore applies one rule, in this order:

1. **Near copies are removed across train, validation and test together.** Text is lowercased,
   `XXXX` redaction runs and punctuation are dropped, and each complaint becomes the set of its
   word 5-grams. MinHash (64 permutations, 16 bands of 4) proposes candidate pairs, and a pair
   is merged only when its exact Jaccard similarity is at least 0.8. In each group of copies
   the oldest complaint (by date received, then ID) is kept. This removes 771 from train,
   33,541 from validation and 145 from test.
2. **January 2025 is left out of validation** (12,400 more). Even after step 1 that month is
   69% `Other transaction problem`, still variants of the same two templates. Validation ends
   at 18,922 complaints, 23% `Other transaction problem`.

The bank and the gold candidates are redrawn from the deduplicated test split with the same
stratified rule as before. `tests/test_committed_data.py` checks every pair of committed
records and fails if any two are near copies.

October 2025 has a smaller template wave (35% `Other transaction problem` after step 1). It is
kept: it is much smaller than the January wave and the rule above does not single it out.

```
make data    # download the 20 archive files (~1.5 GB), rebuild, compare with the manifest
make check   # ruff + pytest
```

`make data` prints the same counts and hashes as `data/MANIFEST.json` and fails if they differ.
The full splits land in `data/processed/` (not committed). It only downloads the CFPB archive;
it calls no model and touches no cloud account.

[archive]: https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/

License: MIT.
