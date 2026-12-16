"""The LLM the cascade falls back to: the most accurate small model of the part 2 table."""

from __future__ import annotations

from triage_copilot.evals.config import Model, Registry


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
