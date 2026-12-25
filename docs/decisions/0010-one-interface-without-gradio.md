# 10. One interface for the live demo, the Pages copy and the Bandeja, without Gradio

## Context

The demo drew three looks: Gradio's page for Probar, Evals and ROI, a static page in Gradio's
colors for the Bandeja, and a plain stylesheet for the Pages copy. Gradio's orange (`#f97316`)
gives 2.80:1 against white, under the 4.5:1 that WCAG AA asks of text and buttons. Importing
Gradio also added start-up time, a dependency tree in the container image and analytics calls the
privacy notice had to account for. Decision 8 chose the Bandeja's Gradio look; this reverses that
one choice and keeps its reason (no per-visitor session memory).

## Decision

- FastAPI serves four pages built by `demo/pages.py`: Probar (`/`), Evals (`/evals`), ROI
  (`/roi`) and the Bandeja (`/bandeja`). `triage-demo site` builds the same pages for GitHub
  Pages from the same functions, so the three share one shell, one navigation and one stylesheet,
  `demo/static/site/site.css`, with light and dark variables. Gradio is removed from
  `pyproject.toml`.
- A pasted complaint goes through `POST /api/triage`, which calls `Demo.run`: the same length
  limits, masking before any model, daily limits and fallback messages as before. A precomputed
  example answers with no model call. The Pages copy reads the same answers from `triage.json`.
- Text and buttons keep 4.5:1 in both schemes; `tests/test_demo_contrast.py` reads the
  stylesheet and fails below it. The orange is `#c2410c` (5.18:1 against white) in light and
  `#fb923c` in dark.
- Categories read in Spanish on screen with the CFPB's name beside them or in a tooltip
  (`demo/categories.py`). Data, labels and review files keep the CFPB names.
- Every page now carries the Content-Security-Policy the Bandeja already had, with no inline
  script or style attribute.

## Consequences

- The ROI calculator runs in the browser on the live demo too, with the code the Pages copy
  already tested against the Python arithmetic.
- Probar's result sits beside the complaint and fits a 1366×768 screen.
- A Gradio theme with the same colors was the other option; it would have kept Gradio's import
  cost, its dependencies and its analytics.
