# Validating the faithfulness judge by hand

The faithfulness numbers in the README come from a language-model judge from another provider
than the drafter. A person has to confirm the judge before the numbers are trusted: this review is
**not done yet**, so the faithful-draft rates are provisional.

1. `uv run triage-agent review-sample --out review_sample.json` picks 30 drafts (10 per model,
   up to 4 per model that the judge called unfaithful). The seed is fixed, so everyone gets the
   same 30.
2. For each `{id, model}`, read the complaint, the draft in `results/agent/drafts.jsonl` and the
   cited sources, and decide: is every claim supported by what it cites? One unsupported claim
   makes the draft unfaithful, the same rule the judge uses.
3. Write `data/judge_ratings.jsonl`, one line per draft: `{"id": 18670568, "model": "gpt-6-luna", "faithful": true}`.
4. `uv run triage-agent agreement` prints agreement and Cohen's kappa against the judge.
