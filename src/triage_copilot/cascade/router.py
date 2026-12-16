"""The cascade: answer locally at or above the confidence threshold, else ask the LLM."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from triage_copilot.cascade.model import TriageModel
from triage_copilot.evals import report
from triage_copilot.evals.config import RESULTS, Model
from triage_copilot.evals.runner import Runner

SWEEP_JSON = RESULTS / "cascade_sweep.json"


@dataclass(frozen=True)
class Routed:
    label: str | None  # None: the LLM answered with something that is not a valid triage object
    source: str  # "local" or "llm"
    confidence: float  # of the local model, whichever answered
    cost_usd: float


def chosen_threshold(path: Path = SWEEP_JSON) -> float:
    return json.loads(path.read_text(encoding="utf-8"))["chosen"]["threshold"]


class Router:
    def __init__(self, model: TriageModel, threshold: float, llm: Model, runner: Runner):
        self.model, self.threshold, self.llm, self.runner = model, threshold, llm, runner

    def route(self, text: str) -> Routed:
        pred = self.model.predict([text])
        label, conf = pred.labels[0], float(pred.confidence[0])
        if conf >= self.threshold:
            return Routed(label, "local", conf, 0.0)
        entry = self.runner.answer(self.llm, text)
        return Routed(
            report.predict(entry, self.runner.problems, self.runner.prods),
            "llm",
            conf,
            entry.cost_usd,
        )
