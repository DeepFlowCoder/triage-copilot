"""Paths, the dated model registry and the sets each model tier is evaluated on."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import yaml

# The models whose answers must all agree before a gold label is trusted; the Bandeja shows the
# same trio, so it lives here and not beside the CLI that imports litellm.
STRONG_VOTERS = ("gemini-4-hydrogen", "claude-sonnet-5-5", "gpt-6-2-sol")

ROOT = Path(__file__).resolve().parents[3]
# The technical sections of the README; their generated blocks are rewritten by the commands
# that own them (evals, cascade, privacy, agent), so the README top holds only the case.
TECH_REF = ROOT / "docs" / "technical-reference.md"
PRICES = ROOT / "config" / "prices.yaml"
RESULTS = ROOT / "results"
CACHE_DIR = RESULTS / "cache"
SPEND_CSV = RESULTS / "spend.csv"
SUMMARY_JSON = RESULTS / "summary.json"
TABLE_MD = RESULTS / "table.md"
DATA = ROOT / "data"

# Cheap and local models answer every set (2,000 bank + 200 gold + 200 Spanish mirror = 2,400);
# strong models answer only the 400 gold and Spanish complaints.
SETS_BY_TIER = {
    "small": ["bank", "gold", "gold_es"],
    "local": ["bank", "gold", "gold_es"],
    "strong": ["gold", "gold_es"],
}


# How a model is asked to format its answer. The prompt is the same in both; only the request
# changes: json_schema sends each provider's own constrained-output field (see providers.py).
FREE_TEXT = "free_text"
JSON_SCHEMA = "json_schema"
PROTOCOLS = (FREE_TEXT, JSON_SCHEMA)
PROTOCOL_LABEL = {FREE_TEXT: "free text", JSON_SCHEMA: "JSON schema"}
_PROTOCOL_SEP = "@"


_PROMPT_SEP = "#"
PROMPT_V1 = "triage_v1"
PROMPT_V2 = "triage_v2"
PROMPTS = (PROMPT_V1, PROMPT_V2)


def row_key(model: str, protocol: str, prompt: str = PROMPT_V1) -> str:
    """The key of a model's rows in results/summary.json.

    Free text with triage_v1 keeps the bare model name, so every earlier row keeps its key.
    """
    key = model if protocol == FREE_TEXT else f"{model}{_PROTOCOL_SEP}{protocol}"
    return key if prompt == PROMPT_V1 else f"{key}{_PROMPT_SEP}{prompt}"


def split_row(key: str) -> tuple[str, str, str]:
    """(model, protocol, prompt) of a summary row key."""
    rest, sep, prompt = key.partition(_PROMPT_SEP)
    model, psep, protocol = rest.partition(_PROTOCOL_SEP)
    return model, protocol if psep else FREE_TEXT, prompt if sep else PROMPT_V1


def split_row_key(key: str) -> tuple[str, str]:
    model, protocol, _ = split_row(key)
    return model, protocol


@dataclass(frozen=True)
class Model:
    name: str
    litellm: str
    provider: str
    tier: str
    input_per_mtok: float
    output_per_mtok: float
    as_of: str
    api_base: str | None = None

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        return (input_tokens * self.input_per_mtok + output_tokens * self.output_per_mtok) / 1e6


@dataclass(frozen=True)
class Registry:
    models: dict[str, Model]
    budgets_usd: dict[str, float]
    free_tier_providers: tuple[str, ...]


def load_registry(path: Path = PRICES) -> Registry:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    models = {}
    for name, m in raw["models"].items():
        models[name] = Model(
            name=name,
            litellm=m["litellm"],
            provider=m["provider"],
            tier=m["tier"],
            input_per_mtok=float(m["input_per_mtok"]),
            output_per_mtok=float(m["output_per_mtok"]),
            as_of=str(m["as_of"]),
            api_base=m.get("api_base"),
        )
    return Registry(models, dict(raw["budgets_usd"]), tuple(raw["free_tier_providers"]))


def labels() -> list[str]:
    values = json.loads((DATA / "labels.json").read_text(encoding="utf-8")).values()
    return sorted(set(values))
