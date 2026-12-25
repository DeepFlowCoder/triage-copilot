# triage-copilot agent memory

This file is the always-loaded memory for agents working in this repo.
It is kept short on purpose - every line here is paid on every session.

## Learnings

- Before pushing, fetch and rebase onto origin/main first, then run `make check` on the clean committed tree after your last write and commit, and regenerate result artifacts after the rebase. A gate run from before the final edit is not evidence for the push.
- For every new check or test, break the behavior it guards once and confirm it fails before you say it verifies anything.
- Run `make lint` and the touched test files after each round of edits, not only at the end.
- When you change shared text or a constant, grep for every consumer, including generated and static outputs (e.g. the static demo copy in `src/triage_copilot/demo/site.py`).
- Before reporting visual or generated-asset work as verified, open every generated image, not a sample, and keep a listing of file sizes and page counts.

## Maintaining this file

Keep this file for knowledge useful to almost every future agent session in this project.
Do not repeat what the codebase already shows; point to the authoritative file or command instead.
Prefer rewriting or pruning existing entries over appending new ones.
When updating this file, preserve this bar for all agents and keep entries concise.
