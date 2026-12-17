"""Traces carry tokens, cost and latency for every model call of a live request (the brief)."""

import json

import litellm
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from triage_copilot import telemetry
from triage_copilot.agent import corpus as C
from triage_copilot.agent import index as I
from triage_copilot.cascade import model as M
from triage_copilot.demo import tracing
from triage_copilot.demo.live import LIVE_MODEL, LiveService
from triage_copilot.evals import config as EC
from triage_copilot.evals import prompt as P
from triage_copilot.evals.providers import Completion

COMPLAINT = (
    "My account was limited after I provided the requested documents and the company is "
    "holding my money without explaining when I can withdraw it."
)
IN, OUT = 100, 20


def _tool_call(name, args):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call-{name}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
        ],
    }


def scripted_model(monkeypatch):
    """The model asks for the classification, then a case search, then answers with a draft."""
    final = {
        "language": "en",
        "greeting": "Hello,",
        "claims": [{"text": "You say your funds are held.", "cites": ["complaint"]}],
        "closing": "Regards",
    }
    steps = [
        _tool_call("classify_complaint", {}),
        _tool_call("search_cases", {"query": "account limited funds held"}),
        {"role": "assistant", "content": json.dumps(final)},
    ]
    calls = []

    async def acompletion(**kwargs):
        message = steps[min(len(calls), len(steps) - 1)]
        calls.append(kwargs["messages"])
        return litellm.ModelResponse(
            choices=[{"index": 0, "finish_reason": "stop", "message": message}],
            usage=litellm.Usage(prompt_tokens=IN, completion_tokens=OUT, total_tokens=IN + OUT),
        )

    monkeypatch.setattr("triage_copilot.agent.llm.litellm.acompletion", acompletion)
    return calls


@pytest.fixture
def spans(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(telemetry, "tracer", lambda: provider.get_tracer("test"))
    return exporter


def service(tmp_path, threshold=0.0, provider=None):
    idx = I.load_index()
    svc = LiveService(
        idx, M.load(), threshold, EC.load_registry(), tmp_path, provider=provider, online=False
    )
    case_vector = idx.vectors[idx.docs.index(next(d for d in idx.docs if d.kind == C.CASE))]
    svc.embed = lambda text: case_vector
    return svc


def test_a_live_request_records_one_span_per_model_call_with_tokens_cost_and_latency(
    tmp_path, monkeypatch, spans
):
    scripted_model(monkeypatch)
    result = service(tmp_path).run(COMPLAINT)
    assert result.reply and result.sources == {}
    by_name = {}
    for s in spans.get_finished_spans():
        by_name.setdefault(s.name, []).append(s)
    assert len(by_name["llm.agent_step"]) == 3
    assert len(by_name["retrieval.search"]) == 1 and len(by_name["cascade.route"]) == 1
    price = EC.load_registry().models[LIVE_MODEL]
    for s in by_name["llm.agent_step"]:
        a = s.attributes
        assert a["gen_ai.usage.input_tokens"] == IN and a["gen_ai.usage.output_tokens"] == OUT
        assert a["triage.cost_usd"] == pytest.approx(price.cost(IN, OUT))
        assert a["triage.latency_s"] >= 0
    (root,) = by_name["triage.request"]
    assert root.attributes["gen_ai.usage.input_tokens"] == 3 * IN
    assert root.attributes["triage.cost_usd"] == pytest.approx(3 * price.cost(IN, OUT))
    assert all(
        s.parent is not None for s in spans.get_finished_spans() if s.name != "triage.request"
    )
    assert (result.calls, result.input_tokens, result.output_tokens) == (3, 3 * IN, 3 * OUT)


def test_the_agent_classifies_with_the_cascade_answer_the_visitor_sees(
    tmp_path, monkeypatch, spans
):
    seen = scripted_model(monkeypatch)
    result = service(tmp_path).run(COMPLAINT)
    tool_reply = next(m for m in seen[1] if m.get("role") == "tool")
    assert json.loads(tool_reply["content"])["problem"] == result.label
    assert result.source == "local"


def test_a_low_confidence_complaint_goes_to_the_llm_and_its_call_is_traced(
    tmp_path, monkeypatch, spans
):
    scripted_model(monkeypatch)
    answer = {
        "problem": P.labels()[0],
        "product": P.products()[0],
        "confidence": 0.9,
        "reason": "x",
    }

    def provider(model, prompt, cap):
        return Completion(json.dumps(answer), 200, 30, 0.4, "stop")

    result = service(tmp_path, threshold=1.01, provider=provider).run(COMPLAINT)
    assert result.source == "llm" and result.label == P.labels()[0]
    (triage,) = [s for s in spans.get_finished_spans() if s.name == "llm.triage"]
    assert triage.attributes["gen_ai.usage.input_tokens"] == 200


def test_a_failed_model_call_still_closes_its_span_with_the_error(tmp_path, monkeypatch, spans):
    async def boom(**kwargs):
        raise RuntimeError("quota")

    monkeypatch.setattr("triage_copilot.agent.llm.litellm.acompletion", boom)
    with pytest.raises(RuntimeError):
        service(tmp_path).run(COMPLAINT)
    (call,) = [s for s in spans.get_finished_spans() if s.name == "llm.agent_step"]
    assert call.status.status_code.name == "ERROR"


@pytest.fixture(autouse=True)
def _no_provider_left_behind():
    yield
    telemetry.use_provider(None)


def test_configured_the_way_the_app_does_no_span_carries_the_complaint_text(tmp_path, monkeypatch):
    scripted_model(monkeypatch)
    exporter = InMemorySpanExporter()
    tracing.configure("memory", exporter)
    result = service(tmp_path).run(COMPLAINT)
    assert result.reply
    spans = exporter.get_finished_spans()
    # google-adk's own spans (call_llm, execute_tool) hold the prompt, complaint and draft.
    assert {s.name for s in spans} >= {"triage.request", "llm.agent_step", "retrieval.search"}
    assert COMPLAINT not in json.dumps([dict(s.attributes) for s in spans], default=str)
    assert not any(s.name in ("call_llm", "execute_tool") for s in spans)


def test_tracing_configure_installs_a_provider_that_exports_to_the_given_exporter():
    exporter = InMemorySpanExporter()
    provider = tracing.configure("memory", exporter)
    with provider.get_tracer("t").start_as_current_span("x"):
        pass
    assert [s.name for s in exporter.get_finished_spans()] == ["x"]
    with pytest.raises(ValueError):
        tracing.configure("bogus")
    assert tracing.configure("none") is None
