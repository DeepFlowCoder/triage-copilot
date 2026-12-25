# triage-copilot

A customer case in public data: triage complaints about money-transfer services, measure
whether language models beat a small local model, and say what it would be worth.
Gemini, Claude, GPT and a local open model are compared on CFPB complaints, with a calibrated
cascade, a RAG drafting agent that cites its sources, an MCP server and a public demo.

Built with coding agents (Claude Code), with a person setting the questions, reviewing each
change and deciding every trade-off listed in [`docs/decisions/`](docs/decisions/).

![The demo's Probar page: a CFPB complaint on the left with a Classify button; on the right the cascade's answer (local model, 57% confidence), the CFPB label and a cited draft reply.](docs/images/interface.png)

Three numbers from `results/`, rendered by `uv run triage-case render` (CI fails if they differ):

<!-- case-headline:start -->
- **51.4%** accuracy of the local model on a test bank of 2,000 complaints; always answering the
  most common label scores 30.9%.
- **100%** of complaints answered by the cascade's local model, with no language model call.
- **US$0.0000** model cost per 1,000 complaints with the cascade, against US$0.4718 for the
  language-model route alone.
<!-- case-headline:end -->

- **Always-on copy** (no server, works while the live demo is paused):
  <https://deepflowcoder.github.io/triage-copilot/>
- **Live demo**: <https://triage-copilot-vakaxedora-uc.a.run.app>. It scales to zero, so the first
  visit after a quiet period waits while an instance starts.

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
| Which complaints must never reach an outside model (card numbers, health, minors)? | Decides local versus hosted models. | The demo masks personal data before any model sees the text and refuses what the old pattern check still finds. On the heldout half of an independent set of fake personal data, the masking finds 81.4 % of the annotated values at 63.8 % precision; about 11 of those points come from shapes common in that set (European addresses and IDs, card numbers failing Luhn), and it holds no CURP, RFC or CLABE value ([Personal data](docs/technical-reference.md#personal-data)). |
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
  [Cost](docs/technical-reference.md#cost-the-always-free-tier-and-two-stops).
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

How each piece works and how to reproduce it is in [`docs/technical-reference.md`](docs/technical-reference.md).
