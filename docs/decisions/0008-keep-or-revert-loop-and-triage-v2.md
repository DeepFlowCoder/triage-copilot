# 8. A keep-or-revert loop for the local model, a richer LLM prompt, and a cascade that did not win

## Context

The local TF-IDF model scored 51.0% on the 2,000-complaint test bank and the best small LLM 47.5%,
so the cascade of decision 0004 sent nothing to an LLM. The aim was to find out whether a stronger
local model, a better LLM prompt, or a rule that maximizes accuracy would make the cascade
answer some complaints with an LLM and score above both routes. Decision 0004 stays: everything
is chosen on validation and the test bank is scored once, at the end.

## Decision

- **Loop on local models, US$0.** Validation complaints outside the 999-complaint threshold sample
  are split by a hash of their id into a tuning fold and a confirm fold. Each iteration changes one
  thing, is fitted on the train split and is kept only if the tuning fold's macro F1 improves by
  more than 0.0001; every attempt is a line of `results/experiments.jsonl` and an MLflow run. The
  confirm fold is read for the starting and the final model only, and would revert the whole result
  if it fell. The loop has no access to the test split.
- **Encoder fine-tune, as the captain allowed.** One CPU fine-tune of `multilingual-e5-small`
  under a 3-hour cap, judged by the same rule as a candidate averaged with the linear model.
- **Prompt `triage_v2`.** The label guide read from `docs/gold-review.md` plus the 8 nearest
  training complaints with their labels, from local `multilingual-e5-small` embeddings over the
  train split only, with the JSON-schema output of decision 0003. Neighbour lists are committed
  (`data/neighbors_v2.json`); their fingerprint is part of the cache key.
- **Two threshold rules, both chosen on validation.** The coverage rule of decision 0004 and an
  accuracy-first rule (highest accuracy, then largest coverage). Both are reported on the test
  bank once. The cascade's LLM is the route with the highest validation accuracy, not the highest
  bank accuracy as before.

## Results

- Loop: 9 attempts, 4 kept (balanced class weights, word 1-3-grams, alpha 0.5, min_df 2). Tuning
  macro F1 0.264 to 0.348; confirm macro F1 0.271 to 0.341; confirm accuracy 44.1% to 43.6%.
- Fine-tune: 718 steps (0.68 epoch) fitted the cap; macro F1 on the tuning fold 0.102 alone and
  0.327 averaged with the linear model against 0.348, so it was not kept. Averaging raised
  accuracy by about one point, which the rule does not reward.
- `triage_v2` on the bank: Haiku 47.5% (v1 46.7%), Luna 46.5% (v1 45.8%). Validation accuracy
  made Haiku with `triage_v2` the cascade's LLM (43.2% against 44.4% for the local model). Cost
  US$2.46. Gemini was not rerun because its remaining budget would not cover it.
- Test bank, once: local model 51.4% [49.1, 53.7] (before 51.0%); Haiku `triage_v2` alone
  47.4% [45.1, 49.6]; cascade at the coverage rule's threshold 0.00 equals the local model;
  accuracy-first threshold 0.46 answers 47.9% locally and scores 50.2% [48.0, 52.6] at US$0.25 per
  1,000. On validation that rule scored 46.4% against 44.4% for the local model.

## Consequences

- The cascade does not beat the local model on this data. The accuracy-first rule gained two
  points on validation and lost 1.2 on test; its interval overlaps the local model's, so the data
  neither shows it helps nor that it hurts. It is published, with the loss, in the README.
- The loop's gain in macro F1 is real on both folds, and its gain in bank accuracy (0.4 points) is
  inside the noise. The metric the captain chose rewards rare labels; the test bank is dominated
  by common ones.
- The demo keeps the coverage rule's threshold and the `triage_v1` fallback prompt: `triage_v2`
  needs the train split and an embedding model, which the image does not carry. The new local
  model replaces the old file at about the same size. No encoder ships, so the 450 MiB image check
  is unaffected.
- Embeddings and torch live in the `encoder` dependency group, outside the image.
