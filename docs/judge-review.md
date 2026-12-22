# Validating the faithfulness judge by hand

The faithfulness numbers in the README come from a language-model judge from another provider
than the drafter. A person has to confirm the judge before the numbers are trusted: this review is
**not done yet**, so the faithful-draft rates are provisional. The review is done in the Bandeja
(`/bandeja`); see [gold-review.md](gold-review.md) for the page and its correction log.

1. Open a complaint that has drafts: the list marks them with a «borradores» badge (100 of the
   200 complaints, the ones in `data/agent_set.jsonl`; only 2 of the 102 flagged ones). Each draft shows every
   claim with the text it cites.
2. For each claim answer **¿La fuente lo respalda?** with Sí or No, reading only the cited text.
   One unsupported claim makes the draft unfaithful, the same rule the judge uses.
3. The judge's verdict appears only after every claim of that draft is rated, so it cannot
   anchor the person. This is a rule of the page, not a secret: the verdicts are in
   `results/agent/drafts.jsonl`.
4. **Exportar archivos** writes `data/judge_ratings.jsonl`, one line per fully rated draft:
   `{"id": 18670568, "model": "gpt-6-luna", "faithful": true}`. A draft with an unrated claim is
   not written.
5. `uv run triage-agent agreement` prints agreement and Cohen's kappa against the judge. The
   **Calidad** tab shows the same numbers for the log in the browser, without a file.

`uv run triage-agent review-sample --out review_sample.json` still picks 30 drafts (10 per model,
up to 4 per model that the judge called unfaithful, fixed seed) when a team wants a sample whose
kappa can be compared between reviewers; any rated draft counts in the Bandeja.

A reviewer can also approve or reject a draft and close the complaint with a CFPB company
response (`Closed with explanation`, `Closed with monetary relief` or
`Closed with non-monetary relief`). Those lines stay in the correction log; they do not change a
published number.
