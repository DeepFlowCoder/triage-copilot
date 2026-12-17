"""A LiteLLM client for ADK that replays and records through the evals cache and budget brake."""

from __future__ import annotations

import json
import threading
import time

import litellm
from google.adk.models.lite_llm import LiteLLMClient

from triage_copilot import telemetry
from triage_copilot.evals.budget import Budget
from triage_copilot.evals.cache import Cache, CacheMiss, Entry, cache_key
from triage_copilot.evals.config import Model
from triage_copilot.evals.providers import TruncatedAnswer, worst_case_cost

REQUEST_ID = "agent_request_v1"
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


class CachedClient(LiteLLMClient):
    """One model's calls, keyed by the whole request: messages, tool declarations and options.

    A replay therefore makes the same tool calls as the recorded run, because the tools read
    only the committed index and the cached query vectors.
    """

    def __init__(self, model: Model, cache: Cache, budget: Budget, offline: bool):
        self.model, self.cache, self.budget, self.offline = model, cache, budget, offline

    def _key(self, messages, tools, kwargs) -> str:
        # Tool descriptions come from docstrings, whose indentation Python 3.13 strips: the
        # recorded keys hold for the interpreter pinned in .python-version (3.12) only.
        body = json.dumps(
            {"messages": messages, "tools": tools, "options": kwargs}, sort_keys=True, default=str
        )
        return cache_key(self.model.name, REQUEST_ID, body)

    async def acompletion(self, model, messages, tools, **kwargs):
        kwargs.pop("response_format", None)
        key = self._key(messages, tools, kwargs)
        hit = self.cache.get(key)
        if hit:
            return litellm.ModelResponse(**json.loads(hit.raw))
        if self.offline:
            raise CacheMiss(f"{self.model.name}: no cached agent call for key {key[:12]}")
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
        finish = str(resp.choices[0].finish_reason)
        truncated = finish in ("length", "max_tokens")
        self.cache.put(
            Entry(
                key=f"{key}!truncated-{time.time_ns()}" if truncated else key,
                model=self.model.name,
                prompt_id=REQUEST_ID,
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
