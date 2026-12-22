"""The ADK agent that drafts a cited reply, and the loop that holds it to the code checks."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import Runner as AdkRunner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from triage_copilot.agent import citations as K
from triage_copilot.agent import judge as J
from triage_copilot.agent import verifier as V
from triage_copilot.agent.embed import QueryEmbedder
from triage_copilot.agent.index import Index
from triage_copilot.agent.llm import REQUEST_ID, CachedClient, CallLimit, Tally
from triage_copilot.agent.tools import make_tools
from triage_copilot.evals import prompt as P
from triage_copilot.evals.budget import Budget
from triage_copilot.evals.cache import Cache
from triage_copilot.evals.config import ROOT, Model
from triage_copilot.evals.runner import Runner

AGENT_PROMPT = ROOT / "prompts" / "agent_v1.md"
AGENT_PROMPT_V2 = ROOT / "prompts" / "agent_v2.md"
APP = "triage-copilot"
MAX_REPAIRS = 2


def instruction_from(path):
    def instruction(_ctx) -> str:
        # A callable keeps ADK from reading braces in the prompt as state variables.
        return path.read_text(encoding="utf-8")

    return instruction


@dataclass
class DraftResult:
    complaint: str
    model: str
    raw: str
    check: K.Check
    first_check: K.Check
    attempts: int
    retrieved: list[str] = field(default_factory=list)
    verification: dict | None = None  # None when no verifier read the draft
    tally: Tally = field(default_factory=Tally)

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
        prompt: Path = AGENT_PROMPT,
        request_id: str = REQUEST_ID,
        verifier: Model | None = None,
        verify_runner: Runner | None = None,
        max_calls: int | None = None,
    ):
        """With a `verifier` and its runner, a delivered draft is first checked claim by claim."""
        self.model, self.index = model, index
        self.verifier, self.verify_runner = verifier, verify_runner
        self.tally = Tally(max_calls)
        client = CachedClient(model, agent_cache, budget, offline, request_id, self.tally)
        tools = make_tools(index, embed, triage_runner, model, classify, max_case_searches)
        self.agent = LlmAgent(
            name="complaint_drafter",
            model=LiteLlm(model=model.litellm, llm_client=client),
            instruction=instruction_from(prompt),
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
                result = DraftResult(
                    complaint,
                    self.model.name,
                    raw,
                    check,
                    first,
                    attempts,
                    sorted(retrieved),
                    tally=self.tally,
                )
                if self.verifier is not None:
                    result.verification = {
                        "verifier": self.verifier.name,
                        "first_unsupported": None,
                        "repaired": False,
                        "dropped": 0,
                        "outcome": "not_reached",
                    }
                    if check.ok:
                        await self._verify_and_repair(result, runner, service, sid)
                return result
            attempts += 1
            problems = "; ".join(check.errors)
            raw = await self._say(
                runner,
                sid,
                f"Your answer failed the checks: {problems}. Answer again with one corrected "
                "JSON object and nothing else.",
            )

    def _verify(self, complaint: str, draft: K.Draft) -> J.Verdict | None:
        self.tally.start_call()
        verdict, cost, latency = V.verify(
            self.verify_runner, self.verifier, complaint, draft, self.index
        )
        self.tally.add(cost, latency, verifier=True)
        return verdict

    async def _verify_and_repair(self, result: DraftResult, runner, service, sid: str) -> None:
        """Deliver only claims a verifier supports; rewrite the rest once, then drop what stays.

        Fails closed: a verifier that gives no verdict, a call cap reached, or no supported
        claim left means the draft is not delivered. The result keeps what each step found.
        """
        complaint = result.complaint
        info = result.verification
        final, errors = result.check.draft, []
        total, valid = result.check.cites_total, result.check.cites_valid
        try:
            verdict = self._verify(complaint, final)
            if verdict is None:
                errors.append("the verifier gave no usable verdict")
            elif not verdict.faithful:
                info["first_unsupported"] = verdict.supported.count(False)
                notes = "; ".join(
                    f'claim {n} "{c.text}": {note}'
                    for n, (c, ok, note) in enumerate(
                        zip(final.claims, verdict.supported, verdict.notes, strict=True), 1
                    )
                    if not ok
                )
                info["repaired"] = True
                raw = await self._say(
                    runner,
                    sid,
                    "A reviewer checked each claim against the text it cites and found these "
                    f"unsupported: {notes}. Rewrite each one so it states only what its cited "
                    "text says, or remove it. Answer again with one corrected JSON object and "
                    "nothing else.",
                )
                session = await service.get_session(app_name=APP, user_id="support", session_id=sid)
                retrieved = set(session.state.get("retrieved", []))
                check = K.check_draft(raw, complaint, self.known, retrieved)
                result.raw = raw
                if check.ok:
                    final = check.draft
                    total, valid = check.cites_total, check.cites_valid
                    verdict = self._verify(complaint, final)
                else:
                    # One repair round only: keep the first draft and drop its unsupported claims.
                    info["repair_failed_checks"] = check.errors
                if verdict is None:
                    errors.append("the verifier gave no usable verdict")
                else:
                    kept = tuple(
                        c for c, ok in zip(final.claims, verdict.supported, strict=True) if ok
                    )
                    info["dropped"] = len(final.claims) - len(kept)
                    final = replace(final, claims=kept)
                    if not kept:
                        errors.append("no claim is supported by its cited text")
        except CallLimit as e:
            errors.append(str(e))
        info["outcome"] = (
            "undelivered"
            if errors
            else "verified"
            if info["first_unsupported"] is None
            else "repaired"
        )
        # A new Check: the first try's check is the same object and must keep its record.
        result.check = K.Check(final, errors, total, valid)

    def draft(self, complaint: str) -> DraftResult:
        return asyncio.run(self.adraft(complaint))


def triage_runner(cache: Cache, budget: Budget, provider) -> Runner:
    return Runner(cache, budget, provider, P.labels(), P.products(), workers=1)
