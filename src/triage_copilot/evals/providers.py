"""LiteLLM-backed provider call. Tests pass a scripted callable; offline runs pass no provider."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol

from triage_copilot.evals import prompt as P
from triage_copilot.evals.config import Model

# Triage answers are short, but reasoning models bill their thinking as output and can spend a
# small cap before writing the JSON, so the cap leaves room for it.
TRIAGE_OUTPUT_CAP = 4000
# A Spanish translation is at most about one token per 2 characters of the English text.
TRANSLATE_CHARS_PER_TOKEN = 2
TRANSLATE_HEADROOM = 400
# LiteLLM's openai route reads OPENAI_API_KEY when no key is given; the local server needs none
# and must never receive a real key.
LOCAL_PLACEHOLDER_KEY = "not-needed"


class TruncatedAnswer(RuntimeError):
    """The provider stopped at the output cap, so the answer is cut and is not recorded."""


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    latency_s: float
    finish_reason: str


class Provider(Protocol):
    def __call__(
        self, model: Model, prompt: str, max_tokens: int, response_format: dict | None = None
    ) -> Completion: ...


def output_cap(task: str, text: str) -> int:
    if task == P.TRANSLATE_VERSION:
        return len(text) // TRANSLATE_CHARS_PER_TOKEN + TRANSLATE_HEADROOM
    return TRIAGE_OUTPUT_CAP


def litellm_provider(
    model: Model, prompt: str, max_tokens: int, response_format: dict | None = None
) -> Completion:
    import litellm

    kwargs: dict = {}
    if model.api_base:
        kwargs = {"api_base": model.api_base, "api_key": LOCAL_PLACEHOLDER_KEY}
    if response_format is not None:
        if model.provider == "anthropic":
            # LiteLLM turns response_format into Anthropic's deprecated output_format; the
            # generally available field is output_config.format, which it passes through.
            schema = response_format["json_schema"]["schema"]
            kwargs["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
        else:
            kwargs["response_format"] = response_format
    started = time.perf_counter()
    resp = litellm.completion(
        model=model.litellm,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        # Claude and GPT-6 reasoning models reject temperature=0; they run at their own default.
        drop_params=True,
        max_tokens=max_tokens,
        num_retries=3,
        timeout=120,
        **kwargs,
    )
    latency = time.perf_counter() - started
    usage = resp.usage
    choice = resp.choices[0]
    return Completion(
        text=choice.message.content or "",
        input_tokens=int(usage.prompt_tokens),
        output_tokens=int(usage.completion_tokens),
        latency_s=latency,
        finish_reason=str(choice.finish_reason),
    )


def worst_case_cost(model: Model, prompt: str, max_tokens: int) -> float:
    """Upper bound reserved before a call: one token per 3 characters of prompt, full output cap."""
    return model.cost(len(prompt) // 3 + 1, max_tokens)
