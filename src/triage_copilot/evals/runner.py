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
from triage_copilot.evals.neighbors import Neighbors, text_key
from triage_copilot.evals.providers import (
    Provider,
    TruncatedAnswer,
    output_cap,
    worst_case_cost,
)
from triage_copilot.evals.sets import Item

MAX_CONSECUTIVE_FAILURES = 25


def _span_purpose(task: str) -> str:
    """`triage` for the triage prompt, else the task's name: a verifier call is not a triage."""
    return "triage" if task == P.PROMPT_VERSION else task.rsplit("_v", 1)[0]


@dataclass
class Runner:
    cache: Cache
    budget: Budget
    provider: Provider | None  # None means offline: a cache miss is an error
    problems: list[str]
    prods: list[str]
    workers: int = 8
    neighbors: Neighbors | None = None  # what triage_v2 shows beside each complaint
    calls: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def _prompt_id(self, task: str, protocol: str = FREE_TEXT) -> str:
        # Free text keeps its original id so earlier cache entries still replay; a schema run is
        # a different request and must not hit them.
        suffix = "" if protocol == FREE_TEXT else f":{protocol}"
        # A different neighbour list is a different prompt, so its fingerprint is in the id.
        shown = ""
        if task == P.PROMPT_V2:
            if P.label_guide_hash() != P.LABEL_GUIDE_V2_SHA:
                raise ValueError(
                    "the label guide in docs/gold-review.md changed since triage_v2 was run: "
                    "rerun triage_v2, then update LABEL_GUIDE_V2_SHA in evals/prompt.py"
                )
            shown = f":{self.neighbors.fingerprint}" if self.neighbors else ""
        return f"{task}:{P.template_hash(P.template(task))}{shown}{suffix}"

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
        if task == P.PROMPT_V2 and self.neighbors is None:
            raise ValueError("triage_v2 needs the neighbour lists of data/neighbors_v2.json")
        shown = self.neighbors.render(text) if task == P.PROMPT_V2 else ""
        rendered = P.render(text, self.problems, self.prods, P.template(task), shown)
        cap = output_cap(task, text)
        worst = worst_case_cost(model, rendered, cap)
        self.budget.reserve(model.provider, worst)
        with telemetry.llm_span(model.name, _span_purpose(task)) as span:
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

    def require_neighbors(self, items: list[Item]) -> None:
        """Refuse before the first paid call, not after hundreds of them."""
        if self.neighbors is None:
            raise ValueError("triage_v2 needs the neighbour lists of data/neighbors_v2.json")
        missing = [i.id for i in items if text_key(i.text) not in self.neighbors.ids]
        if missing:
            raise ValueError(
                f"triage_v2 has no neighbour list for {len(missing)} of these complaints "
                f"(first: {missing[0]}); it covers only the train-split lookalikes of the "
                "validation sample and the bank"
            )

    def run(
        self,
        model: Model,
        items: list[Item],
        task: str = P.PROMPT_VERSION,
        protocol: str = FREE_TEXT,
    ) -> list[tuple[Item, Entry | None]]:
        """Answer every item. Provider errors leave None; a budget stop or a miss propagates."""
        if task == P.PROMPT_V2 and self.provider is not None:
            self.require_neighbors(items)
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
