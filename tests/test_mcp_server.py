"""The local MCP server (goal: official Python SDK, classify, search cases and draft, read-only;
and, from the approved privacy plan, mask before any provider, refuse what the old check still
finds, say what was masked, and cache only masked calls for 30 days or not at all)."""

import asyncio
import datetime as dt
import json
import sys

import litellm
import pytest
from mcp import Client

from scripted_llm import script, tool_call, verifier
from triage_copilot.agent import index as I
from triage_copilot.agent import mcp_cache as MC
from triage_copilot.agent import mcp_server as M
from triage_copilot.agent import pipeline as PL
from triage_copilot.evals import prompt as P
from triage_copilot.evals.providers import Completion
from triage_copilot.privacy.mask import Masked


@pytest.fixture()
def server(monkeypatch, tmp_path):
    monkeypatch.setenv("TRIAGE_MCP_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("TRIAGE_MCP_CACHE", str(tmp_path))  # each call prunes the cache folder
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


def call(server, tool, **args):
    async def go():
        async with Client(server) as client:
            return await client.call_tool(tool, args)

    return run(go())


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
    result = call(server, tool, **args)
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


# Values a support agent might paste with a real gold complaint; none may reach a provider.
NAME, CARD = "Maria Lopez", "4111 1111 1111 1111"
EMAIL, PHONE = "maria.lopez@example.com", "(415) 555-0132"
ADDED = f" My name is {NAME} and my card is {CARD}. Write to {EMAIL} or call {PHONE}."
ORIGINALS = (NAME, "Lopez", CARD, EMAIL, PHONE, "555-0132")
ONE_OF_EACH = {"PERSON": 1, "CARD": 1, "EMAIL": 1, "PHONE": 1}
TODAY = dt.date(2026, 12, 24)


def english_gold():
    return next(i for i in PL.load_set() if i["language"] == "en")


class Providers:
    """Every text the server hands a model or the embedding service, kept as it was sent.

    The triage model answers with a valid label and, as models often do, quotes the complaint's
    last sentence in its reason, so what it was sent shows in what the cache keeps. The verifier
    (Gemini, for Haiku's drafts) supports every claim, and the embedding service returns a vector
    from the committed index.
    """

    def __init__(self, monkeypatch):
        self.prompts, self.embedded = [], []
        check = verifier([True])
        labels, products = P.labels(), P.products()

        def provider(model, prompt, cap, response_format=None):
            self.prompts.append(prompt)
            if model.name == "gemini-3.1-flash-lite":
                return check(model, prompt, cap, response_format)
            complaint = prompt.rsplit('"""', 2)[1].strip()  # the triage prompt ends with it
            answer = {
                "problem": labels[0],
                "product": products[0],
                "confidence": 0.9,
                "reason": "The consumer writes: " + complaint.rsplit(". ", 1)[-1],
            }
            return Completion(json.dumps(answer), 400, 40, 0.5, "stop")

        vector = I.load_index().vectors[:1]

        def embed(texts):
            self.embedded.extend(texts)
            return vector

        monkeypatch.setattr(PL, "litellm_provider", provider)
        monkeypatch.setattr("triage_copilot.agent.embed._call", embed)
        self.agent = script(
            monkeypatch,
            [
                tool_call("classify_complaint", {}),
                {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "language": "en",
                            "greeting": "Hello [PERSON],",
                            "claims": [{"text": "You report a problem.", "cites": ["complaint"]}],
                            "closing": "Regards",
                        }
                    ),
                },
            ],
        )

    def sent(self) -> str:
        return json.dumps([self.prompts, self.embedded, self.agent], ensure_ascii=False)


@pytest.fixture()
def stand_ins(live, monkeypatch):
    """The server's own context with stand-ins in every provider's place, on placeholder keys."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder")
    monkeypatch.setenv("GEMINI_API_KEY", "placeholder")
    monkeypatch.delenv("TRIAGE_MCP_NO_CACHE", raising=False)
    monkeypatch.setattr(MC, "today", lambda: TODAY)
    return Providers(monkeypatch)


def test_each_tool_sends_only_masked_text_and_says_what_it_masked(stand_ins):
    complaint = english_gold()["text"] + ADDED
    classified = call(M.mcp, "classify_complaint", complaint=complaint)
    found = call(M.mcp, "search_cases", query=f"{NAME} ({PHONE}) cannot withdraw her balance")
    drafted = call(M.mcp, "draft_reply", complaint=complaint)

    assert not (classified.is_error or found.is_error or drafted.is_error)
    sent = stand_ins.sent()
    assert all(o not in sent for o in ORIGINALS)
    for placeholder in ("[PERSON]", "[CARD]", "[EMAIL]", "[PHONE]"):
        assert placeholder in stand_ins.prompts[0]  # the triage prompt of classify_complaint
    assert stand_ins.embedded == ["[PERSON] ([PHONE]) cannot withdraw her balance"]
    assert classified.structured_content["masked"] == ONE_OF_EACH
    assert found.structured_content["masked"] == {"PERSON": 1, "PHONE": 1}
    assert found.structured_content["cases"]
    assert drafted.structured_content["masked"] == ONE_OF_EACH


def test_a_label_name_an_address_and_an_account_never_reach_a_provider(stand_ins):
    """Intent: TRC-86 part reglas-por-tipo: the tools mask a form-label name, a street address
    and an account number before any model and report them in `masked`."""
    complaint = (
        english_gold()["text"]
        + "\nCustomer Name: Priya Natarajan\nI live at 4521 Oak Hill Road, Austin, TX 78701. "
        "Account number 87654321098 is frozen."
    )
    classified = call(M.mcp, "classify_complaint", complaint=complaint)

    assert not classified.is_error
    sent = stand_ins.sent()
    assert all(v not in sent for v in ("Priya", "Natarajan", "Oak Hill Road", "87654321098"))
    assert (
        "Customer Name: [PERSON]\nI live at [ADDRESS]. Account number [ACCOUNT]"
        in (stand_ins.prompts[0])
    )
    assert classified.structured_content["masked"] == {"PERSON": 1, "ADDRESS": 1, "ACCOUNT": 1}


def test_text_that_still_holds_personal_data_after_masking_is_refused_and_nothing_is_sent(
    stand_ins, monkeypatch
):
    class Leaky:
        """A masker that misses a card number, which the old check still finds."""

        def mask(self, text):
            return Masked(text + f" card {CARD}", {"PERSON": 1}, "en")

    monkeypatch.setattr("triage_copilot.privacy.mask.get_masker", lambda gliner=False: Leaky())
    complaint = english_gold()["text"]
    for name, args in (
        ("classify_complaint", {"complaint": complaint}),
        ("search_cases", {"query": "my wallet is frozen"}),
        ("draft_reply", {"complaint": complaint}),
    ):
        assert "(card)" in error_text(M.mcp, name, **args)
    assert (stand_ins.prompts, stand_ins.embedded, stand_ins.agent) == ([], [], [])


def test_gliner_turned_on_but_not_installed_stops_every_tool_before_anything_is_sent(
    stand_ins, monkeypatch
):
    """Plan part gliner-local: asked for explicitly, so rules alone must not stand in for it."""
    from triage_copilot.privacy import gliner as G

    monkeypatch.setenv(G.SETTING, "1")
    monkeypatch.setitem(sys.modules, "gliner", None)  # `import gliner` raises ImportError
    G._model.cache_clear()
    complaint = english_gold()["text"]
    for name, args in (
        ("classify_complaint", {"complaint": complaint}),
        ("search_cases", {"query": "my wallet is frozen"}),
        ("draft_reply", {"complaint": complaint}),
    ):
        assert error_text(M.mcp, name, **args).endswith(
            "GLiNER is not installed; run `uv sync --group gliner`. Nothing was sent."
        )
    assert (stand_ins.prompts, stand_ins.embedded, stand_ins.agent) == ([], [], [])


def test_the_cache_holds_only_masked_calls_in_files_named_by_day_and_drops_old_ones(
    stand_ins, tmp_path
):
    # Written by an earlier version before masking: no day in the name and the name inside.
    legacy = tmp_path / "evals" / "claude-haiku-5-5.jsonl"
    legacy.parent.mkdir()
    legacy.write_text(json.dumps({"raw": f"Hello {NAME}"}) + "\n", encoding="utf-8")
    expired = tmp_path / "queries.2026-11-24.jsonl"  # 30 days before TODAY
    expired.write_text("", encoding="utf-8")

    call(M.mcp, "classify_complaint", complaint=english_gold()["text"] + ADDED)
    call(M.mcp, "search_cases", query=f"{NAME} cannot withdraw her balance")

    files = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file())
    assert files == ["evals/claude-haiku-5-5.2026-12-24.jsonl", "queries.2026-12-24.jsonl"]
    on_disk = "".join((tmp_path / f).read_text(encoding="utf-8") for f in files)
    assert all(o not in on_disk for o in ORIGINALS)


def test_with_the_cache_off_the_tools_answer_and_nothing_is_written(
    stand_ins, tmp_path, monkeypatch
):
    monkeypatch.setenv("TRIAGE_MCP_NO_CACHE", "1")
    result = call(M.mcp, "classify_complaint", complaint=english_gold()["text"] + ADDED)
    assert not result.is_error and result.structured_content["masked"] == ONE_OF_EACH
    assert list(tmp_path.rglob("*")) == []


def test_the_server_deletes_expired_and_undated_cache_files_before_it_serves(monkeypatch, tmp_path):
    # A session that calls no tool must not keep calls older than 30 days, nor the files earlier
    # versions wrote from unmasked text.
    monkeypatch.setenv("TRIAGE_MCP_CACHE", str(tmp_path))
    monkeypatch.setattr(MC, "today", lambda: TODAY)
    (tmp_path / "agent").mkdir()
    for name in (
        "agent/claude-haiku-5-5.jsonl",
        "queries.2026-11-24.jsonl",
        "queries.2026-11-25.jsonl",
    ):
        (tmp_path / name).write_text("", encoding="utf-8")
    on_disk_when_serving = []

    def serve(transport):
        on_disk_when_serving.extend(sorted(p.name for p in tmp_path.rglob("*.jsonl")))

    monkeypatch.setattr(M.mcp, "run", serve)
    M.main()
    assert on_disk_when_serving == ["queries.2026-11-25.jsonl"]  # 29 days old on TODAY
