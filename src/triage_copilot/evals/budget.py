"""Per-provider spend brake. Spend is read from the cache it is given, so a restart forgets only
the calls that cache did not keep on disk."""

from __future__ import annotations

import csv
import threading
from pathlib import Path

from triage_copilot.evals.cache import Cache
from triage_copilot.evals.config import Registry


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    """Running spend per provider, seeded once from the cache and updated as calls settle."""

    def __init__(self, registry: Registry, cache: Cache):
        self.registry = registry
        self._lock = threading.Lock()
        self._reserved: dict[str, float] = {}
        self._spent: dict[str, float] = {}
        for e in cache.entries():
            if e.model in registry.models:
                provider = registry.models[e.model].provider
                self._spent[provider] = self._spent.get(provider, 0.0) + e.cost_usd

    def spent(self, provider: str) -> float:
        with self._lock:
            return self._spent.get(provider, 0.0)

    def reserve(self, provider: str, worst_case_usd: float) -> None:
        """Hold `worst_case_usd` for a call about to be made; raise if that would pass the cap."""
        cap = self.registry.budgets_usd.get(provider, 0.0)
        with self._lock:
            held = self._reserved.get(provider, 0.0)
            if self._spent.get(provider, 0.0) + held + worst_case_usd > cap:
                raise BudgetExceeded(f"{provider}: cap US${cap:.2f} would be exceeded")
            self._reserved[provider] = held + worst_case_usd

    def settle(self, provider: str, worst_case_usd: float, actual_usd: float = 0.0) -> None:
        """Release a reservation and add what the call really cost (0 when it failed)."""
        with self._lock:
            self._reserved[provider] = self._reserved.get(provider, 0.0) - worst_case_usd
            self._spent[provider] = self._spent.get(provider, 0.0) + actual_usd


def write_spend_csv(registry: Registry, cache: Cache, path: Path) -> None:
    """Rewrite results/spend.csv from the cache: one row per model, then one per provider."""
    rows = []
    for name, m in registry.models.items():
        es = cache.entries(name)
        rows.append(
            {
                "provider": m.provider,
                "model": name,
                "calls": len(es),
                "input_tokens": sum(e.input_tokens for e in es),
                "output_tokens": sum(e.output_tokens for e in es),
                "spent_usd": f"{sum(e.cost_usd for e in es):.6f}",
                "cap_usd": "",
                "price_as_of": m.as_of,
            }
        )
    for provider, cap in registry.budgets_usd.items():
        total = sum(
            e.cost_usd
            for e in cache.entries()
            if e.model in registry.models and registry.models[e.model].provider == provider
        )
        rows.append(
            {
                "provider": provider,
                "model": "TOTAL",
                "calls": "",
                "input_tokens": "",
                "output_tokens": "",
                "spent_usd": f"{total:.6f}",
                "cap_usd": f"{cap:.2f}",
                "price_as_of": "",
            }
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
