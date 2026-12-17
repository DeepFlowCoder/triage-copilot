"""The four tools the agent calls. They read the committed index and the evals cache only."""

from __future__ import annotations

import functools

from google.adk.tools import ToolContext

from triage_copilot import telemetry
from triage_copilot.agent import corpus as C
from triage_copilot.agent.embed import EmbedMiss, QueryEmbedder
from triage_copilot.agent.index import Index
from triage_copilot.evals import prompt as P
from triage_copilot.evals.budget import BudgetExceeded
from triage_copilot.evals.cache import CacheMiss
from triage_copilot.evals.config import Model
from triage_copilot.evals.runner import Runner

EXCERPT_CHARS = 700


def _remember(tool_context: ToolContext, ids: list[str]) -> None:
    seen = list(tool_context.state.get("retrieved", []))
    tool_context.state["retrieved"] = seen + [i for i in ids if i not in seen]


def _recoverable(fn):
    """Return a tool's failure to the model as data so it can retry; replay misses still stop.

    Models sometimes call a tool with an argument it does not take, or the embedding service
    rate-limits; neither should end a whole run.
    """

    @functools.wraps(fn)
    def call(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (CacheMiss, EmbedMiss, BudgetExceeded):
            raise
        except Exception as e:
            return {"error": f"{type(e).__name__}: {str(e)[:200]}"}

    return call


def _view(hit) -> dict:
    d = hit.doc
    out = {"id": d.id, "title": d.title, "score": round(hit.score, 3)}
    if d.kind == C.CASE:
        out["company_response"] = d.meta["company_response"]
        out["problem"] = d.meta["label"]
        out["excerpt"] = d.text[:EXCERPT_CHARS]
    else:
        out["text"] = d.text
    return out


def make_tools(
    index: Index,
    embed: QueryEmbedder,
    runner: Runner,
    model: Model,
    classify=None,
    max_case_searches: int | None = None,
) -> list:
    """Tool functions closed over one index and one classifier; ADK reads their docstrings.

    `classify(complaint) -> dict` replaces the LLM classifier, so the demo can answer with the
    cascade; the tool's name and docstring stay the same, which keeps recorded requests valid.
    `max_case_searches` bounds the case searches of one complaint, since each one is a billed
    query when cases live in BigQuery; past it the model gets an error instead of results.
    """

    def search(kind: str, query: str, k: int, tool_context: ToolContext) -> dict:
        with telemetry.tracer().start_as_current_span("retrieval.search") as span:
            span.set_attribute("triage.source", kind)
            span.set_attribute("triage.top_k", k)
            span.set_attribute("triage.backend", type(index).__name__)
            hits = index.search(embed(query), kind, k)
            span.set_attribute("triage.hits", len(hits))
        _remember(tool_context, [h.doc.id for h in hits])
        return {"results": [_view(h) for h in hits]}

    def classify_complaint(tool_context: ToolContext) -> dict:
        """Classify the complaint being answered into a problem label and a product label.

        Returns the labels, a confidence from 0 to 1 and a one-sentence reason.
        """
        if classify is not None:
            return classify(tool_context.state["complaint"])
        entry = runner.answer(model, tool_context.state["complaint"])
        answer = P.parse_answer(entry.raw, runner.problems, runner.prods)
        if answer is None:
            return {"error": "the classifier returned no valid answer"}
        return {
            "problem": answer.problem,
            "product": answer.product,
            "confidence": answer.confidence,
            "reason": answer.reason,
        }

    def search_cases(query: str, tool_context: ToolContext) -> dict:
        """Find past complaints similar to a description and how the company answered each.

        Args:
            query: a short description of the problem, in English or Spanish.
        """
        done = tool_context.state.get("case_searches", 0)
        if max_case_searches is not None and done >= max_case_searches:
            return {
                "error": f"only {max_case_searches} case searches are allowed per complaint; "
                "answer with the cases already found"
            }
        tool_context.state["case_searches"] = done + 1
        return search(C.CASE, query, 4, tool_context)

    def lookup_regulation(query: str, tool_context: ToolContext) -> dict:
        """Find paragraphs of Regulation E, 12 CFR part 1005, about a topic.

        Args:
            query: the topic, for example "error resolution time limits" or "unauthorized transfer".
        """
        return search(C.REG_E, query, 3, tool_context)

    def lookup_policy(query: str, tool_context: ToolContext) -> dict:
        """Find sections of the PayCo support policy about a topic.

        Args:
            query: the topic, for example "provisional credit" or "account hold".
        """
        return search(C.POLICY, query, 3, tool_context)

    return [
        _recoverable(f)
        for f in (classify_complaint, search_cases, lookup_regulation, lookup_policy)
    ]
