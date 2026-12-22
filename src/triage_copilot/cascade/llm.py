"""The LLM route the cascade falls back to: a small model, a prompt and an output protocol."""

from __future__ import annotations

from dataclasses import dataclass

from triage_copilot.evals.config import (
    FREE_TEXT,
    PROMPT_V1,
    PROTOCOL_LABEL,
    Model,
    Registry,
    row_key,
    split_row,
)


def best_small_llm(summary: dict, registry: Registry) -> Model:
    """Highest bank accuracy among the small API models; ties go to the cheaper, then by name."""
    scored = []
    for name, sets in summary["models"].items():
        model = registry.models.get(name)
        if model is None or model.tier != "small" or "bank" not in sets:
            continue
        scored.append((-sets["bank"]["accuracy"]["value"], sets["bank"]["cost_per_1000_usd"], name))
    if not scored:
        raise ValueError("no small model has a bank result in results/summary.json")
    return registry.models[min(scored)[2]]


def route_label(model: str, prompt: str = PROMPT_V1, protocol: str = FREE_TEXT) -> str:
    """How a route is named in the results: the bare model name for the original free-text run."""
    if prompt == PROMPT_V1 and protocol == FREE_TEXT:
        return model
    return f"{model} ({prompt}, {PROTOCOL_LABEL[protocol]})"


@dataclass(frozen=True)
class Route:
    """An LLM, the prompt it is given and how its answer is formatted."""

    model: Model
    prompt: str = PROMPT_V1
    protocol: str = FREE_TEXT

    @property
    def label(self) -> str:
        return route_label(self.model.name, self.prompt, self.protocol)

    @property
    def key(self) -> str:
        return row_key(self.model.name, self.protocol, self.prompt)


def best_route(summary: dict, registry: Registry) -> Route:
    """The small-model route with the highest accuracy on the validation sample.

    The sweep and the choice of LLM both read validation; the test bank only scores the result.
    """
    scored = []
    for key, sets in summary["models"].items():
        name, protocol, prompt = split_row(key)
        model = registry.models.get(name)
        if model is None or model.tier != "small" or "validation" not in sets:
            continue
        r = sets["validation"]
        scored.append(
            (-r["accuracy"]["value"], r["cost_per_1000_usd"], key, Route(model, prompt, protocol))
        )
    if not scored:
        raise ValueError("no small model has a validation result in results/summary.json")
    return min(scored, key=lambda t: t[:3])[3]
