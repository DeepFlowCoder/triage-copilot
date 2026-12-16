"""LiteLLM-backed provider call. Tests and offline runs pass a different callable."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol

from triage_copilot.evals.config import Model

MAX_OUTPUT_TOKENS = 400


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    latency_s: float


class Provider(Protocol):
    def __call__(self, model: Model, prompt: str) -> Completion: ...


def litellm_provider(model: Model, prompt: str) -> Completion:
    import litellm

    kwargs = {"api_base": model.api_base} if model.api_base else {}
    started = time.perf_counter()
    resp = litellm.completion(
        model=model.litellm,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        max_tokens=MAX_OUTPUT_TOKENS,
        num_retries=3,
        timeout=120,
        **kwargs,
    )
    latency = time.perf_counter() - started
    usage = resp.usage
    return Completion(
        text=resp.choices[0].message.content or "",
        input_tokens=int(usage.prompt_tokens),
        output_tokens=int(usage.completion_tokens),
        latency_s=latency,
    )


def worst_case_cost(model: Model, prompt: str) -> float:
    """Upper bound used to reserve budget before a call: 4 characters per token, full output."""
    return model.cost(len(prompt) // 3 + 1, MAX_OUTPUT_TOKENS)
