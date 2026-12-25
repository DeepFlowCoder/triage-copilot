"""The local MCP server (goal: official Python SDK, classify, search cases and draft, read-only)."""

import asyncio
import json

import litellm
import pytest
from mcp import Client

from scripted_llm import script
from triage_copilot.agent import mcp_server as M
from triage_copilot.agent import pipeline as PL


@pytest.fixture()
def server(monkeypatch):
    monkeypatch.setenv("TRIAGE_MCP_MODEL", "claude-haiku-5-5")
    ctx = PL.make_context(offline=True, version=PL.V2)
    monkeypatch.setattr(M, "context", lambda: ctx)
    return M.mcp


@pytest.fixture()
def live(monkeypatch, tmp_path):
    """The server's own context, which calls providers, over an empty cache folder."""
    monkeypatch.setenv("TRIAGE_MCP_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("TRIAGE_MCP_CACHE", str(tmp_path))
    M.context.cache_clear()
    yield M.mcp
    M.context.cache_clear()


def run(coro):
    return asyncio.run(coro)


def test_the_server_offers_exactly_the_three_read_only_tools(server):
    async def go():
        async with Client(server) as client:
            return (await client.list_tools()).tools

    tools = run(go())
    assert {t.name for t in tools} == {"classify_complaint", "search_cases", "draft_reply"}
    assert all(t.annotations.read_only_hint is True for t in tools)
    assert all(t.annotations.destructive_hint is False for t in tools)


def test_draft_reply_returns_a_cited_reply_for_a_gold_complaint(server):
    item = PL.load_set()[0]

    async def go():
        async with Client(server) as client:
            return await client.call_tool("draft_reply", {"complaint": item["text"]})

    result = run(go())
    assert not result.is_error
    reply = result.structured_content
    assert reply["language"] == item["language"]
    assert reply["claims"] and all(c["cites"] for c in reply["claims"])
    assert set(reply["sources"]) <= {i for c in reply["claims"] for i in c["cites"]}
    committed = next(
        r
        for r in PL._rows(PL.DRAFTS_V2_JSONL)
        if r["id"] == item["id"] and r["model"] == "claude-haiku-5-5"
    )
    assert reply["claims"] == committed["draft"]["claims"]  # the verified draft, not the first


# Expected errors carry their reason to the client: skills/triage-complaint/SKILL.md tells the
# model to name an empty complaint and stop, and to say when no draft passed the checks.


def error_text(server, tool, complaint=None, **args):
    if complaint is not None:
        args["complaint"] = complaint

    async def go():
        async with Client(server) as client:
            return await client.call_tool(tool, args)

    result = run(go())
    assert result.is_error
    return result.content[0].text


@pytest.mark.parametrize("tool", ["classify_complaint", "draft_reply"])
def test_an_empty_complaint_reaches_the_client_with_its_reason(server, tool):
    assert error_text(server, tool, "  ").endswith("the complaint is empty")


def test_a_complaint_over_the_limit_reaches_the_client_with_its_reason(server):
    pasted = " ".join(item["text"] for item in PL.load_set())[: 2 * M.MAX_COMPLAINT_CHARS]
    text = error_text(server, "classify_complaint", pasted)
    assert text.endswith(f"the complaint is over {M.MAX_COMPLAINT_CHARS} characters")


def test_an_answer_with_no_valid_label_reaches_the_client_with_its_reason(server):
    # Haiku's committed triage answer for this complaint names the product "Other", which is
    # not one of the product labels.
    item = next(i for i in PL.load_set() if i["id"] == 23883671)
    text = error_text(server, "classify_complaint", item["text"])
    assert text.endswith("the model returned no valid classification")


def test_a_draft_that_fails_the_checks_reaches_the_client_with_their_errors(live, monkeypatch):
    # Placeholders: the scripted model below answers in the provider's place.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder")
    monkeypatch.setenv("GEMINI_API_KEY", "placeholder")
    # Every answer, the first and both repairs, cites a policy section the policy does not have.
    bad = {
        "language": "en",
        "greeting": "Hello,",
        "claims": [{"text": "Holds are released in 5 business days.", "cites": ["policy:9.9"]}],
        "closing": "Regards",
    }
    script(monkeypatch, [{"role": "assistant", "content": json.dumps(bad)}])
    item = next(i for i in PL.load_set() if i["language"] == "en")
    text = error_text(live, "draft_reply", item["text"])
    assert text.endswith(
        "no draft passed the citation and verification checks: "
        "claim 1 cites policy:9.9, which is not a source id"
    )


@pytest.fixture()
def no_keys(live, monkeypatch):
    """No provider key in the environment; returns the provider calls made, which should be none."""
    for names in M.KEY_VARS.values():
        for name in names:
            monkeypatch.delenv(name, raising=False)
    sent = []

    def record(*args, **kwargs):
        sent.append(kwargs.get("model"))
        raise AssertionError("a provider was called")

    for call in ("completion", "acompletion", "embedding"):
        monkeypatch.setattr(litellm, call, record)
    return sent


ITEM = PL.load_set()[0]


@pytest.mark.parametrize(
    "tool, args, unset",
    [
        (
            "classify_complaint",
            {"complaint": ITEM["text"]},
            "ANTHROPIC_API_KEY (for claude-haiku-5-5) is not set. Set it",
        ),
        (
            "search_cases",
            {"query": "Money held after the account was limited."},
            "GEMINI_API_KEY (for the query embeddings) is not set. Set it",
        ),
        (
            "draft_reply",
            {"complaint": ITEM["text"]},
            "ANTHROPIC_API_KEY (for claude-haiku-5-5) and GEMINI_API_KEY (for "
            "gemini-3.1-flash-lite and the query embeddings) are not set. Set them",
        ),
    ],
)
def test_a_missing_key_reaches_the_client_by_name_before_anything_is_sent(
    no_keys, tool, args, unset
):
    # skills/triage-complaint/SKILL.md tells the model to name a missing API key and stop.
    text = error_text(M.mcp, tool, **args)
    assert text.endswith(
        f"missing API key: {unset} where your MCP client starts this server, see "
        "docs/mcp/README.md. Nothing was sent."
    )
    assert no_keys == []


def test_a_blank_key_setting_counts_as_missing(no_keys, monkeypatch):
    # Gemini CLI passes a blank value for a key setting the user leaves empty.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    text = error_text(M.mcp, "classify_complaint", ITEM["text"])
    assert "ANTHROPIC_API_KEY (for claude-haiku-5-5) is not set" in text
    assert no_keys == []


def test_an_empty_model_setting_falls_back_to_the_default(monkeypatch):
    # Gemini CLI passes a blank TRIAGE_MCP_MODEL when the user leaves the setting empty.
    monkeypatch.setenv("TRIAGE_MCP_MODEL", "")
    assert M.model_name() == M.DEFAULT_MODEL


def test_the_servers_own_context_drafts_with_verify_and_repair(monkeypatch, tmp_path):
    # Review of the verify-and-repair change: draft_reply must not fall back to agent_v1.
    monkeypatch.setenv("TRIAGE_MCP_CACHE", str(tmp_path))
    M.context.cache_clear()
    try:
        assert M.context().version == PL.V2
    finally:
        M.context.cache_clear()
