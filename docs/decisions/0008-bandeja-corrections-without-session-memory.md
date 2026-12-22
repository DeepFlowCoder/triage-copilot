# 8. A complaint inbox that corrects the model, with no session memory

## Context

The gold set is measured against the CFPB label, which is noisy, and the judge is not validated
until a person rates drafts. Both reviews needed hand-edited files, so nobody did them. The
product is the system that lets a company's own staff do this review, not a review done once by
the author. In Gradio 6.33.1 a `gr.State`, an `unload` or `stream` event, or a per-session cache
makes the page open a heartbeat connection per tab, and Cloud Run bills the instance while it is
open; at the README's measured rate US$0.50 is about 4.8 hours of one instance.

## Decision

Serve the Bandeja at `/bandeja` as a static page (plain HTML, CSS and JS, no build step, Gradio's
look, Spanish on screen) from the FastAPI app, linked from the Gradio header. Every change is one
line of a correction log, `{id, field, before, after, reviewer, at}`; the page keeps the log in the
browser, and `triage-demo serve --review-log FILE` keeps it in a team file instead. The server
derives `data/gold_review.jsonl`, `data/judge_ratings.jsonl` and `data/translation_review.jsonl`
from the log with the code the evals already use, and `POST /api/quality` recomputes gold accuracy
and person-judge kappa from the committed answers. Teams per label live in
`config/routing.yaml`. New complaints go through the live path with its limits and the demo's personal-data
masking, so the log stores the masked text. A test fails if the Gradio app asks for the heartbeat.

The earlier relabels of 18459922 and 18587231 appear in the Bandeja as examples
(`data/bandeja_examples.jsonl`), shown as decided but never exported or counted in Calidad; no `data/gold_review.jsonl` is published, so the README numbers do
not change. Corrections measure and never train the classifier: the 200 public complaints are from
2026, the test period, which decision 4 keeps out of training.

## Consequences

- Correcting costs US$0 and adds no billed connection; only a new live complaint uses the
  existing daily limits.
- The public demo never writes on the server. A team file has no sign-in: it is for a company's
  internal network, and each line carries the reviewer's typed name, not a verified one.
- Any browser can post a log to `/api/bandeja/export` and `/api/quality`; both only read committed
  data, validate every line and call no model. Their cost is CPU, a bootstrap of about a second.
- The judge's verdict is hidden until a draft is rated by a rule of the page, not by the server.
- Retraining from dated corrections stays a separate, later decision.
- The always-on Pages copy serves the same page with `bandeja/bundle.json` in place of the API:
  the 200 gold candidates, their drafts and the local model's answers, built from the committed
  files. Corrections stay in the browser, the browser writes the same three files
  (`review_files.js`, tested against the Python exporter), and Calidad there counts decisions and
  links the live demo for the accuracy and kappa recomputation, which needs a server. The Pages
  workflow also renders the kit page's screenshot from that page with Chrome.
