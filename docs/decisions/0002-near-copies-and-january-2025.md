# 2. Remove near copies and leave out January 2025

## Context

The first date split looked fine until the validation label mix showed one issue at 70%, against
16% in train and test. January 2025 holds more than 15 times the usual number of narratives, and
most of the extra are near copies of two form letters filed against two companies. A model that
memorized the two templates would score well on validation and learn nothing useful.

## Decision

Remove near copies across train, validation and test together: lowercase, drop redaction runs and
punctuation, take word 5-grams, propose pairs with MinHash and merge a pair only when its exact
Jaccard similarity is at least 0.8, keeping the oldest complaint of each group. Then leave January
2025 out of validation, because even after deduplication that month is still variants of the same
templates. A test fails if any two committed records are near copies.

## Consequences

- Validation is smaller and its label mix is close to train and test.
- A smaller wave in October 2025 is kept: the rule does not single it out and it is far smaller.
- The numbers of removed complaints are recorded in `data/MANIFEST.json`, and `make data`
  fails if a rebuild differs from the manifest.
- Anyone who wants the raw archive can still rebuild it; nothing is hidden, only excluded.
