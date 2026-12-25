# Triage Copilot MCP server

A local MCP server built on the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
(`mcp` 2.x, stdio transport). It exposes three tools, all marked `readOnlyHint`:

| Tool | What it does |
|---|---|
| `classify_complaint(complaint)` | Problem label, product label, confidence and reason from the triage prompt. |
| `search_cases(query, top_k=4)` | Similar CFPB training complaints with the company's response, from the local index, under `cases`. |
| `draft_reply(complaint)` | A reply in the complaint's language where every claim cites a retrieved case, a paragraph of 12 CFR part 1005 or a section of the synthetic PayCo policy. A model from another provider then checks each claim against its cited text; an unsupported claim is rewritten once or removed. A draft that fails the citation checks, or has no supported claim left, is not returned. |

Each answer also has `masked`, the count of each kind of personal data the tool replaced, such
as `{"PERSON": 1, "CARD": 1}`; it is empty when nothing was found.

"Read-only" means the server changes nothing outside its own cache: it writes no repository
files, sends nothing but the masked complaint text to the model provider, the embedding service
and, for `draft_reply`, the verifier's provider (with the draft and the cited texts), and keeps
its answer and embedding caches under `~/.cache/triage-copilot` (override with
`TRIAGE_MCP_CACHE`).

## Personal data

Before any provider sees the text, every tool masks it the way the public demo does
([Personal data](../technical-reference.md#personal-data) in the technical reference): card numbers, emails, phones,
SSNs, person names, street addresses and account numbers become placeholders such as `[PERSON]`
and `[CARD]`. If the repository's own pattern check (`data/pii.py`) still finds a card, email,
phone or SSN in the masked text, the tool returns an error naming the kinds and sends nothing.
A drafted reply may therefore hold placeholders; the person who sends it fills them in.

Masking reduces what reaches a provider; it does not anonymize. Names are its weak spot, and a
lone first name can pass (measured recall and precision are in the
[technical reference](../technical-reference.md#personal-data)). With a free Gemini key, from a project without billing, the [Gemini API
terms](https://ai.google.dev/gemini-api/terms) (section Unpaid Services, read on 24 December
2026) let Google read and use what it receives, the masked text of every embedding included, to
improve its products, and ask that no personal data be sent. A key from a project with billing
is a paid service, whose prompts Google does not use that way.

### Stronger masking with a local model (optional, off by default)

Set `TRIAGE_GLINER=1` where your MCP client starts this server, after installing the extra
dependencies from a clone of the repository with `uv sync --group gliner`. The server then also
runs the `urchade/gliner_multi_pii-v1` model (Apache-2.0, pinned at one commit) beside the rules
and keeps only the spans that pass the filter described in the
[technical reference](../technical-reference.md#personal-data). The command that measures it is
`uv run --group gliner triage-privacy gliner-eval`; no other command reads the setting.

- The text never leaves your computer: the model runs locally, and only the downloads of the
  weights and of the base model's tokenizer files use the network.
- The first use downloads about 1.1 GB of weights from Hugging Face; later runs read the local
  cache and work offline (`HF_HUB_OFFLINE=1` keeps it from checking for updates).
- It needs about 3.3 GB of memory and about 2 s per complaint on one CPU thread and 1 s on four
  (measured numbers are in the technical reference).
- It lifts recall and lowers precision: more is masked, including some words that are not
  personal data.
- If the setting is on but the dependencies are not installed, every tool returns an error and
  sends nothing; it never falls back to the rules alone. Any value other than `1`, `true`, `yes`,
  `on` (on) or empty, `0`, `false`, `no`, `off` (off) is an error too.
- The public demo and its container image never use it.

## Cache

Every call is cached so a repeated call costs nothing, and the spend caps in
`config/prices.yaml` are counted from the cache. The cache holds only masked text. Each file is
named by the UTC day it was written, such as `evals/claude-haiku-5-5.2026-12-24.jsonl`. When the
server starts and before each call it deletes files written 30 or more days earlier, so a call
stays on disk 30 days, or until the next call after that if the server sat idle, and the spend
caps count the last 30 days. It also deletes
files whose name has no day: earlier versions wrote them before the server masked anything.
Point `TRIAGE_MCP_CACHE` at a folder of its own, because the server deletes those files there.

Set `TRIAGE_MCP_NO_CACHE=1` to keep every call in memory only: nothing is written to disk, a
repeated call is paid again after a restart, and the spend caps count only the calls since the
server started.

## Install in one step

Both installs run the same server (`uv run triage-mcp`) from a copy of this repository and ship
the same skill, `skills/triage-complaint/SKILL.md`, which tells the agent when and how to use the
three tools on a complaint. Nothing is published to a registry or gallery: you install from this
repository. You need [uv](https://docs.astral.sh/uv/) and the keys listed under Manual setup step 2.

### Claude Code plugin

`.claude-plugin/marketplace.json` makes this repository a plugin marketplace with one plugin,
`triage-copilot` (`.claude-plugin/plugin.json`: the MCP server and the skill).

```
claude plugin marketplace add <owner>/triage-copilot
claude plugin install triage-copilot@triage-copilot
```

Export `GEMINI_API_KEY` and `ANTHROPIC_API_KEY` (the key of the default model, and the verifier's key when you choose a Gemini model) before starting
`claude`; the server inherits them. Choose another model with `TRIAGE_MCP_MODEL`. The skill is
`/triage-copilot:triage-complaint`. Check it with `claude plugin details triage-copilot`.

### Gemini CLI extension

`gemini-extension.json` at the repository root defines the extension; `GEMINI.md` is its context
and `skills/` its skill.

```
gemini extensions install https://github.com/<owner>/triage-copilot
```

The install asks for the settings in the manifest (`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`,
`OPENAI_API_KEY`, `TRIAGE_MCP_MODEL`); keys are stored in the system keychain. Change them later
with `gemini extensions config triage-copilot`. Leave a key blank if its provider is not used.

### Tests

`tests/test_mcp_packaging.py` checks both manifests (and runs `claude plugin validate` when the
`claude` CLI is installed) and starts the server with each manifest's own command to confirm it
lists `classify_complaint`, `search_cases` and `draft_reply`. The Gemini CLI has no validator in
the test environment, so its manifest is checked against the documented fields only.

## Manual setup


1. `uv sync` in the repository.
2. Keys go in the client's `env` block, never in the repository: `GEMINI_API_KEY` is always
   needed (query embeddings), plus the key of the provider named in `TRIAGE_MCP_MODEL`:
   `claude-haiku-5-5` needs `ANTHROPIC_API_KEY` and `gpt-6-luna` needs `OPENAI_API_KEY`;
   `gemini-3.1-flash-lite` needs the Gemini key and also `ANTHROPIC_API_KEY`, because the
   verifier of a draft is never from the drafter's provider: Gemini verifies Haiku's and Luna's
   drafts and Haiku verifies Gemini's. A tool called without a key it needs sends nothing and
   answers with an error that names the variable to set; a blank setting counts as unset.
3. Replace `/absolute/path/to/triage-copilot` and merge the block into:
   - Claude Desktop: `docs/mcp/claude_desktop_config.json` into `claude_desktop_config.json`
     (Settings, Developer, Edit config on macOS and Windows).
   - Gemini CLI: `docs/mcp/gemini_cli_settings.json` into `~/.gemini/settings.json`.
4. Restart the client. Try: "Classify this complaint, then draft a reply: ..." with a complaint.

Each `draft_reply` call costs a few thousand tokens of the chosen small model and of its verifier (US$2 to 6 per 1,000 drafts, see the README's `agent_v2` table). The masked complaint
text is sent to that provider and to the verifier's (Google for Haiku and Luna, Anthropic for
Gemini); masking is not perfect, so do not paste real personal data (see
[Personal data](#personal-data)).
