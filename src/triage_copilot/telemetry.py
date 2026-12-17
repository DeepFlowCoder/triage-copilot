"""OpenTelemetry spans for model calls, and the per-request meter the demo shows its visitor.

The API half of OpenTelemetry is a no-op until the demo installs an SDK provider, so the offline
evals and the agent replay run these calls unchanged.
"""

from __future__ import annotations

import contextlib
import contextvars
import threading
from dataclasses import dataclass, field

from opentelemetry import trace

TRACER_NAME = "triage_copilot"


_provider = None


def use_provider(provider) -> None:
    """Record this app's spans with `provider` without making it the global provider.

    A global provider would also export google-adk's own spans, whose attributes carry the
    complaint, the prompt and the draft; only the spans created here are exported.
    """
    global _provider
    _provider = provider


def tracer() -> trace.Tracer:
    if _provider is not None:
        return _provider.get_tracer(TRACER_NAME)
    return trace.get_tracer(TRACER_NAME)


@dataclass
class Meter:
    """Tokens, cost and latency of the model calls made while one request runs."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, input_tokens: int, output_tokens: int, cost_usd: float, latency_s: float) -> None:
        with self._lock:
            self.calls += 1
            self.input_tokens += input_tokens
            self.output_tokens += output_tokens
            self.cost_usd += cost_usd
            self.latency_s += latency_s


_meter: contextvars.ContextVar[Meter | None] = contextvars.ContextVar("meter", default=None)


@contextlib.contextmanager
def metered():
    """Collect every model call made inside the block, including those in worker tasks."""
    meter = Meter()
    token = _meter.set(meter)
    try:
        yield meter
    finally:
        _meter.reset(token)


@contextlib.contextmanager
def llm_span(model: str, purpose: str):
    """Span for one model call; the caller reports the usage with `record_usage` on success."""
    with tracer().start_as_current_span(f"llm.{purpose}") as span:
        span.set_attribute("gen_ai.request.model", model)
        yield span


def record_usage(
    span: trace.Span, input_tokens: int, output_tokens: int, cost_usd: float, latency_s: float
) -> None:
    span.set_attribute("gen_ai.usage.input_tokens", input_tokens)
    span.set_attribute("gen_ai.usage.output_tokens", output_tokens)
    span.set_attribute("triage.cost_usd", cost_usd)
    span.set_attribute("triage.latency_s", round(latency_s, 4))
    meter = _meter.get()
    if meter is not None:
        meter.add(input_tokens, output_tokens, cost_usd, latency_s)
