"""Live mode: the cascade classifies, then the ADK agent drafts a cited reply with Gemini.

The cascade's answer is the agent's `classify_complaint` tool, so the agent starts from the
classification the visitor sees. Every model call is a span with tokens, cost and latency.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from triage_copilot import telemetry
from triage_copilot.agent.drafter import AGENT_PROMPT_V2, Drafter, triage_runner
from triage_copilot.agent.embed import QueryEmbedder
from triage_copilot.agent.index import Index
from triage_copilot.agent.llm import REQUEST_ID_V2, paced
from triage_copilot.cascade import model as M
from triage_copilot.cascade.router import Router, chosen_threshold
from triage_copilot.evals import config as EC
from triage_copilot.evals.budget import Budget
from triage_copilot.evals.cache import Cache
from triage_copilot.evals.providers import litellm_provider

LIVE_MODEL = "gemini-3.1-flash-lite"  # free tier, and the cascade's fallback model
# Case searches one live request may send to BigQuery. With the daily limit of live requests
# and the bytes each job may bill, a month at the limit stays inside the free 1 TiB of queries.
MAX_CASE_SEARCHES = 4
# Every model call of one live request, the drafting steps, the verifier and the one repair
# round included, counts against this cap: the recorded runs average 5.8 drafting calls, and the
# verifier adds at most two more and the repair a few. At the 200 requests a day the demo allows,
# the free Gemini key sees at most 200 times this many calls.
MAX_MODEL_CALLS = 14


@dataclass
class LiveResult:
    label: str | None
    source: str  # "local" or "llm"
    confidence: float
    reply: str | None  # None when no draft passed the citation checks
    claims: list[dict] = field(default_factory=list)
    sources: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0


class LiveService:
    def __init__(
        self,
        index: Index,
        cascade: M.TriageModel,
        threshold: float,
        registry: EC.Registry,
        work_dir: Path,
        provider=litellm_provider,
        online: bool = True,
    ):
        self.index, self.cascade, self.registry = index, cascade, registry
        self.model = registry.models[LIVE_MODEL]
        self.provider, self.online = provider, online
        self.cache = Cache(work_dir / "cache")
        self.budget = Budget(registry, self.cache)
        self.embed = QueryEmbedder(work_dir / "queries.jsonl", online=online)
        self.runner = triage_runner(self.cache, self.budget, provider)
        self.verify_runner = triage_runner(
            self.cache, self.budget, paced(provider) if provider else None
        )
        self.router = Router(cascade, threshold, self.model, self.runner)

    @classmethod
    def from_environment(cls, index: Index) -> LiveService:
        work = Path(os.environ.get("TRIAGE_WORK_DIR", tempfile.gettempdir())) / "triage-live"
        return cls(index, M.load(), chosen_threshold(), EC.load_registry(), work)

    def run(self, complaint: str) -> LiveResult:
        with telemetry.tracer().start_as_current_span("triage.request") as root:
            with telemetry.metered() as meter:
                result = self._run(complaint, root)
            result.calls, result.input_tokens = meter.calls, meter.input_tokens
            result.output_tokens, result.cost_usd = meter.output_tokens, meter.cost_usd
            result.latency_s = meter.latency_s
            root.set_attribute("gen_ai.usage.input_tokens", meter.input_tokens)
            root.set_attribute("gen_ai.usage.output_tokens", meter.output_tokens)
            root.set_attribute("triage.cost_usd", meter.cost_usd)
            root.set_attribute("triage.model_calls", meter.calls)
            return result

    def _run(self, complaint: str, root) -> LiveResult:
        root.set_attribute("triage.complaint_chars", len(complaint))
        with telemetry.tracer().start_as_current_span("cascade.route") as span:
            routed = self.router.route(complaint)
            span.set_attribute("triage.route", routed.source)
            span.set_attribute("triage.confidence", routed.confidence)
            span.set_attribute("triage.threshold", self.router.threshold)
        result = LiveResult(routed.label, routed.source, routed.confidence, None)

        def classify(_complaint: str) -> dict:
            return {
                "problem": routed.label,
                "confidence": round(routed.confidence, 3),
                "answered_by": "local cascade model" if routed.source == "local" else "LLM",
            }

        drafter = Drafter(
            self.model,
            self.index,
            self.embed,
            self.cache,
            self.runner,
            self.budget,
            offline=False,
            classify=classify,
            max_case_searches=MAX_CASE_SEARCHES,
            prompt=AGENT_PROMPT_V2,
            request_id=REQUEST_ID_V2,
            # The demo has only the free Gemini key, so the model that drafts also verifies;
            # offline the verifier comes from another provider (agent/verifier.py).
            verifier=self.model,
            verify_runner=self.verify_runner,
            max_calls=MAX_MODEL_CALLS,
        )
        with telemetry.tracer().start_as_current_span("agent.draft") as span:
            res = drafter.draft(complaint)
            span.set_attribute("triage.attempts", res.attempts)
            span.set_attribute("triage.delivered", res.delivered)
            if res.verification is not None:
                span.set_attribute("triage.verification", res.verification["outcome"])
                span.set_attribute("triage.claims_dropped", res.verification["dropped"])
        if res.delivered and res.check.draft is not None:
            d = res.check.draft
            result.reply = d.text()
            result.claims = [{"text": c.text, "cites": list(c.cites)} for c in d.claims]
            result.sources = {
                i: self.index.by_id[i].title for c in d.claims for i in c.cites if i in self.index
            }
        else:
            result.errors = list(res.check.errors)
        return result
