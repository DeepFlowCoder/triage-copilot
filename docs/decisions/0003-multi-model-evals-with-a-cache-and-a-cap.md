# 3. Evaluate several models through one prompt, cache and spend cap

## Context

The question "which model is best" is only fair if every model gets the same prompt, the same
complaints and the same scoring. Provider calls cost money and some models answer differently on
each call, so a table that cannot be replayed cannot be audited.

## Decision

Send every model the same versioned prompt through LiteLLM. Cache each answer by model, prompt and
complaint text, with the tokens, latency and cost of the original call. Score from the cache, so a
table is reproducible offline and CI replays it with no keys. Enforce a spend cap per provider
that sums to US$30, read from the cache so a restart never forgets the spend. Small models and the
local model answer 2,400 complaints; the strong, expensive models answer only the 400 gold and
Spanish complaints. The Spanish mirror is a machine translation, labelled synthetic.

## Consequences

- Anyone can verify the tables without paying; changing a prompt or a model needs new calls.
- Models that reject temperature 0 answer at their default, so a rerun without the cache may not
  repeat their answers exactly. This is stated in the README.
- Strong models are compared on fewer, harder complaints, so their intervals are wider.
- Unparseable answers count as wrong. That penalizes a model that writes extra text (Claude
  Sonnet 5.5 here), and the README says so.
- Gold rows are provisional until a person reviews the flagged candidates.
