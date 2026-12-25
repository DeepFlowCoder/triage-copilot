"""Local MCP server: classify a complaint, search similar cases, draft a cited reply.

Every tool is read-only: nothing is sent anywhere but the model provider, the embedding
service and the verifier's provider (draft_reply), and nothing is written to the repository.
Calls it makes are cached under the user's cache folder (TRIAGE_MCP_CACHE) so the committed
evaluation files stay untouched.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from triage_copilot.agent import pipeline as PL
from triage_copilot.agent import verifier as V
from triage_copilot.evals import prompt as P
from triage_copilot.evals.config import Model

DEFAULT_MODEL = "claude-haiku-5-5"
READ_ONLY = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=False, openWorldHint=True
)
MAX_COMPLAINT_CHARS = 6000
# The variables LiteLLM reads each provider's key from, the documented one first. The local
# provider needs none.
KEY_VARS = {
    "anthropic": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "openai": ("OPENAI_API_KEY",),
}

mcp = MCPServer("triage-copilot")


def cache_root() -> Path:
    default = Path.home() / ".cache" / "triage-copilot"
    return Path(os.environ.get("TRIAGE_MCP_CACHE", default))


@lru_cache(maxsize=1)
def context() -> PL.Context:
    root = cache_root()
    return PL.make_context(
        offline=False,
        eval_cache_dir=root / "evals",
        agent_cache_dir=root / "agent",
        query_cache=root / "queries.jsonl",
        version=PL.V2,
    )


def model_name() -> str:
    return os.environ.get("TRIAGE_MCP_MODEL") or DEFAULT_MODEL


# Every error a tool expects is a ToolError: the SDK passes its text to the client, while any
# other exception reaches the client only as "Error executing tool <name>", so the skill could
# not name what the user has to fix.
def _complaint(text: str) -> str:
    text = text.strip()
    if not text:
        raise ToolError("the complaint is empty")
    if len(text) > MAX_COMPLAINT_CHARS:
        raise ToolError(f"the complaint is over {MAX_COMPLAINT_CHARS} characters")
    return text


def _require_keys(ctx: PL.Context, *models: Model, embeds: bool = False) -> None:
    """Refuse before any provider call when a key the call needs is unset or blank.

    Gemini CLI passes a blank value for a setting left empty, so blank counts as unset. An
    offline context replays recorded answers and calls no provider.
    """
    if ctx.offline:
        return
    uses = [(m.provider, m.name) for m in models]
    if embeds:
        uses.append(("gemini", "the query embeddings"))  # embed.EMBED_MODEL is Gemini's
    missing: dict[str, list[str]] = {}
    for provider, use in uses:
        names = KEY_VARS.get(provider, ())
        if names and not any(os.environ.get(n, "").strip() for n in names):
            missing.setdefault(names[0], []).append(use)
    if missing:
        unset = " and ".join(f"{var} (for {' and '.join(u)})" for var, u in missing.items())
        one = len(missing) == 1
        raise ToolError(
            f"missing API key: {unset} {'is' if one else 'are'} not set. Set "
            f"{'it' if one else 'them'} where your MCP client starts this server, see "
            "docs/mcp/README.md. Nothing was sent."
        )


@mcp.tool(annotations=READ_ONLY)
def classify_complaint(complaint: str) -> dict[str, Any]:
    """Classify a consumer complaint into a problem label and a product label with a confidence."""
    ctx = context()
    text = _complaint(complaint)
    model = ctx.registry.models[model_name()]
    _require_keys(ctx, model)
    runner = ctx.triage()
    entry = runner.answer(model, text)
    answer = P.parse_answer(entry.raw, runner.problems, runner.prods)
    if answer is None:
        raise ToolError("the model returned no valid classification")
    return {
        "problem": answer.problem,
        "product": answer.product,
        "confidence": answer.confidence,
        "reason": answer.reason,
    }


@mcp.tool(annotations=READ_ONLY)
def search_cases(query: str, top_k: int = 4) -> list[dict]:
    """Find past CFPB complaints similar to a description, with how the company responded."""
    from triage_copilot.agent import corpus as C

    ctx = context()
    _require_keys(ctx, embeds=True)
    hits = ctx.index.search(ctx.embed(query), C.CASE, max(1, min(top_k, 6)))
    return [
        {
            "id": h.doc.id,
            "problem": h.doc.meta["label"],
            "company_response": h.doc.meta["company_response"],
            "score": round(h.score, 3),
            "excerpt": h.doc.text[:700],
        }
        for h in hits
    ]


@mcp.tool(annotations=READ_ONLY)
def draft_reply(complaint: str) -> dict[str, Any]:
    """Draft a reply in the complaint's language where every claim cites a retrieved source.

    Sources are similar past cases, Regulation E (12 CFR 1005) and the synthetic PayCo support
    policy. A second model from another provider then checks each claim against its cited text;
    a claim it cannot support is rewritten once or removed. A draft that fails the citation
    checks, or has no supported claim left, is not returned.
    """
    ctx = context()
    text = _complaint(complaint)
    model = ctx.registry.models[model_name()]
    _require_keys(ctx, model, V.verifier_for(model, ctx.registry), embeds=True)
    res = ctx.drafter(model.name).draft(text)
    if not res.delivered or res.check.draft is None:
        raise ToolError(
            "no draft passed the citation and verification checks: " + "; ".join(res.check.errors)
        )
    d = res.check.draft
    sources = {i: ctx.index.by_id[i].title for c in d.claims for i in c.cites if i in ctx.index}
    return {
        "language": d.language,
        "reply": d.text(),
        "claims": [{"text": c.text, "cites": list(c.cites)} for c in d.claims],
        "sources": sources,
    }


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
