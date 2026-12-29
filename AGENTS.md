# triage-copilot agent memory

This file is the always-loaded memory for agents working in this repo.
It is kept short on purpose - every line here is paid on every session.

## Learnings

- Before pushing, fetch and rebase onto origin/main first, then run `make check` on the clean committed tree after your last write and commit, and regenerate result artifacts after the rebase. A gate run from before the final edit is not evidence for the push.
- For every new check or test, break the behavior it guards once and confirm it fails before you say it verifies anything.
- Run `make lint` and the touched test files after each round of edits, not only at the end.
- When you change shared text, a constant, or a user-facing behavior or result, grep for every consumer of the old wording or number and update them in the same commit: README, `docs/` (including `docs/social/` drafts), the deck, and the static demo copy in `src/triage_copilot/demo/site.py`. Test count wording with 1 and 2 items.
- Before calling a failing test unrelated, rerun it on a clean checkout of origin/main and report that result.
- When you change a masking rule or other shared regex, rerun the cases the old pattern matched and add a regression case per variant you touched (`tests/test_masking_rules.py`).
- Before reporting visual or generated-asset work as verified, open every generated image, not a sample, and keep a listing of file sizes and page counts.

## Maintaining this file

Keep this file for knowledge useful to almost every future agent session in this project.
Do not repeat what the codebase already shows; point to the authoritative file or command instead.
Prefer rewriting or pruning existing entries over appending new ones.
When updating this file, preserve this bar for all agents and keep entries concise.
