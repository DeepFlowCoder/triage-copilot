# Reviewing with the Bandeja

The Bandeja is the page where your own support staff manage complaints next to the model and
correct it. Use this page to run a review session. The case in this repository uses public
complaints; your team would load its own.

A Spanish walk-through with a screenshot of the page is published with the
[always-on copy of the demo](https://deepflowcoder.github.io/triage-copilot/kit/bandeja.html).
The screenshot is rendered from the page itself on every publish, so it never shows an old layout.

## Before the session

1. Agree who reviews and how long a session lasts. Reviewers type their name in the page, so each
   correction is signed.
2. Keep the [label guide](gold-set-review.md) open. A reviewer who has to guess a category is
   better off choosing "cannot decide" than adding noise.
3. Decide where corrections live. In the public copy they stay in the reviewer's browser. In a
   company install, `triage-demo serve --review-log FILE` keeps one shared file; the page has no
   sign-in, so run it only on an internal network.

## What a reviewer does with each complaint

1. Read the text. If the page shows a Spanish mirror, mark whether the translation is faithful.
2. Choose the final category. The consumer's own label, the local model's answer and the
   strong models' answers are shown, but the decision is the reviewer's.
3. Rate every claim of each drafted reply: does the cited text support it? The automatic judge's
   verdict stays hidden until all claims are rated, so it cannot sway the reviewer.
4. Approve or reject each draft. A draft cannot be approved before all its claims are rated.
5. Close the complaint with the outcome the CFPB publishes for the company's response.

Leave the rest unanswered. Nothing forces a reviewer to touch every complaint; the files hold only
what people decided, and the numbers are computed from that.

## Keyboard shortcuts

The page lists them under the toolbar. They do nothing while the cursor is in a field.

| Keys | Action |
|---|---|
| `J` / `K` | next / previous complaint in the list |
| `S` / `N` | answer the highlighted claim "yes, the source supports it" / "no", then move to the next claim |
| `A` / `R` | approve / reject the draft the highlighted claim belongs to; a decided draft folds up |

Each draft shows how many of its claims are rated («2 de 6»). The tabs answer to the arrow keys,
`Home` and `End`.

## What leaves the page

"Exportar archivos" writes three files for the repository's `data/` folder:

| File | Read by | Tells you |
|---|---|---|
| `gold_review.jsonl` | `triage-evals run --offline` | accuracy of each model against the reviewed truth |
| `judge_ratings.jsonl` | `triage-agent agreement` | how often the automatic judge agrees with a person |
| `translation_review.jsonl` | your own reading | which translations a person found wrong |

The Calidad tab of the live demo recomputes accuracy and agreement from the same log without
calling a model, so a review costs US$0. The always-on copy counts decisions and links to the live
demo for the recomputation, because it has no server.

## Reading the result

Read the change in accuracy against its interval before acting on it: a few relabeled
complaints move each model's accuracy by less than its interval is wide, which
[Metrics](metrics.md) explains. A low agreement between the judge and your reviewers means the
judge's faithfulness rates should not be trusted yet.
