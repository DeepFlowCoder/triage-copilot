"""Run models over sets through the cache and the budget brake."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from triage_copilot.evals import prompt as P
from triage_copilot.evals.budget import Budget, BudgetExceeded
from triage_copilot.evals.cache import Cache, CacheMiss, Entry, cache_key
from triage_copilot.evals.config import Model
from triage_copilot.evals.providers import Provider, worst_case_cost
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

    def _prompt_id(self, task: str) -> str:
        return f"{task}:{P.template_hash(P.template(task))}"

    def answer(self, model: Model, text: str, task: str = P.PROMPT_VERSION) -> Entry:
        prompt_id = self._prompt_id(task)
        key = cache_key(model.name, prompt_id, text)
        hit = self.cache.get(key)
        if hit:
            return hit
        if self.provider is None:
            raise CacheMiss(f"{model.name}: no cached answer for key {key[:12]}")
        rendered = P.render(text, self.problems, self.prods, P.template(task))
        worst = worst_case_cost(model, rendered)
        self.budget.reserve(model.provider, worst)
        try:
            done = self.provider(model, rendered)
        finally:
            self.budget.release(model.provider, worst)
        entry = Entry(
            key=key,
            model=model.name,
            prompt_id=prompt_id,
            raw=done.text,
            input_tokens=done.input_tokens,
            output_tokens=done.output_tokens,
            latency_s=round(done.latency_s, 4),
            cost_usd=round(model.cost(done.input_tokens, done.output_tokens), 8),
        )
        self.cache.put(entry)
        self.calls += 1
        return entry

    def run(
        self, model: Model, items: list[Item], task: str = P.PROMPT_VERSION
    ) -> list[tuple[Item, Entry | None]]:
        """Answer every item. Provider errors leave None; a budget stop or a miss propagates."""
        failures = 0

        def one(item: Item):
            nonlocal failures
            try:
                result = self.answer(model, item.text, task)
                failures = 0
                return item, result
            except (BudgetExceeded, CacheMiss):
                raise
            except Exception:
                failures += 1
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    raise
                return item, None

        with ThreadPoolExecutor(self.workers) as pool:
            return list(pool.map(one, items))
