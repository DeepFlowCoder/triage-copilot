"""Run models over sets through the cache and the budget brake."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace

from triage_copilot import telemetry
from triage_copilot.evals import prompt as P
from triage_copilot.evals.budget import Budget, BudgetExceeded
from triage_copilot.evals.cache import Cache, CacheMiss, Entry, cache_key
from triage_copilot.evals.config import FREE_TEXT, JSON_SCHEMA, Model
from triage_copilot.evals.providers import (
    Provider,
    TruncatedAnswer,
    output_cap,
    worst_case_cost,
)
from triage_copilot.evals.sets import Item

MAX_CONSECUTIVE_FAILURES = 25


@dataclass
class Runner:
    cache: Cache
    budget: Budget
    provider: Provider | None  # None means offline: a cache miss is an error
    problems: list[str]
    prods: list[str]
    workers: int = 8
    calls: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def _prompt_id(self, task: str, protocol: str = FREE_TEXT) -> str:
        # Free text keeps its original id so earlier cache entries still replay; a schema run is
        # a different request and must not hit them.
        suffix = "" if protocol == FREE_TEXT else f":{protocol}"
        return f"{task}:{P.template_hash(P.template(task))}{suffix}"

    def answer(
        self, model: Model, text: str, task: str = P.PROMPT_VERSION, protocol: str = FREE_TEXT
    ) -> Entry:
        prompt_id = self._prompt_id(task, protocol)
        key = cache_key(model.name, prompt_id, text)
        hit = self.cache.get(key)
        if hit:
            return hit
        if self.provider is None:
            raise CacheMiss(f"{model.name}: no cached answer for key {key[:12]}")
        rendered = P.render(text, self.problems, self.prods, P.template(task))
        cap = output_cap(task, text)
        worst = worst_case_cost(model, rendered, cap)
        self.budget.reserve(model.provider, worst)
        with telemetry.llm_span(model.name, "triage") as span:
            try:
                if protocol == JSON_SCHEMA:
                    done = self.provider(
                        model, rendered, cap, P.response_format(self.problems, self.prods)
                    )
                else:
                    done = self.provider(model, rendered, cap)
            except BaseException:
                self.budget.settle(model.provider, worst)
                raise
            cost = round(model.cost(done.input_tokens, done.output_tokens), 8)
            telemetry.record_usage(
                span, done.input_tokens, done.output_tokens, cost, done.latency_s
            )
        self.budget.settle(model.provider, worst, cost)
        entry = Entry(
            key=key,
            model=model.name,
            prompt_id=prompt_id,
            raw=done.text,
            input_tokens=done.input_tokens,
            output_tokens=done.output_tokens,
            latency_s=round(done.latency_s, 4),
            cost_usd=cost,
            finish_reason=done.finish_reason,
        )
        truncated = done.finish_reason in ("length", "max_tokens")
        if truncated:
            # Billed but unusable: keep the cost in the ledger under a key no lookup hits, so a
            # rerun asks again instead of replaying a cut answer.
            entry = replace(entry, key=f"{key}!truncated-{time.time_ns()}")
        self.cache.put(entry)
        if truncated:
            raise TruncatedAnswer(f"{model.name} stopped at the {cap}-token output cap")
        with self._lock:
            self.calls += 1
        return entry

    def run(
        self,
        model: Model,
        items: list[Item],
        task: str = P.PROMPT_VERSION,
        protocol: str = FREE_TEXT,
    ) -> list[tuple[Item, Entry | None]]:
        """Answer every item. Provider errors leave None; a budget stop or a miss propagates."""
        failures = 0

        def one(item: Item):
            nonlocal failures
            try:
                result = self.answer(model, item.text, task, protocol)
                with self._lock:
                    failures = 0
                return item, result
            except (BudgetExceeded, CacheMiss):
                raise
            except Exception:
                with self._lock:
                    failures += 1
                    too_many = failures >= MAX_CONSECUTIVE_FAILURES
                if too_many:
                    raise
                return item, None

        with ThreadPoolExecutor(self.workers) as pool:
            return list(pool.map(one, items))
