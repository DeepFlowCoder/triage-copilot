# triage-copilot

A customer case in public data: triage complaints about money-transfer services, measure
whether language models beat a small local model, and say what it would be worth.
Gemini, Claude, GPT and a local open model are compared on CFPB complaints, with a calibrated
cascade, a RAG drafting agent that cites its sources, an MCP server and a public demo.

Built with coding agents (Claude Code), with a person setting the questions, reviewing each
change and deciding every trade-off listed in [`docs/decisions/`](docs/decisions/).

## How it fits together

```mermaid
flowchart LR
  cfpb["CFPB narratives archive"] -->|triage-data| data["data/<br/>date splits, near copies removed,<br/>bank, gold, MANIFEST.json"]
  data --> evals["triage-evals<br/>LiteLLM, results/cache,<br/>spend brake"]
  data --> cascade["triage-cascade<br/>local TF-IDF model,<br/>threshold on validation"]
  evals -->|LLM route| cascade
  data --> agent["triage-agent<br/>cited drafter, verifier,<br/>judge from another provider"]
  evals --> results[("results/")]
  cascade --> results
  agent --> results
  evals -->|triage prompt| mcp["triage-mcp<br/>MCP server: classify,<br/>search, draft"]
  agent --> mcp
  cascade --> demo["Cloud Run demo<br/>Presidio masking, Bandeja<br/>(deploy.yml)"]
  agent --> demo
  demo <--> bq[("BigQuery<br/>vector search, live_usage")]
  results --> pages["GitHub Pages static copy<br/>triage-demo site (pages.yml)"]
  results --> case["triage-case render<br/>README blocks, video script"]
  results --> deck["triage-deck build and posts<br/>deck, case study, post drafts<br/>(presentation.yml)"]
```

Every arrow into `results/` can be replayed offline from the committed caches; every arrow out of
it is a render command, so a changed result file changes the README, the video script, the deck
and the post drafts, and CI fails until they are regenerated.

## Reproduce in 3 commands

With no API key and no cloud account (the first command downloads the pinned packages):

```
uv sync --locked
uv run triage-evals run --offline --check
uv run triage-case render --check
```

The second replays every model answer from `results/cache/`, recomputes the metrics and fails if
they differ from `results/summary.json`. The third recomputes every generated block of this
README and the video script from `results/`, `data/MANIFEST.json` and `config/case.yaml` and fails
if a number differs. CI also replays the cascade (`uv run triage-cascade report --check`) and
both drafting-agent versions (`uv run triage-agent run --offline --check`, then with
`--prompt agent_v2`).

## The problem

A company that moves money receives a steady stream of written complaints. Someone has to read
each one, decide what it is about (fraud, a blocked wallet, a wrong amount, a fee), send it to the
right team and write a first reply that does not promise what the policy forbids. That reading is
slow and repetitive, and a wrong route costs days.

The case asks one question: **how much of that first step can software do, at what quality and
cost, and how would we know it is safe to rely on?** The public CFPB complaint narratives stand in
for the client's inbox, because a real inbox cannot be published.

## Discovery questions

What I would ask a real client before building, and what I assumed in its place. The answers
change the design more than the choice of model does.

| Question | Why it matters | What this case assumes |
|---|---|---|
| How many complaints a month, and how fast must each be routed? | Sets the value of automation and the latency budget. | 5,000 a month (`config/case.yaml`). |
| What are the categories, who chose them, and how often do people disagree? | Accuracy cannot exceed label quality. | The CFPB `issue` the consumer picked, which is noisy ([gold review](docs/gold-review.md)). |
| What does a wrong route cost compared with a slow one? | Sets how cautious the confidence threshold must be. | Unknown; the cascade reports accuracy and cost, and a person reviews every answer. |
| Which complaints must never reach an outside model (card numbers, health, minors)? | Decides local versus hosted models. | The demo masks personal data before any model sees the text and refuses what the old pattern check still finds ([Personal data](#personal-data)). |
| What does a reviewer do with a suggestion: accept, edit or ignore? | Decides the real time saved. | A review of 1 to 2 minutes, an assumption. |
| Which languages arrive? | Needs its own test data. | English data, plus a machine-translated Spanish mirror that measures the drop. |
| Which past cases and policies may a reply cite? | Defines the retrieval corpus and what counts as a supported claim. | Training complaints with the company's response, Regulation E and a synthetic policy. |
| Does it drift? | Models trained on last year degrade silently. | Monthly drift on 2026 data, below. |

## Metrics

- **Accuracy and macro F1** against the CFPB `issue` folded to 12 labels (`data/labels.json`),
  with 95% bootstrap intervals, because a single percentage hides how few complaints some labels
  have.
- **Cost per 1,000 complaints** from token counts and dated prices (`config/prices.yaml`), and
  total spend against a fixed cap.
- **Latency** p50 and p95.
- **Valid JSON share**: an answer that cannot be parsed counts as wrong.
- **Spanish drop**: the accuracy lost between the English gold set and its translation.
- **Faithfulness of drafts**: the share of drafted replies where every claim is supported by what
  it cites, judged by a model from a different provider than the drafter.
- **Drift**: label distribution (PSI) and accuracy by month.

## Decisions

Each one has a page with the context, the choice and what it gives up.

1. [Date splits and one product](docs/decisions/0001-date-splits-and-one-product.md)
2. [Remove near copies and leave out January 2025](docs/decisions/0002-near-copies-and-january-2025.md)
3. [Evaluate several models through one prompt, cache and spend cap](docs/decisions/0003-multi-model-evals-with-a-cache-and-a-cap.md)
4. [Choose the cascade threshold on validation, never on test](docs/decisions/0004-cascade-threshold-on-validation.md)
5. [A drafting agent whose every claim cites a source, checked by a judge from another provider](docs/decisions/0005-cited-agent-and-independent-judge.md)
6. [A public demo with hard usage limits](docs/decisions/0006-public-demo-with-hard-limits.md)
7. [Keep the public demo inside the always-free tier, with two stops](docs/decisions/0007-free-tier-with-two-stops.md)
8. [A complaint inbox that corrects the model, with no session memory](docs/decisions/0008-bandeja-corrections-without-session-memory.md)
9. [A keep-or-revert loop for the local model, a richer LLM prompt, and a cascade that did not win](docs/decisions/0009-keep-or-revert-loop-and-triage-v2.md)
10. [One interface for the live demo, the Pages copy and the Bandeja, without Gradio](docs/decisions/0010-one-interface-without-gradio.md)

## Results, cost and ROI

Every number in this block is generated by `uv run triage-case render` from the files in
`results/`, `data/MANIFEST.json` and `config/case.yaml`; CI fails if the README differs.

<!-- case:start -->
**Data.** 33,791 complaints to train on (2021 to 2024), 18,922 to validate (2025, January left out) and 9,662 to test (2026). The build removed 34,457 near copies of form letters and 12,400 more complaints from January 2025.

| Route (test bank, n=2,000) | Accuracy % (95% CI) | US$ per 1,000 |
|---|---|---:|
| Always answer `Fraud or scam` | 30.9 [28.9, 32.9] | 0.0000 |
| Local TF-IDF and logistic regression | 51.4 [49.1, 53.7] | 0.0000 |
| gemini-3.1-flash-lite (free text) | 47.5 [45.1, 49.7] | 0.2323 |
| claude-haiku-5-5 (JSON schema, triage_v2) | 47.4 [45.1, 49.6] | 0.4718 |
| claude-haiku-5-5 (free text) | 46.7 [44.5, 48.9] | 0.2433 |
| gpt-6-luna (JSON schema, triage_v2) | 46.5 [44.1, 48.5] | 0.3058 |
| gpt-6-luna (free text) | 45.8 [43.4, 47.8] | 0.1540 |
| qwen3-4b-instruct-q4 (free text) | 37.4 [35.2, 39.6] | 0.0000 |
| Cascade, coverage rule, threshold 0.00 | 51.4 [49.1, 53.7] | 0.0000 |
| Cascade, accuracy-first rule, threshold 0.46 | 50.2 [48.0, 52.6] | 0.2483 |

**Cost.** Everything in this repository, evaluations and drafting agent included, cost US$20.17 of a US$30 cap (anthropic US$8.27, gemini US$7.45, local US$0.00, openai US$4.45). Drafting a cited reply costs, per 1,000 complaints: claude-haiku-5-5 US$2.20, gemini-3.1-flash-lite US$3.80, gpt-6-luna US$1.29; with `agent_v2`'s verifier and repair round: claude-haiku-5-5 US$3.92, gemini-3.1-flash-lite US$5.45, gpt-6-luna US$1.94.

**ROI.** Measured, with the coverage-rule cascade: it answers 100% of complaints without an LLM, so its model cost is US$0 against US$0.4718 per 1,000 for the LLM route alone. Assumed (the public data cannot measure them): the minutes, the hourly cost and the volume in `config/case.yaml`. Every answer is reviewed by a person, and engineering time to adopt it is not counted.

| Scenario (5,000 complaints a month, US$20 an hour) | Minutes by hand | Minutes to review | Manual US$ a month | With the cascade US$ a month | Saved US$ a month | Hours saved |
|---|---:|---:|---:|---:|---:|---:|
| Cautious | 3 | 2 | 5,000 | 3,333 | 1,667 | 83 |
| Base | 4 | 1.5 | 6,667 | 2,500 | 4,167 | 208 |
| Optimistic | 5 | 1 | 8,333 | 1,667 | 6,667 | 333 |
<!-- case:end -->

### What the numbers say

Generated by `uv run triage-case render` from the same files as the block above.

<!-- case-findings:start -->
- **A small local model still beats every language model on the bank, and the cascade did not change
  that.** On the 2,000-complaint test bank the local model scores 51.4% [49.1, 53.7] and the best
  language model, gemini-3.1-flash-lite (free text), 47.5% [45.1, 49.7]; the two intervals overlap,
  so the lead is small. The keep-or-revert loop
  ([decision](docs/decisions/0009-keep-or-revert-loop-and-triage-v2.md)) raised macro F1 on its
  confirm fold from 27.1% to 34.1%, while accuracy there moved from 44.1% to 43.6%. The richer
  `triage_v2` prompt moved claude-haiku-5-5 from 46.7% to 47.4% and gpt-6-luna from 45.8% to 46.5%.
  The coverage rule answers 100% of the bank locally, so that cascade equals the local model. The
  accuracy-first rule (threshold 0.46) answered 47.9% of the bank locally, sent the rest to the LLM
  and scored 50.2%, below the local model alone: it won on validation (46.4% against 44.4% for the
  coverage rule) and lost on test.
- **All accuracies are modest.** The best route reaches 51.4% on the bank, and the best row on the
  gold set, gpt-6-luna (JSON schema, triage_v2), 54.0%. The label is what a consumer chose from a
  menu, and the models see no sub-product. For 102 of 200 gold candidates the three strong models'
  majority disagrees with that label or has none, so much of the gap may be label noise rather than
  model weakness; the reviewed gold set will show how much.
- **Strong models cost more per complaint and are not clearly better.** On the gold set the strong
  models cost US$1.75 to US$9.23 per 1,000 complaints, about 4 to 61 times the US$0.15 to US$0.47 of
  the small ones. The best strong row, claude-sonnet-5-5 (JSON schema) at 52.5% [46.0, 59.0], and
  the best small row, gpt-6-luna (JSON schema, triage_v2) at 54.0% [47.0, 61.0], have overlapping
  intervals (Evals table below).
- **Verify and repair made the cited drafts far more faithful, at a higher cost.** With the same
  judges as before, faithful drafts rose from 8 to 59 of 100 for claude-haiku-5-5, from 14 of 98 to
  79 of 100 for gemini-3.1-flash-lite and from 83 to 97 of 100 for gpt-6-luna; no after interval
  overlaps its before interval (table under "Verify and repair" below). Cost per 1,000 drafts rose
  from US$2.20 to US$3.92 (claude-haiku-5-5), from US$3.80 to US$5.45 (gemini-3.1-flash-lite) and
  from US$1.29 to US$1.94 (gpt-6-luna). The judges still differ in strictness: on the same 100
  `agent_v2` gemini-3.1-flash-lite drafts, gpt-6-2-sol marks 79 faithful and claude-sonnet-5-5 92
  (Cohen's kappa 0.18), so the rates stay provisional until a person rates 30 drafts
  ([`docs/judge-review.md`](docs/judge-review.md)).
- **The ROI is an assumption, not a measurement.** The model cost is measured: US$0 per 1,000
  complaints for the coverage-rule cascade against US$0.4718 for the LLM route alone. The value,
  US$1,667 to US$6,667 a month across the scenarios above, is the minutes a reviewer saves, which
  only the client's inbox can measure.
<!-- case-findings:end -->

## Limits

<!-- case-limits:start -->
- One product (`Money transfer, virtual currency, or money service`) and one regulator's data. The
  CFPB stopped publishing narratives on 14 August 2026, so there is no live stream to test on.
- Labels are the consumer's pick, not a ruling. The gold review by a person has not been done, so
  gold and Spanish rows are provisional ([`docs/gold-review.md`](docs/gold-review.md)).
- The Spanish set is machine translation of English text, not real Spanish complaints.
- The faithfulness judge has not been checked against a person. On the gemini-3.1-flash-lite drafts
  both judges read, they agree on 82% of the `agent_v1` drafts (Cohen's kappa 0.45) and 79% of the
  `agent_v2` drafts (kappa 0.18).
- The verifier is never the drafter's provider nor one of the judges, but claude-haiku-5-5 verifies
  gemini-3.1-flash-lite's drafts and shares a provider with claude-sonnet-5-5, one of its judges.
- 3 of the 7 model prices come from third-party listings, marked `verified: secondary` in
  `config/prices.yaml`.
- claude-sonnet-5-5 in free text returned valid JSON for 48.5% of the gold set, and the parser
  counts the rest as wrong; that row (29.0% on gold) understates the model. Asked through the
  provider's JSON-schema output mode with the same prompt it scores 52.5% with 100.0% valid, so
  compare it on the JSON schema row. The other strong models (gemini-4-hydrogen and gpt-6-2-sol)
  were asked in free text only.
- The drafting agent's policy is a synthetic company policy, not a real one.
- The ROI time figures are assumptions.
<!-- case-limits:end -->

## Next steps

<!-- case-next:start -->
1. Run the gold review of the 102 flagged candidates and the 30-draft judge review in the Bandeja,
   then rescore offline at no cost.
2. Replay the same pipeline on the client's labelled sample and replace the assumptions in
   `config/case.yaml` with measured minutes.
3. Add features (sub-product, company) for the labels the local model confuses: on its confirm fold
   the loop's spec lifted macro F1 but not accuracy, and the CPU encoder fine-tune was not kept.
4. Add the company's response as a target, to predict resolution as well as category.
5. Keep the drift report on a monthly schedule once a live feed exists.
<!-- case-next:end -->

## Try it

- Public demo: <https://triage-copilot-vakaxedora-uc.a.run.app>. It scales to zero, so the first
  visit after a quiet period waits while an instance starts. It pauses when one of its two cost
  stops acts: after the Cloud Run spend cap it answers 503 until the first of the next month, and
  after the billing stop it is off until the owner brings it back with the three steps in
  [Cost](#cost-the-always-free-tier-and-two-stops).
- Always-on page: <https://deepflowcoder.github.io/triage-copilot/>. A static copy with the 14
  precomputed examples, the evals and agent tables, the ROI calculator and the Bandeja, in Spanish.
  It needs no server, so it keeps working while the live demo is paused. The Bandeja there loads
  one JSON bundle of the 200 gold candidates with their drafts and the local model's answers, keeps
  corrections in the browser and exports the same three files; its Calidad tab counts decisions and
  links the live demo to recompute accuracy and kappa. It cannot classify a pasted complaint.
- Locally, with no key: `uv run triage-demo serve`, then open http://localhost:8080.
- A 3-minute walkthrough script is in [`docs/video-script.md`](docs/video-script.md), generated from
  `results/` by `uv run triage-case render`.
- Without the public demo: [`docs/mcp/README.md`](docs/mcp/README.md) connects the tools to
  Claude Desktop or the Gemini CLI.

## Presentation

A slide deck (with a slide on the Bandeja and one on faithful drafts before and after verify and
repair), social images, a one-page case study (English and
Spanish) and a [support operations kit](docs/support-ops-kit/README.md) for people who run a queue,
including a page on [reviewing with the Bandeja](docs/support-ops-kit/reviewing-with-the-bandeja.md). The deck,
images and case study are drawn from `results/` by `uv run triage-deck build --out site/presentation`
(needs Chrome; the images are built by the presentation workflow and not committed). Post drafts
for the author to publish are in [`docs/social/`](docs/social/README.md).

## Technical reference

The sections below document how each piece works and how to reproduce it.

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
make e2e     # a person's journeys in Chrome against the local app; needs Chrome installed
```

`make data` prints the same counts and hashes as `data/MANIFEST.json` and fails if they differ.
The full splits land in `data/processed/` (not committed). It only downloads the CFPB archive;
it calls no model and touches no cloud account.

[archive]: https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/

## Evals

`triage-evals` sends each complaint to several models with a versioned prompt
(`prompts/triage_v1.md`, or `prompts/triage_v2.md` for the rows marked `triage_v2`) and scores the JSON answers (`problem`, `product`, `confidence`,
`reason`) against the CFPB `issue` after the folding in `data/labels.json` (rare issues are
`Other`).

- Providers go through [LiteLLM](https://github.com/BerriAI/litellm), pinned by `uv.lock`. Models,
  provider spending caps (US$30 in total) and dated prices live in `config/prices.yaml`.
- Small models and the local open model answer the 2,400 complaints (bank 2,000, gold candidates
  200, Spanish mirror 200); the stronger models answer the 400 gold and Spanish complaints. The
  `triage_v2` rows (Haiku and Luna) also answer the 999-complaint validation sample, which
  chooses the cascade's route and threshold.
- The Spanish mirror (`data/gold_es.jsonl`) is a machine translation of the gold candidates, marked
  `synthetic`; it measures the drop in Spanish and is not a Spanish test set.
- Gold candidates where the CFPB label is not the majority of the three strong models are flagged
  (`results/gold_flags.jsonl`, 102 of 200) for a manual review by a person, described in
  [`docs/gold-review.md`](docs/gold-review.md). That review has not been done yet, so the gold rows
  in the table below use the CFPB labels and are provisional; step 5 below rescores every model at
  no cost once it is.
- Claude Sonnet 5.5 in free text often writes a malformed JSON object, then "Wait..." and a
  corrected one. The parser accepts one object only, so those answers count as invalid and wrong
  and cast no vote in the gold flags; this is why its valid-JSON rate is far below the other
  models'. The `Output` column of the table marks how each row was asked: `free text` is the
  prompt alone; `JSON schema` sends the same `triage_v1` prompt plus the provider's constrained
  output mode (`output_config.format` for Anthropic, `response_format` through LiteLLM for the
  others). Sonnet 5.5 has been rerun that way (`triage-evals run --models claude-sonnet-5-5
  --sets gold gold_es --protocol json_schema`), and so have Haiku and Luna with `triage_v2`
  (`triage-evals run --models claude-haiku-5-5 gpt-6-luna --sets validation bank gold
  --protocol json_schema --prompt triage_v2`). The 102 gold flags were not recomputed: they still
  come from the free-text rows, so the review list is the one already committed.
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
# 4. a person reviews the flagged candidates in the Bandeja and exports data/gold_review.jsonl (docs/gold-review.md)
uv run triage-evals run --offline              # 5. rescore every model on the reviewed gold; no calls, no cost
uv run triage-evals run --offline --check      # replay the cache with no keys; CI runs this
uv run triage-evals run --free-only --sample 300   # free-tier Gemini and the local model only
```

Gemini and the local model answer at temperature 0; the Claude and GPT-6 models reject that setting, so they answer at the only temperature they support (their default, 1) and a rerun without the cache may not repeat their answers exactly.

`--min-interval SECONDS` (on `translate`, default 4.5, and on `run`, default 0) spaces provider calls apart; Gemini's free tier allows 15 requests a minute, so run its models with `--workers 1 --min-interval 4.5`.

`docs/gold-review.md` describes `data/gold_review.jsonl` and the rules for writing it;
`triage-evals` refuses a review that breaks them. If any call fails, `run` prints how many
complaints are unanswered, writes no table and exits 1; the answers already received stay cached,
so rerunning fills the rest. An answer cut off at the output cap is kept in the cache only for its
cost; it is never replayed or scored.

Keys are read from the environment variables LiteLLM expects (`GEMINI_API_KEY`,
`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`) and are never committed.

<!-- evals:start -->
| Model | Output | Set | n | Accuracy % (95% CI) | Macro F1 % (95% CI) | Valid JSON % | US$ per 1,000 | p50 s | p95 s |
|---|---|---|---:|---|---|---:|---:|---:|---:|
| claude-haiku-5-5 | free text | bank | 2000 | 46.7 [44.5, 48.9] | 31.4 [28.6, 34.1] | 98.2 | 0.2433 | 1.79 | 2.87 |
| claude-haiku-5-5 | JSON schema, triage_v2 | bank | 2000 | 47.4 [45.1, 49.6] | 33.6 [30.6, 36.3] | 100.0 | 0.4718 | 1.49 | 2.79 |
| gemini-3.1-flash-lite | free text | bank | 2000 | 47.5 [45.1, 49.7] | 31.6 [29.1, 34.2] | 98.9 | 0.2323 | 0.79 | 2.28 |
| gpt-6-luna | free text | bank | 2000 | 45.8 [43.4, 47.8] | 31.5 [28.7, 33.9] | 95.5 | 0.1540 | 2.24 | 4.28 |
| gpt-6-luna | JSON schema, triage_v2 | bank | 2000 | 46.5 [44.1, 48.5] | 34.2 [31.1, 37.1] | 100.0 | 0.3058 | 1.98 | 4.01 |
| qwen3-4b-instruct-q4 | free text | bank | 2000 | 37.4 [35.2, 39.6] | 19.5 [17.2, 21.8] | 98.7 | 0.0000 | 24.65 | 37.00 |
| claude-haiku-5-5 | JSON schema, triage_v2 | validation | 999 | 43.2 [40.2, 46.4] | 32.4 [28.2, 36.0] | 100.0 | 0.4546 | 1.39 | 2.87 |
| gemini-3.1-flash-lite | free text | validation | 999 | 41.4 [38.3, 44.5] | 28.7 [24.9, 31.7] | 98.7 | 0.2220 | 0.82 | 2.91 |
| gpt-6-luna | JSON schema, triage_v2 | validation | 999 | 42.9 [40.0, 46.2] | 33.1 [28.9, 36.6] | 100.0 | 0.3031 | 2.06 | 4.21 |
| claude-haiku-5-5 | free text | gold | 200 | 50.5 [43.5, 57.5] | 32.3 [23.2, 39.9] | 99.0 | 0.2390 | 1.83 | 3.04 |
| claude-haiku-5-5 | JSON schema, triage_v2 | gold | 200 | 50.0 [43.0, 57.0] | 36.2 [25.6, 44.6] | 100.0 | 0.4682 | 1.52 | 2.74 |
| claude-sonnet-5-5 | free text | gold | 200 | 29.0 [23.0, 36.0] | 25.0 [17.4, 33.2] | 48.5 | 3.1991 | 1.55 | 2.54 |
| claude-sonnet-5-5 | JSON schema | gold | 200 | 52.5 [46.0, 59.0] | 34.5 [25.3, 43.2] | 100.0 | 3.7311 | 1.69 | 2.44 |
| gemini-3.1-flash-lite | free text | gold | 200 | 51.5 [44.5, 58.5] | 34.5 [26.4, 42.6] | 100.0 | 0.2274 | 0.82 | 1.90 |
| gemini-4-hydrogen | free text | gold | 200 | 51.5 [44.5, 59.0] | 30.5 [24.7, 37.9] | 100.0 | 9.2264 | 4.85 | 12.84 |
| gpt-6-2-sol | free text | gold | 200 | 50.0 [43.0, 57.0] | 33.7 [25.1, 41.9] | 100.0 | 1.7473 | 2.06 | 3.38 |
| gpt-6-luna | free text | gold | 200 | 46.5 [39.5, 53.5] | 31.2 [23.0, 39.0] | 97.5 | 0.1509 | 2.25 | 4.47 |
| gpt-6-luna | JSON schema, triage_v2 | gold | 200 | 54.0 [47.0, 61.0] | 34.7 [25.7, 42.3] | 100.0 | 0.3007 | 2.03 | 3.55 |
| qwen3-4b-instruct-q4 | free text | gold | 200 | 41.0 [34.5, 48.0] | 17.1 [14.0, 21.7] | 99.5 | 0.0000 | 23.39 | 37.17 |
| claude-haiku-5-5 | free text | gold_es | 200 | 48.5 [41.5, 55.5] | 32.1 [23.1, 40.8] | 99.5 | 0.2632 | 1.91 | 3.10 |
| claude-sonnet-5-5 | free text | gold_es | 200 | 30.5 [25.0, 36.5] | 25.0 [17.5, 32.2] | 53.0 | 3.5526 | 1.62 | 2.70 |
| claude-sonnet-5-5 | JSON schema | gold_es | 200 | 54.0 [47.0, 61.5] | 36.9 [27.6, 46.7] | 100.0 | 4.0307 | 1.72 | 2.33 |
| gemini-3.1-flash-lite | free text | gold_es | 200 | 49.0 [42.0, 56.0] | 31.4 [22.7, 38.9] | 99.5 | 0.2389 | 0.86 | 2.08 |
| gemini-4-hydrogen | free text | gold_es | 200 | 49.5 [42.5, 57.0] | 29.1 [23.1, 36.5] | 100.0 | 11.2447 | 5.64 | 13.20 |
| gpt-6-2-sol | free text | gold_es | 200 | 50.0 [43.0, 57.0] | 32.1 [23.9, 39.8] | 100.0 | 1.8402 | 2.01 | 3.24 |
| gpt-6-luna | free text | gold_es | 200 | 46.0 [39.5, 53.0] | 32.3 [23.1, 40.2] | 96.5 | 0.1621 | 2.35 | 4.38 |
| qwen3-4b-instruct-q4 | free text | gold_es | 200 | 39.0 [32.5, 45.5] | 16.1 [13.0, 20.3] | 99.5 | 0.0000 | 20.89 | 36.42 |

| Model | Output | Spanish drop, points (95% CI) | n |
|---|---|---|---:|
| claude-haiku-5-5 | free text | 2.0 [-1.0, 5.0] | 200 |
| claude-sonnet-5-5 | free text | -1.5 [-8.0, 5.0] | 200 |
| claude-sonnet-5-5 | JSON schema | -1.5 [-4.5, 1.5] | 200 |
| gemini-3.1-flash-lite | free text | 2.5 [0.0, 5.5] | 200 |
| gemini-4-hydrogen | free text | 2.0 [0.0, 4.5] | 200 |
| gpt-6-2-sol | free text | 0.0 [-3.5, 3.5] | 200 |
| gpt-6-luna | free text | 0.5 [-3.5, 4.5] | 200 |
| qwen3-4b-instruct-q4 | free text | 2.0 [-2.0, 6.5] | 200 |
<!-- evals:end -->

## Cascade

A TF-IDF (word 1-3-grams, balanced class weights; the spec the loop below chose) plus multinomial logistic regression is trained on the 2021-2024 train
split and calibrated (sigmoid) on the 2025 validation split, minus the 999 complaints kept for
the threshold. It is logged and registered in MLflow (`triage-cascade train`; local store under
`mlflow/`, not committed) and the registered file is committed as `models/cascade.joblib`
(`results/cascade_model.json` has its sha256 and held-out calibration).

The router answers with the model when its calibrated confidence reaches the threshold and asks
the best small LLM route on validation otherwise (`triage_copilot.cascade.router.Router`). The
public demo keeps the first prompt and picks its model by bank accuracy, so its LLM fallback is
Gemini 3.1 Flash-Lite with `triage_v1`, not the route the report below prices. The
threshold is chosen on **validation**, never on test: `data/validation_sample.jsonl` holds
999 uniformly drawn validation complaints (a uniform draw of 1,000, minus one near copy that
part 1's MinHash had missed), the LLM routes answer them through the same cache and spending brake, and the route with the
highest validation accuracy is the cascade's LLM. Two rules choose a threshold on that sample:
the coverage rule (the largest share answered without an LLM whose accuracy is at most 1 point
below the LLM alone) and the accuracy-first rule (the highest accuracy, then the largest coverage). Test is used once, for the report: the committed test bank,
whose LLM answers are already in the cache. The bank is stratified by label, so its coverage
and accuracy describe the bank, not the whole 2026 test split; the drift table below covers all of it.
Invalid LLM answers count as wrong, as in the evals table.

### Classifier experiments and triage_v2

`uv run triage-cascade experiment` is a keep-or-revert loop over the local model. Validation
complaints outside the 999-complaint sample are split by a hash of their id into a tuning fold
(8,909) and a confirm fold (9,014). Each attempt changes one thing, is fitted on the train split
and is kept only when the tuning fold's macro F1 improves; the confirm fold is read twice, to
check that the result is not a run of lucky keeps. Every attempt is a line of
[`results/experiments.jsonl`](results/experiments.jsonl) and an MLflow run. The loop never opens
the test split. Of 9 attempts 4 were kept (balanced class weights, word 1-3-grams, alpha 0.5,
min_df 2): tuning macro F1 rose from 26.4% to 34.8% and confirm macro F1 from 27.1% to 34.1%,
while confirm accuracy moved from 44.1% to 43.6%. Balancing trades some accuracy for the rare
labels. A multilingual encoder (`multilingual-e5-small`) fine-tuned on CPU for 0.68 epochs
inside a 3-hour cap scored 10.2% macro F1 alone and, averaged with the linear model, 32.7%
against 34.8%, so it was not kept and no encoder ships in the demo image.

`triage_v2` (`prompts/triage_v2.md`) adds the label guide of `docs/gold-review.md` and the 8
nearest training complaints with their labels, found with local `multilingual-e5-small`
embeddings over the train split only (`uv run triage-cascade neighbors`, committed as
`data/neighbors_v2.json` so a replay needs neither the train split nor the model). It was run
with JSON-schema output on the 999-complaint validation sample, the bank and the gold set for
Haiku and Luna (rows marked `triage_v2` in the Evals table), for US$2.46. Gemini was not
rerun: its remaining budget would not cover a full run.

```
uv run triage-cascade sample    # draw data/validation_sample.jsonl from data/processed (make data)
uv run triage-cascade answer    # best small LLM by bank accuracy answers it, triage_v1; needs its key, cached, resumable
uv run triage-cascade experiment   # keep-or-revert loop over the local model (make data)
uv run triage-cascade finetune     # optional CPU encoder fine-tune, 3-hour cap (group `encoder`)
uv run triage-cascade neighbors    # 8 nearest train complaints for triage_v2 (group `encoder`)
uv run triage-cascade train     # fit with the loop's spec, calibrate, register in MLflow, write models/cascade.joblib
uv run triage-cascade report    # sweep on validation, report on the test bank, curve, this README
uv run triage-cascade drift     # monthly drift Jan-Jul 2026 on the full test split (make data)
uv run triage-cascade report --check   # replay from the cache with no key; CI runs this
```

<!-- cascade:start -->
Two thresholds were chosen on 999 validation complaints answered by `claude-haiku-5-5 (triage_v2, JSON schema)` (the LLM alone scores 43.2% there and the local model alone 44.4%):

- **Coverage rule, 0.00.** Largest coverage with accuracy within 1 point of the LLM alone. The cascade answers 100.0% of them without an LLM and scores 44.4%.
- **Accuracy-first rule, 0.46.** Highest accuracy, then the largest coverage. The cascade answers 39.0% without an LLM and scores 46.4%.

| Route (test bank, n=2,000) | Answered without an LLM % (95% CI) | Accuracy % (95% CI) | US$ per 1,000 |
|---|---|---|---:|
| claude-haiku-5-5 (triage_v2, JSON schema) alone | 0.0 [0.0, 0.0] | 47.4 [45.1, 49.6] | 0.4718 |
| Cascade, coverage rule (0.00) | 100.0 [100.0, 100.0] | 51.4 [49.1, 53.7] | 0.0000 |
| Cascade, accuracy-first rule (0.46) | 47.9 [45.6, 50.2] | 50.2 [48.0, 52.6] | 0.2483 |
| Local model alone | 100.0 [100.0, 100.0] | 51.4 [49.1, 53.7] | 0.0000 |

![Cost per 1,000 complaints against accuracy](results/cost_curve.png)

| Period | n | Mean confidence | Answered locally % at 0.46 | Accuracy of local answers % | Model accuracy % | Label PSI vs train |
|---|---:|---:|---:|---:|---:|---:|
| validation sample | 999 | 0.449 | 39.0 | 66.9 | 44.4 | 0.211 |
| 2026-01 | 1,755 | 0.472 | 45.0 | 65.1 | 50.3 | 0.228 |
| 2026-02 | 953 | 0.473 | 48.1 | 66.4 | 50.8 | 0.208 |
| 2026-03 | 1,625 | 0.486 | 48.1 | 68.9 | 50.3 | 0.169 |
| 2026-04 | 1,815 | 0.493 | 50.4 | 68.4 | 50.4 | 0.160 |
| 2026-05 | 1,421 | 0.477 | 46.2 | 70.3 | 52.9 | 0.146 |
| 2026-06 | 1,321 | 0.476 | 46.6 | 70.7 | 52.7 | 0.120 |
| 2026-07 | 772 | 0.477 | 49.4 | 65.9 | 49.5 | 0.164 |
| 2026-01..07 | 9,662 | 0.480 | 47.6 | 68.1 | 51.0 | 0.161 |
<!-- cascade:end -->

Drift is reported for January to July 2026, the months with narratives. Label PSI compares each
month's label mix with train (below 0.1 steady, above 0.25 a shift). `triage-cascade drift` needs
the full test split from `make data`, so CI does not replay it.

## Demo

`triage-demo serve` runs one FastAPI app (Spanish on screen) in a single container. It serves
four pages with one look and one navigation, the same ones the Pages copy builds: **Probar** (14
real complaints with the cascade's answer and the agent's cited reply, precomputed in
`data/demo_examples.jsonl`, plus a box to paste one, answered by `POST /api/triage`),
**Evals** (the tables and curves above), **ROI** (editable assumptions) and the **Bandeja**.
Category names read in Spanish with the CFPB's name beside them; the data keeps the CFPB's.

```
uv run triage-demo serve                 # http://localhost:8080, needs no key
uv run triage-demo serve --review-log team/log.jsonl   # the Bandeja's log in a shared file
uv run triage-demo precompute            # rebuild data/demo_examples.jsonl from the committed results
uv run triage-demo site --out site       # build the static copy that GitHub Pages serves
uv run triage-demo upload --project P --dataset triage   # cases + embeddings to BigQuery, live_usage expiry
uv run triage-demo smoke https://...     # HTTP checks of a running app; CI runs it after each deploy
```

- **Bandeja** (`/bandeja`). A complaint inbox where a company's own support staff manage
  complaints with the model and correct it; it is the system, not a review the author did. It
  lists the 200 gold candidates by date with the local model's label, confidence and team
  (`config/routing.yaml`), with filters for all, to review (the 102 flags), decided and team.
  For each complaint the reviewer reads the text and its Spanish mirror and checks the
  translation, decides the final label among the 12 or marks it undecidable, rates each claim of
  each draft against its cited text (the judge's verdict shows only after every claim is rated),
  approves or rejects drafts, and closes with a CFPB company response. A pasted complaint uses
  live mode with its limits, after the demo's personal-data masking. Every change is a line
  `{id, field, before, after, reviewer, at}` of a correction log, kept in the browser in the
  public demo and in a team file with `--review-log` (no sign-in: internal networks only).
  **Exportar archivos** writes `data/gold_review.jsonl`, `data/judge_ratings.jsonl` and
  `data/translation_review.jsonl`, which `triage-evals run --offline` and
  `triage-agent agreement` read; they hold decisions, not reviewer names, so they can be
  committed to a public repository; **Calidad** recomputes accuracy per model and person-judge kappa
  with `POST /api/quality` and no model call. The page is static and holds no server-side session,
  which would keep the Cloud Run instance billed
  ([decision 8](docs/decisions/0008-bandeja-corrections-without-session-memory.md),
  [gold review](docs/gold-review.md), [judge review](docs/judge-review.md)). The two earlier
  relabels (18459922, 18587231) show as examples; the published tables do not use them.
- **Cascade connected to the agent.** In live mode the cascade classifies the pasted complaint
  and that answer is what the agent's `classify_complaint` tool returns. The agent then drafts a
  cited reply with `gemini-3.1-flash-lite`.
- **Search.** In the cloud the agent's case search is BigQuery `VECTOR_SEARCH` (cosine) over the
  3,000 training complaints uploaded with their outcome and embeddings; Regulation E and the
  policy are searched locally. CI and local runs use the committed local index (part 4). The
  table has fewer rows than BigQuery's vector-index minimum, so the search is exact, not approximate.
  `make data` loads no cloud table; only the embeddings and cases above go to BigQuery.
- **Live mode** uses a free Gemini key from a project without billing: 10 requests a day per
  visitor and 35 a day in total, counted in the BigQuery table `live_usage` so restarts share
  one count. A visitor is a salted hash of the client address; Terraform generates the salt once so every
  instance and restart hashes an address the same way. BigQuery deletes each day of
  `live_usage` 35 days later (partition expiry, set by the deploy's upload step and declared in
  `infra/main.tf`). A live request runs at most four case
  searches and at most 14 model calls in the draft: the drafting steps, the verifier (the same Gemini
  model, since the demo has no other key), the one repair round and the verifier's second read.
  The 35 is the free quota of gemini-3.1-flash-lite, 500 requests a day (read in Google AI Studio
  on 22 December 2026, counted per Pacific day), divided by the 14-call cap, so counted calls stay
  inside it. A failed call's automatic retries (up to three) are outside that count; the recorded
  average of 7.6 calls a draft keeps a normal day well under 500. The cascade's own LLM fallback call comes before the draft and is not in that count; it is one
  call, and at the threshold the demo uses (0.00) it is never made.
  Every call is counted and traced; a draft the verifier leaves with no supported claim shows
  only the local cascade's answer. A limit already reached is remembered in
  the process, so refused requests cost no BigQuery query. Past a
  limit, without a key, or on a model error the page shows only the local cascade's answer for
  the pasted text. Personal data is masked before any model sees the text, as described in
  [Personal data](#personal-data), and the page shows the masked text.
- **Traces** are OpenTelemetry spans (`triage.request`, `cascade.route`, `agent.draft`,
  `retrieval.search`, `llm.*`) with input and output tokens, cost in US dollars and latency,
  exported to Cloud Trace. Only the app's own spans are exported: google-adk's spans carry the
  complaint, prompt and draft, so they are kept out. Embedding calls record tokens and a cost of 0, because
  `config/prices.yaml` has no embedding price.
- **Infrastructure** is in `infra/` (Terraform): Cloud Run (0 to 1 instance, public), BigQuery,
  Secret Manager, Artifact Registry, Workload Identity Federation limited to this repository's
  `main` branch, and the billing stop described below.
- **Deploy.** `.github/workflows/deploy.yml` runs on `main`: tests, image build and push, case
  upload, Cloud Run rollout, `triage-demo smoke` on the public URL, then removal of the older
  images. It is skipped until the four repository variables printed by the bootstrap exist.
  It does not apply `infra/`: a change there reaches the live project only when someone reruns
  `infra/bootstrap.sh` or redeploys the changed resource by hand. The one exception is
  `live_usage`'s partition expiry, which the upload step sets on every deploy and reads back.
  `.github/workflows/pages.yml` publishes the static copy from `main` to GitHub Pages; it needs
  no Google Cloud access.

One-time setup, run by the project owner on the existing Google Cloud project. Open Google Cloud
Shell (it has `gcloud` and your sign-in), clone this repository there and run:

```
GCP_PROJECT=<project id> BILLING_ACCOUNT=<billing account id> ALERT_EMAIL=<address> ./infra/bootstrap.sh
```

It creates the Terraform state bucket, applies `infra/` (Terraform shows its plan and waits for
you to type yes), sets the Cloud Run spend cap, asks for the Gemini key (read hidden, stored in
Secret Manager, never on a command line) and sets the four repository variables when `gh` is
signed in, or prints them. A billing account billed in another currency than US dollars needs
`CLOUD_RUN_CAP` and `BILLING_STOP_AMOUNT` set in that currency (about US$0.50 and
US$0.01). Without `terraform` on the PATH, the script fetches a
checksum-verified Terraform, which needs `curl` and `unzip`. On another computer, run
`gcloud auth login` and `gcloud auth application-default login` first.

### Personal data

A pasted complaint goes through [Microsoft Presidio](https://github.com/microsoft/presidio) (MIT)
before the cascade or any hosted model reads it. Card numbers (Luhn-checked), emails, phones and
SSNs use the same patterns as the repository's `find_pii` check, now registered as Presidio
recognizers; person names come from spaCy's small English and Spanish models
(`en_core_web_sm`, `es_core_news_sm`), with a few rules for introductions ("my name is",
"me llamo"), street addresses and account numbers. Each match becomes a placeholder such as
`[CARD]`, and the page shows the masked text and how many of each type it masked. If `find_pii`
still finds anything in the masked text, the demo refuses as it did before masking existed, so
the demo is never weaker than that refusal.

Live mode sends the masked text to Gemini with a free key, from a project without billing. The
[Gemini API terms](https://ai.google.dev/gemini-api/terms), section Unpaid Services (read on 24
December 2026), let Google use what a free key sends to improve its products, with human
reviewers who may read it, and ask that no sensitive, confidential or personal information be
sent. The notice under **O pega una queja** in Probar and the one in the Bandeja's **Nueva
queja** panel say so before anything is sent. Precomputed mode and the local cascade send
nothing to Google.

The MCP server masks and refuses the same way before `classify_complaint`, `search_cases` and
`draft_reply`, and caches only masked calls for 30 days
([docs/mcp/README.md](docs/mcp/README.md#personal-data)).

Masking is measured on two sets, and only one of them is the number to quote.

- **Independent set (the real number).** 431 English and Spanish documents from
  [`gretelai/synthetic_pii_finance_multilingual`](https://huggingface.co/datasets/gretelai/synthetic_pii_finance_multilingual)
  (Apache-2.0, fake data with annotated spans), committed as `data/pii_independent.jsonl`
  and pinned by hash in `data/MANIFEST.json`. Its text and annotations were written apart from
  the masking rules. The selection (documents up to 2,500 characters and without an annotated credential, about 40 per type and
  language, in hash order) and the mapping of its labels to the masking's types are in
  `privacy/independent.py` and the manifest, and were fixed before the masking ran on it.
  Rebuild with `uv run triage-privacy build-independent`.
- **Synthetic smoke test.** Each of the 200 gold complaints and their Spanish mirror gets three
  fake values from a fixed seed, written into sentences with the shapes the rules look for
  ("My name is", "The account number is", the street kinds). It passes by construction, so it
  only shows the rules still work on what they were written for.

Recall counts a value only when spans of its type cover all of it; precision counts a predicted
span as right only when it overlaps an annotated value of that type. Read the independent
numbers with four limits in mind. The source annotates only some of what looks like personal
data (an email address can go unlabelled), so its precision is a floor. Only 47 of its
92 card numbers pass the Luhn check, which the card rule requires. Its `ssn` label also holds
non-US national IDs, which the SSN rule does not cover. A lone first or last name counts as a
person and the masking leaves lone first names unmasked.

The masking rules are not tuned against the independent set. Each document carries a `dev` or
`heldout` flag, a fixed half chosen by the hash of its id. A change to the rules looks at
failures on `dev` only and reports the result on `heldout`. `uv run triage-privacy check`
fails if the committed file stops matching its pin, if a fresh measurement differs from
`results/pii_masking.json`, or if the tables below or `docs/social/pii.md` differ from it.
`uv run triage-privacy eval --write` saves the result and rewrites the tables.

<!-- pii:start -->
**Independent set, the number to quote:** recall 31.0 %, precision 60.8 %, over 1,671 annotated values in 212 English and 219 Spanish documents (`gretelai/synthetic_pii_finance_multilingual`, Apache-2.0, pinned in `data/MANIFEST.json`).

| Entity | Language | Values | Recall % | Precision % |
|---|---|---:|---:|---:|
| CARD | en | 45 | 46.7 | 91.3 |
| CARD | es | 47 | 55.3 | 76.5 |
| EMAIL | en | 58 | 79.3 | 42.9 |
| EMAIL | es | 52 | 80.8 | 55.2 |
| PHONE | en | 72 | 73.6 | 91.9 |
| PHONE | es | 81 | 65.4 | 91.5 |
| SSN | en | 45 | 86.7 | 100.0 |
| SSN | es | 44 | 31.8 | 100.0 |
| PERSON | en | 336 | 33.3 | 47.7 |
| PERSON | es | 358 | 27.9 | 49.5 |
| ADDRESS | en | 209 | 1.4 | 78.3 |
| ADDRESS | es | 221 | 0.0 | 54.5 |
| ACCOUNT | en | 50 | 18.0 | 75.0 |
| ACCOUNT | es | 53 | 0.0 | 0.0 |

**Synthetic smoke test:** recall 99.9 %, precision 96.5 %. Each of the 200 gold complaints and their 200 Spanish mirror gets 3 fake values of different types (seed 20261221), generated on every run and never committed, from sentences with the shapes the rules look for. It shows the rules still work on what they were written for, not how they do on text they were not written for.

| Entity | Language | Values | Recall % | Precision % |
|---|---|---:|---:|---:|
| CARD | en | 80 | 100.0 | 100.0 |
| CARD | es | 82 | 100.0 | 96.5 |
| EMAIL | en | 66 | 100.0 | 100.0 |
| EMAIL | es | 78 | 100.0 | 100.0 |
| PHONE | en | 86 | 100.0 | 100.0 |
| PHONE | es | 85 | 100.0 | 100.0 |
| SSN | en | 88 | 100.0 | 100.0 |
| SSN | es | 94 | 100.0 | 100.0 |
| PERSON | en | 95 | 100.0 | 85.6 |
| PERSON | es | 84 | 98.8 | 76.9 |
| ADDRESS | en | 91 | 100.0 | 100.0 |
| ADDRESS | es | 80 | 100.0 | 100.0 |
| ACCOUNT | en | 94 | 100.0 | 100.0 |
| ACCOUNT | es | 97 | 100.0 | 100.0 |
<!-- pii:end -->

The injected values follow common formats and sentence templates the rules were written
against, so recall on real pastes will be lower than this table; names are the weakest type, and
a lone first name is not masked. Treat masking as risk reduction, not anonymization.

### Cost: the always-free tier and two stops

The demo is sized to fit Google Cloud's [always-free tier](https://docs.cloud.google.com/free/docs/free-cloud-features) (the
limits below were read on 2026-12-17). Those limits are monthly and shared by every project on
the same billing account, so other free-tier use on that account leaves less for the demo.

| Service | Always-free limit a month | What keeps the demo inside it |
|---|---|---|
| Cloud Run | 180,000 vCPU-seconds, 360,000 GB-seconds, 2 million requests, 1 GB outbound from North America | One instance of 1 vCPU and 2 GiB, scaled to zero and billed only while it handles requests: 50 hours of busy time are free. The Cloud Run spend cap pauses the service once its list cost, before free-tier credits, reaches US$0.50 (about 4.8 busy hours, or 1.25 million requests), below the value of each free allowance. A first visit downloads about 0.44 MB, so about 2,300 first visits fit in the free 1 GB. |
| BigQuery | 1 TiB of queries, 10 GiB of storage | At most 35 live requests a day, each with one count and one INSERT (at most 16 MiB billed each) and at most four case searches (at most 24 MiB each): under 150 GiB in a month at the daily limit. Rows are added with INSERT queries, not streaming inserts, which have no free tier. Loads are free; the tables hold about 22 MB. |
| Artifact Registry | 0.5 GB of storage | One image of at most 450 MiB compressed, which CI checks. Deploys delete the older images and a cleanup policy keeps only the newest. Vulnerability scanning, billed per image, is off. |
| Secret Manager | 6 active secret versions, 10,000 access operations | Two versions (the placeholder and the key); the bootstrap destroys older keys. An instance reads the key once when it starts. |
| Cloud Trace | 2.5 million spans ([pricing](https://cloud.google.com/products/observability/pricing)) | Spans only for live requests: about 17 each at the 7.6 model calls the recorded Gemini `agent_v2` runs average, and at most about 25 at the 14-call cap, so about 20,000 a month at the daily limit and at most 27,000. |
| Cloud Logging | 50 GiB per project ([pricing](https://cloud.google.com/products/observability/pricing)) | A request log entry and an access log line per request, about 2 KB; the spend cap pauses Cloud Run long before 50 GiB. |
| Pub/Sub, Eventarc, Workflows | 10 GiB of messages; Pub/Sub events free ([pricing](https://cloud.google.com/eventarc/pricing)); 5,000 internal steps ([pricing](https://cloud.google.com/workflows/pricing)) | The billing stop: a budget message of about 1 KB every 20 to 25 minutes, so at most about 2,200 a month. In a live run, Google's `internal_step_count` metric counted one workflow step per message (two once it unlinks billing), although the execution history also lists each function call in the check as an entry. |
| Cloud Storage | 5 GB-months in us-central1, us-east1 or us-west1 | The Terraform state, a few kilobytes; the bootstrap refuses other regions. |
| Gemini API | Free tier of a key from a project without billing | The bootstrap asks for such a key; its project has no billing to charge. A key from a project with billing is billed from the first request, and the billing stop would then turn the demo off. |

Two stops act if usage still goes past the free tier:

- **Cloud Run spend cap.** `bootstrap.sh` sets a Google Cloud
  [spend cap](https://docs.cloud.google.com/billing/docs/how-to/budgets-spend-caps) on Cloud Run
  for this project. When the service's estimated list cost for the month reaches the cap,
  Google pauses new requests until the first of the next month; nothing is deleted. Set
  `CLOUD_RUN_CAP` to change it: a cap below US$0.80 stays under every Cloud Run free allowance.
- **Billing stop.** A budget on the project's cost after free-tier credits sends its state to
  Pub/Sub every 20 to 25 minutes, and the `billing-stop` workflow unlinks the project from its
  billing account once that cost reaches about one US cent (`billing_stop_amount`, set by
  `BILLING_STOP_AMOUNT` in the account's own currency; MX$0.20 for this project's peso account), as in Google's
  [guide](https://docs.cloud.google.com/billing/docs/how-to/disable-billing-with-notifications).
  Free-trial credits are not subtracted, so the stop also acts on usage a trial would pay for.
  With billing unlinked nothing in the project can be charged, everything in it stops, and
  Google may delete some resources. Cloud Run's free outbound allowance covers only North
  America, so visits from another continent are billed from the first byte, a few thousandths
  of a US cent each: the stop must leave room for them (the first stop, MX$0.01 in a peso
  account, acted on a handful of such visits). The workflow skips any notification published
  more than 30 minutes earlier; a fresh one arrives every 20 to 25 minutes, so a real overspend
  is still acted on.

  To bring the demo back:

  1. Raise the budget in the console above the month's cost so far, or wait for the first of
     the month. Note the new amount: step 3 must carry it.
  2. Wait 30 minutes, then link the billing account in the console. Pub/Sub keeps the
     notifications it could not deliver while billing was off and delivers them within a minute
     of the relink; those from before step 1 still carry the old amount, and the wait makes
     them old enough for the workflow to skip.
  3. Run `bootstrap.sh` with `BILLING_STOP_AMOUNT` set to the amount from step 1 (otherwise
     Terraform lowers the budget back and the stop acts again), and push to `main`.

Neither stop is instant: Google says spend caps act on estimates faster than the billing
reports but not immediately, and the cost a budget reports can lag by a day. A deliberate flood
of requests could therefore leave a small charge before the stops catch up.

License: MIT.

<!-- agent-table:start -->
| Draft model | Judge | Drafts delivered | Citations valid, first try | Drafts needing a repair | Faithful drafts (95% CI) | Supported claims | Shares a judge with |
|---|---|---|---|---|---|---|---|
| claude-haiku-5-5 | gpt-6-2-sol | 100/100 | 96.8% | 14 | 8/100 (4% to 15%) | 380/585 | gemini-3.1-flash-lite (gpt-6-2-sol) |
| gpt-6-luna | claude-sonnet-5-5 | 100/100 | 100.0% | 10 | 83/100 (74% to 89%) | 441/458 | gemini-3.1-flash-lite (claude-sonnet-5-5) |
| gemini-3.1-flash-lite | gpt-6-2-sol | 98/100 | 95.1% | 26 | 14/98 (9% to 23%) | 332/494 | claude-haiku-5-5 (gpt-6-2-sol), gpt-6-luna (claude-sonnet-5-5) |

The 98 delivered gemini-3.1-flash-lite drafts that both judges rated:

| Judge | Faithful drafts (95% CI) |
|---|---|
| gpt-6-2-sol | 14/98 (9% to 23%) |
| claude-sonnet-5-5 | 26/98 (19% to 36%) |

The judges agree on 80/98 drafts (82%); Cohen's kappa between them is 0.45.
<!-- agent-table:end -->

The faithfulness judge has not yet been checked against a person's ratings of 30 drafts, so the
faithful rates above are provisional; see [`docs/judge-review.md`](docs/judge-review.md). The two
judges differ in strictness, so the rates should not be compared across draft models until that
review is done. The last column shows which draft models share a judge, and the second table shows
the same 98 Gemini drafts under both judges: Sonnet marked 26 faithful where Sol marked 14, and the
two agree on 80 of the 98 (Cohen's kappa 0.45, moderate). Sonnet is the more lenient judge on the
same drafts, yet it still marks far fewer Gemini drafts faithful (26%) than Luna's (83%), so that
gap is mostly the drafts and not only the judge.

### Verify and repair (`agent_v2`)

`agent_v2` (`prompts/agent_v2.md`) tells the drafter to copy what a source states and to draw
no rule from one past case, then adds a verifier after the code check of the citations. The
verifier (`prompts/verify_v1.md`) reads each claim against the text it cites. A claim it cannot
support is sent back once, in one repair round, and the rewrite is verified again; a claim still
unsupported is dropped. A draft with no supported claim, or one the verifier gave no verdict on,
is not delivered. Per decision 5 the verifier is never from the drafter's provider and is never
one of the judges: Gemini verifies Haiku's and Luna's drafts, Haiku verifies Gemini's
(`src/triage_copilot/agent/verifier.py`). The same 100 gold complaints were drafted again and
judged by the same judges as before (Sol for Haiku and Gemini, Sonnet for Luna), so the rows
differ only in the prompt and the verifier. Drafts are in `results/agent/drafts_v2.jsonl`.

<!-- agent-v2:start -->
| Draft model | Prompt | Delivered | Faithful drafts, of those judged (95% CI) | Faithful, of 100 complaints (95% CI) | Supported claims | US$ per 1,000 drafts | Seconds per draft |
|---|---|---:|---|---|---:|---:|---:|
| claude-haiku-5-5 | agent_v1 | 100/100 | 8/100 (4% to 15%) | 8/100 (4% to 15%) | 380/585 | 2.20 | 11.5 |
| claude-haiku-5-5 | agent_v2, verified by gemini-3.1-flash-lite | 100/100 | 59/100 (49% to 68%) | 59/100 (49% to 68%) | 446/492 | 3.92 | 16.1 |
| gemini-3.1-flash-lite | agent_v1 | 98/100 | 14/98 (9% to 23%) | 14/100 (9% to 22%) | 332/494 | 3.80 | 6.7 |
| gemini-3.1-flash-lite | agent_v2, verified by claude-haiku-5-5 | 100/100 | 79/100 (70% to 86%) | 79/100 (70% to 86%) | 413/436 | 5.45 | 13.2 |
| gpt-6-luna | agent_v1 | 100/100 | 83/100 (74% to 89%) | 83/100 (74% to 89%) | 441/458 | 1.29 | 13.9 |
| gpt-6-luna | agent_v2, verified by gemini-3.1-flash-lite | 100/100 | 97/100 (92% to 99%) | 97/100 (92% to 99%) | 390/393 | 1.94 | 12.8 |
<!-- agent-v2:end -->

- Faithful drafts rose from 8 to 59 of 100 for Haiku, from 14 to 79 for Gemini and from 83 to 97
  for Luna; none of the three intervals overlaps its earlier one. Under the second judge,
  Sonnet, Gemini's drafts score 92 of 100 (85% to 96%), against 26 of 98 before.
- Part of the gain is shorter drafts: the verifier dropped 30 claims for Haiku, 27 for Gemini and
  9 for Luna, and mean claims per draft fell from 5.9 to 4.9, from 5.0 to 4.4 and from 4.6 to 3.9.
  A draft that says less is easier to support.
- The verifier found something to repair in 75 of Haiku's drafts, 62 of Gemini's and 23 of Luna's.
  No draft was left without a supported claim, so all 100 of each model were delivered.
- It costs more: US$ per 1,000 drafts rose from 2.20 to 3.92 (Haiku, 1.8 times), from 3.80 to
  5.45 (Gemini, 1.4 times) and from 1.29 to 1.94 (Luna, 1.5 times), of which the verifier is 0.97,
  1.14 and 0.55. Haiku's and Gemini's drafts take longer (11.5 to 16.1 s, 6.7 to 13.2 s) and
  Luna's take less (13.9 to 12.8 s).
  Seconds per draft is the model time of one draft's calls in sequence, from the recorded
  latencies; p95 is 21.6, 19.4 and 18.8 s for the three.
- The verifier and the judge are different models but can share a provider's habits: Haiku
  verifies Gemini's drafts and is from the provider of Sonnet, the second judge. The rates are
  still provisional until a person rates 30 drafts.

