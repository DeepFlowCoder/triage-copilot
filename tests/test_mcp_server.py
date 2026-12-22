"""The local MCP server (goal: official Python SDK, classify, search cases and draft, read-only)."""

import asyncio

import pytest
from mcp import Client

from triage_copilot.agent import mcp_server as M
from triage_copilot.agent import pipeline as PL


@pytest.fixture()
def server(monkeypatch):
    monkeypatch.setenv("TRIAGE_MCP_MODEL", "claude-haiku-5-5")
    ctx = PL.make_context(offline=True, version=PL.V2)
    monkeypatch.setattr(M, "context", lambda: ctx)
    return M.mcp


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


def test_an_empty_complaint_is_an_error(server):
    async def go():
        async with Client(server) as client:
            return await client.call_tool("classify_complaint", {"complaint": "  "})

    assert run(go()).is_error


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
