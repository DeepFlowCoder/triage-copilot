# triage-copilot

Triage Copilot compares Gemini, Claude, GPT and a local open model on public CFPB complaint
triage, with a calibrated cascade, a RAG drafting agent and an MCP server.

**Status: piece 2 of 6 (multi-model evals).** The evaluation tables below are replayed from a committed response cache; no API key is needed to reproduce them.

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

## Evals

`triage-evals` sends each complaint to several models with one versioned prompt
(`prompts/triage_v1.md`) and scores the JSON answers (`problem`, `product`, `confidence`,
`reason`) against the CFPB `issue` after the folding in `data/labels.json` (rare issues are
`Other`).

- Providers go through [LiteLLM](https://github.com/BerriAI/litellm), pinned by `uv.lock`. Models,
  provider spending caps (US$30 in total) and dated prices live in `config/prices.yaml`.
- Small models and the local open model answer the 2,400 complaints (bank 2,000, gold candidates
  200, Spanish mirror 200); the stronger models answer the 400 gold and Spanish complaints.
- The Spanish mirror (`data/gold_es.jsonl`) is a machine translation of the gold candidates, marked
  `synthetic`; it measures the drop in Spanish and is not a Spanish test set.
- Gold candidates where the CFPB label is not the majority of the three strong models are flagged
  (`results/gold_flags.jsonl`) and reviewed by a person before the gold numbers are final.
  The gold rows in the table below were scored before that review and are provisional until it
  is applied; step 5 below rescores every model at no cost.
- Claude Sonnet 5.5 often writes a malformed JSON object, then "Wait..." and a corrected one. The
  parser accepts one object only, so those answers count as invalid and wrong and cast no vote in the
  gold flags; this is why its valid-JSON rate is far below the other models'.
- Every answer is cached by model, prompt and complaint text in `results/cache/`. Each cache entry
  keeps the tokens, latency and cost of the original call, so tables are reproducible offline.
  `results/spend.csv` is derived from the cache; the budget brake reads the same entries, so a
  restart never forgets what was spent.
- Metrics: accuracy and macro F1 with 95% percentile bootstrap intervals (1,000 resamples, fixed
  seed), share of valid JSON, cost per 1,000 complaints from the token counts and the dated prices,
  latency p50 and p95 (nearest rank), and the accuracy drop from English gold to Spanish mirror
  on the same complaints.

Order of commands for a full run (each is cached, so a stopped run resumes where it left off):

```
uv run triage-evals translate                  # 1. build data/gold_es.jsonl; run is blocked without it
uv run triage-evals run                        # 2. all models on their sets; writes results/ and the table below
uv run triage-evals flags                      # 3. results/gold_flags.jsonl from the three strong models
# 4. a person reviews the flagged candidates and writes data/gold_review.jsonl
uv run triage-evals run                        # 5. rescore every model on the reviewed gold; all cached, no cost
uv run triage-evals run --offline --check      # replay the cache with no keys; CI runs this
uv run triage-evals run --free-only --sample 300   # free-tier Gemini and the local model only
```

Gemini and the local model answer at temperature 0; the Claude and GPT-6 models reject that setting, so they answer at the only temperature they support (their default, 1) and a rerun without the cache may not repeat their answers exactly.

`--min-interval SECONDS` (on `translate`, default 4.5, and on `run`, default 0) spaces provider calls apart; Gemini's free tier allows 15 requests a minute, so run its models with `--workers 1 --min-interval 4.5`.

`data/gold_review.jsonl` holds one JSON object per reviewed candidate: `{"id": <complaint id>,
"decision": "keep" | "drop" | "relabel", "label": <problem label, only for relabel>}`. `drop`
removes the complaint from both gold sets and `relabel` replaces the CFPB label as the truth.
If any call fails, `run` prints how many complaints are unanswered, writes no table and exits 1;
the answers already received stay cached, so rerunning fills the rest. An answer cut off at the
output cap is kept in the cache only for its cost; it is never replayed or scored.

Keys are read from the environment variables LiteLLM expects (`GEMINI_API_KEY`,
`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`) and are never committed.

<!-- evals:start -->
| Model | Set | n | Accuracy % (95% CI) | Macro F1 % (95% CI) | Valid JSON % | US$ per 1,000 | p50 s | p95 s |
|---|---|---:|---|---|---:|---:|---:|---:|
| claude-haiku-5-5 | bank | 2000 | 46.7 [44.5, 48.9] | 31.4 [28.6, 34.1] | 98.2 | 0.2433 | 1.79 | 2.87 |
| gemini-3.1-flash-lite | bank | 2000 | 47.5 [45.1, 49.7] | 31.6 [29.1, 34.2] | 98.9 | 0.2323 | 0.79 | 2.28 |
| gpt-6-luna | bank | 2000 | 45.8 [43.4, 47.8] | 31.5 [28.7, 33.9] | 95.5 | 0.1540 | 2.24 | 4.28 |
| qwen3-4b-instruct-q4 | bank | 2000 | 37.4 [35.2, 39.6] | 19.5 [17.2, 21.8] | 98.7 | 0.0000 | 24.65 | 37.00 |
| claude-haiku-5-5 | gold | 200 | 50.5 [43.5, 57.5] | 32.3 [23.2, 39.9] | 99.0 | 0.2390 | 1.83 | 3.04 |
| claude-sonnet-5-5 | gold | 200 | 29.0 [23.0, 36.0] | 25.0 [17.4, 33.2] | 48.5 | 3.1991 | 1.55 | 2.54 |
| gemini-3.1-flash-lite | gold | 200 | 51.5 [44.5, 58.5] | 34.5 [26.4, 42.6] | 100.0 | 0.2274 | 0.82 | 1.90 |
| gemini-4-hydrogen | gold | 200 | 51.5 [44.5, 59.0] | 30.5 [24.7, 37.9] | 100.0 | 9.2264 | 4.85 | 12.84 |
| gpt-6-2-sol | gold | 200 | 50.0 [43.0, 57.0] | 33.7 [25.1, 41.9] | 100.0 | 1.7473 | 2.06 | 3.38 |
| gpt-6-luna | gold | 200 | 46.5 [39.5, 53.5] | 31.2 [23.0, 39.0] | 97.5 | 0.1509 | 2.25 | 4.47 |
| qwen3-4b-instruct-q4 | gold | 200 | 41.0 [34.5, 48.0] | 17.1 [14.0, 21.7] | 99.5 | 0.0000 | 23.39 | 37.17 |
| claude-haiku-5-5 | gold_es | 200 | 48.5 [41.5, 55.5] | 32.1 [23.1, 40.8] | 99.5 | 0.2632 | 1.91 | 3.10 |
| claude-sonnet-5-5 | gold_es | 200 | 30.5 [25.0, 36.5] | 25.0 [17.5, 32.2] | 53.0 | 3.5526 | 1.62 | 2.70 |
| gemini-3.1-flash-lite | gold_es | 200 | 49.0 [42.0, 56.0] | 31.4 [22.7, 38.9] | 99.5 | 0.2389 | 0.86 | 2.08 |
| gemini-4-hydrogen | gold_es | 200 | 49.5 [42.5, 57.0] | 29.1 [23.1, 36.5] | 100.0 | 11.2447 | 5.64 | 13.20 |
| gpt-6-2-sol | gold_es | 200 | 50.0 [43.0, 57.0] | 32.1 [23.9, 39.8] | 100.0 | 1.8402 | 2.01 | 3.24 |
| gpt-6-luna | gold_es | 200 | 46.0 [39.5, 53.0] | 32.3 [23.1, 40.2] | 96.5 | 0.1621 | 2.35 | 4.38 |
| qwen3-4b-instruct-q4 | gold_es | 200 | 39.0 [32.5, 45.5] | 16.1 [13.0, 20.3] | 99.5 | 0.0000 | 20.89 | 36.42 |

| Model | Spanish drop, points (95% CI) | n |
|---|---|---:|
| claude-haiku-5-5 | 2.0 [-1.0, 5.0] | 200 |
| claude-sonnet-5-5 | -1.5 [-8.0, 5.0] | 200 |
| gemini-3.1-flash-lite | 2.5 [0.0, 5.5] | 200 |
| gemini-4-hydrogen | 2.0 [0.0, 4.5] | 200 |
| gpt-6-2-sol | 0.0 [-3.5, 3.5] | 200 |
| gpt-6-luna | 0.5 [-3.5, 4.5] | 200 |
| qwen3-4b-instruct-q4 | 2.0 [-2.0, 6.5] | 200 |
<!-- evals:end -->

License: MIT.
