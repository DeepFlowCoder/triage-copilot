"""The ADK agent that drafts a cited reply, and the loop that holds it to the code checks."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import Runner as AdkRunner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from triage_copilot.agent import citations as K
from triage_copilot.agent.embed import QueryEmbedder
from triage_copilot.agent.index import Index
from triage_copilot.agent.llm import CachedClient
from triage_copilot.agent.tools import make_tools
from triage_copilot.evals import prompt as P
from triage_copilot.evals.budget import Budget
from triage_copilot.evals.cache import Cache
from triage_copilot.evals.config import ROOT, Model
from triage_copilot.evals.runner import Runner

AGENT_PROMPT = ROOT / "prompts" / "agent_v1.md"
APP = "triage-copilot"
MAX_REPAIRS = 2


def instruction(_ctx) -> str:
    # A callable keeps ADK from reading braces in the prompt as state variables.
    return AGENT_PROMPT.read_text(encoding="utf-8")


@dataclass
class DraftResult:
    complaint: str
    model: str
    raw: str
    check: K.Check
    first_check: K.Check
    attempts: int
    retrieved: list[str] = field(default_factory=list)

    @property
    def delivered(self) -> bool:
        return self.check.ok


class Drafter:
    def __init__(
        self,
        model: Model,
        index: Index,
        embed: QueryEmbedder,
        agent_cache: Cache,
        triage_runner: Runner,
        budget: Budget,
        offline: bool,
        classify=None,
        max_case_searches: int | None = None,
    ):
        self.model, self.index = model, index
        client = CachedClient(model, agent_cache, budget, offline)
        tools = make_tools(index, embed, triage_runner, model, classify, max_case_searches)
        self.agent = LlmAgent(
            name="complaint_drafter",
            model=LiteLlm(model=model.litellm, llm_client=client),
            instruction=instruction,
            tools=tools,
        )
        self.known = set(index.by_id)

    async def _say(self, runner: AdkRunner, session_id: str, text: str) -> str:
        message = types.Content(role="user", parts=[types.Part(text=text)])
        final = ""
        async for event in runner.run_async(
            user_id="support", session_id=session_id, new_message=message
        ):
            if event.is_final_response() and event.content and event.content.parts:
                final = "".join(p.text or "" for p in event.content.parts)
        return final

    async def adraft(self, complaint: str) -> DraftResult:
        service = InMemorySessionService()
        runner = AdkRunner(agent=self.agent, app_name=APP, session_service=service)
        sid = str(uuid.uuid4())
        await service.create_session(
            app_name=APP,
            user_id="support",
            session_id=sid,
            state={"complaint": complaint, "retrieved": []},
        )
        raw = await self._say(runner, sid, f'Complaint:\n"""\n{complaint}\n"""')
        first = check = None
        attempts = 1
        while True:
            session = await service.get_session(app_name=APP, user_id="support", session_id=sid)
            retrieved = set(session.state.get("retrieved", []))
            check = K.check_draft(raw, complaint, self.known, retrieved)
            first = first or check
            if check.ok or attempts > MAX_REPAIRS:
                return DraftResult(
                    complaint, self.model.name, raw, check, first, attempts, sorted(retrieved)
                )
            attempts += 1
            problems = "; ".join(check.errors)
            raw = await self._say(
                runner,
                sid,
                f"Your answer failed the checks: {problems}. Answer again with one corrected "
                "JSON object and nothing else.",
            )

    def draft(self, complaint: str) -> DraftResult:
        return asyncio.run(self.adraft(complaint))


def triage_runner(cache: Cache, budget: Budget, provider) -> Runner:
    return Runner(cache, budget, provider, P.labels(), P.products(), workers=1)
