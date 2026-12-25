# Triage Copilot MCP server

A local MCP server built on the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
(`mcp` 2.x, stdio transport). It exposes three tools, all marked `readOnlyHint`:

| Tool | What it does |
|---|---|
| `classify_complaint(complaint)` | Problem label, product label, confidence and reason from the triage prompt. |
| `search_cases(query, top_k=4)` | Similar CFPB training complaints with the company's response, from the local index. |
| `draft_reply(complaint)` | A reply in the complaint's language where every claim cites a retrieved case, a paragraph of 12 CFR part 1005 or a section of the synthetic PayCo policy. A model from another provider then checks each claim against its cited text; an unsupported claim is rewritten once or removed. A draft that fails the citation checks, or has no supported claim left, is not returned. |

"Read-only" means the server changes nothing outside its own cache: it writes no repository
files, sends nothing but the complaint text to the model provider, the embedding service and, for `draft_reply`, the verifier's provider (with the draft and the cited texts), and
keeps its answer and embedding caches under `~/.cache/triage-copilot` (override with
`TRIAGE_MCP_CACHE`).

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

Each `draft_reply` call costs a few thousand tokens of the chosen small model and of its verifier (US$2 to 6 per 1,000 drafts, see the README's `agent_v2` table). Complaint text is
sent to that provider and to the verifier's (Google for Haiku and Luna, Anthropic for Gemini); do not paste real personal data.
