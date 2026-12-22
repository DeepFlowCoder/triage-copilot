"""A LiteLLM client for ADK that replays and records through the evals cache and budget brake."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass

import litellm
from google.adk.models.lite_llm import LiteLLMClient

from triage_copilot import telemetry
from triage_copilot.evals.budget import Budget
from triage_copilot.evals.cache import Cache, CacheMiss, Entry, cache_key
from triage_copilot.evals.config import Model
from triage_copilot.evals.providers import TruncatedAnswer, worst_case_cost

REQUEST_ID = "agent_request_v1"
REQUEST_ID_V2 = "agent_request_v2"
# Reasoning models bill their thinking as output, so the cap leaves room for it.
OUTPUT_CAP = 6000
# Gemini's free tier allows 15 requests a minute and retries cannot absorb that; each draft runs
# in its own thread, so one clock per provider is shared by all of them.
PACE_S = {"gemini": 4.5}
_pace_lock = threading.Lock()
_last_call: dict[str, float] = {}


def _pace(provider: str) -> None:
    gap = PACE_S.get(provider)
    if gap is None:
        return
    with _pace_lock:
        wait = _last_call.get(provider, 0.0) + gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call[provider] = time.monotonic()


class CallLimit(RuntimeError):
    """A request reached its cap of model calls; nothing further is sent."""


@dataclass
class Tally:
    """Model calls of one draft's agent and verifier, answered by the provider or replayed.

    The cascade's own LLM fallback call is outside it; it is made before the draft starts.
    """

    max_calls: int | None = None
    calls: int = 0
    agent_cost_usd: float = 0.0
    verifier_cost_usd: float = 0.0
    latency_s: float = 0.0

    def start_call(self) -> None:
        if self.max_calls is not None and self.calls >= self.max_calls:
            raise CallLimit(f"the request reached its {self.max_calls} model calls")
        self.calls += 1

    def add(self, cost_usd: float, latency_s: float, verifier: bool = False) -> None:
        if verifier:
            self.verifier_cost_usd += cost_usd
        else:
            self.agent_cost_usd += cost_usd
        self.latency_s += latency_s

    @property
    def cost_usd(self) -> float:
        return self.agent_cost_usd + self.verifier_cost_usd


def paced(provider):
    """`provider` that waits its turn on the provider's request clock before each call."""

    def call(model, prompt, max_tokens, response_format=None):
        _pace(model.provider)
        if response_format is None:
            return provider(model, prompt, max_tokens)
        return provider(model, prompt, max_tokens, response_format)

    return call


class CachedClient(LiteLLMClient):
    """One model's calls, keyed by the whole request: messages, tool declarations and options.

    A replay therefore makes the same tool calls as the recorded run, because the tools read
    only the committed index and the cached query vectors.
    """

    def __init__(
        self,
        model: Model,
        cache: Cache,
        budget: Budget,
        offline: bool,
        request_id: str = REQUEST_ID,
        tally: Tally | None = None,
    ):
        self.model, self.cache, self.budget, self.offline = model, cache, budget, offline
        self.request_id, self.tally = request_id, tally or Tally()

    def _key(self, messages, tools, kwargs) -> str:
        # Tool descriptions come from docstrings, whose indentation Python 3.13 strips: the
        # recorded keys hold for the interpreter pinned in .python-version (3.12) only.
        body = json.dumps(
            {"messages": messages, "tools": tools, "options": kwargs}, sort_keys=True, default=str
        )
        return cache_key(self.model.name, self.request_id, body)

    async def acompletion(self, model, messages, tools, **kwargs):
        kwargs.pop("response_format", None)
        key = self._key(messages, tools, kwargs)
        hit = self.cache.get(key)
        if hit:
            self.tally.start_call()
            self.tally.add(hit.cost_usd, hit.latency_s)
            return litellm.ModelResponse(**json.loads(hit.raw))
        if self.offline:
            raise CacheMiss(f"{self.model.name}: no cached agent call for key {key[:12]}")
        self.tally.start_call()
        worst = worst_case_cost(self.model, json.dumps(messages) + json.dumps(tools), OUTPUT_CAP)
        self.budget.reserve(self.model.provider, worst)
        _pace(self.model.provider)
        started = time.perf_counter()
        with telemetry.llm_span(self.model.name, "agent_step") as span:
            try:
                resp = await litellm.acompletion(
                    model=model,
                    messages=messages,
                    tools=tools or None,
                    max_tokens=OUTPUT_CAP,
                    drop_params=True,
                    num_retries=3,
                    timeout=180,
                    **kwargs,
                )
            except BaseException:
                self.budget.settle(self.model.provider, worst)
                raise
            latency = time.perf_counter() - started
            usage = resp.usage
            cost = round(self.model.cost(int(usage.prompt_tokens), int(usage.completion_tokens)), 8)
            telemetry.record_usage(
                span, int(usage.prompt_tokens), int(usage.completion_tokens), cost, latency
            )
        self.budget.settle(self.model.provider, worst, cost)
        self.tally.add(cost, latency)
        finish = str(resp.choices[0].finish_reason)
        truncated = finish in ("length", "max_tokens")
        self.cache.put(
            Entry(
                key=f"{key}!truncated-{time.time_ns()}" if truncated else key,
                model=self.model.name,
                prompt_id=self.request_id,
                raw=resp.model_dump_json(),
                input_tokens=int(usage.prompt_tokens),
                output_tokens=int(usage.completion_tokens),
                latency_s=round(latency, 4),
                cost_usd=cost,
                finish_reason=finish,
            )
        )
        if truncated:
            raise TruncatedAnswer(f"{self.model.name} stopped at the {OUTPUT_CAP}-token cap")
        return resp
