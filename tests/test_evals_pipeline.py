"""Intent: a run goes through a cache keyed by model, prompt and text, stops at the provider's
budget, and CI can replay it offline with no key (captain's SCR-168 words). Records are real
complaints from the committed bank; the provider is scripted so no key or money is used."""

import json
from dataclasses import replace

import pytest

from triage_copilot.evals import config as C
from triage_copilot.evals import prompt as P
from triage_copilot.evals import report
from triage_copilot.evals.budget import Budget, BudgetExceeded, write_spend_csv
from triage_copilot.evals.cache import Cache, CacheMiss, cache_key
from triage_copilot.evals.providers import Completion
from triage_copilot.evals.runner import Runner
from triage_copilot.evals.sets import load_set, sample

REGISTRY = C.load_registry()
PROBLEMS, PRODS = C.labels(), P.products()
# Same provider as Sonnet at 1,000 times its price, so a few real-sized prompts reach the cap.
EXPENSIVE = replace(REGISTRY.models["claude-sonnet-5-5"], input_per_mtok=2000.0)


class Scripted:
    """Answers with the CFPB label for every complaint, except it misses every 4th one."""

    def __init__(self, truth_by_text, tokens=(400, 40), latency=0.5):
        self.truth = truth_by_text
        self.tokens, self.latency, self.calls = tokens, latency, 0  # tokens None: from prompt size

    def __call__(self, model, prompt):
        self.calls += 1
        label = next(v for t, v in self.truth.items() if t in prompt)
        if self.calls % 4 == 0:
            label = "Other"
        raw = json.dumps(
            {"problem": label, "product": PRODS[0], "confidence": 0.9, "reason": "scripted"}
        )
        tokens = self.tokens or (len(prompt) // 4, 40)  # about 4 characters per token
        return Completion(raw, *tokens, self.latency + self.calls / 100)


@pytest.fixture
def items():
    return sample(load_set("bank"), 12)


@pytest.fixture
def many():
    return sample(load_set("bank"), 40)


def make(tmp_path, provider, workers=1):
    cache = Cache(tmp_path / "cache")
    runner = Runner(cache, Budget(REGISTRY, cache), provider, PROBLEMS, PRODS, workers=workers)
    return runner, cache


def test_cache_key_depends_on_model_prompt_and_text():
    base = cache_key("m", "p", "t")
    assert (
        len({base, cache_key("m2", "p", "t"), cache_key("m", "p2", "t"), cache_key("m", "p", "t2")})
        == 4
    )


def test_second_run_is_served_from_cache_and_offline_replay_matches(tmp_path, items):
    provider = Scripted({i.text: i.label for i in items})
    model = REGISTRY.models["claude-haiku-5-5"]
    runner, cache = make(tmp_path, provider)
    first = report.summarize(model, runner.run(model, items), PROBLEMS, PRODS)
    assert provider.calls == 12

    offline, _ = make(tmp_path, None)  # fresh Cache object reads the files on disk
    again = report.summarize(model, offline.run(model, items), PROBLEMS, PRODS)
    assert again == first and provider.calls == 12 and offline.calls == 0


def test_offline_miss_for_a_changed_text_fails(tmp_path, items):
    provider = Scripted({i.text: i.label for i in items})
    model = REGISTRY.models["claude-haiku-5-5"]
    runner, _ = make(tmp_path, provider)
    runner.run(model, items)
    offline, _ = make(tmp_path, None)
    with pytest.raises(CacheMiss):
        offline.answer(model, items[0].text + " edited")


def test_summary_cost_latency_and_validity_from_recorded_tokens(tmp_path, items):
    provider = Scripted({i.text: i.label for i in items}, tokens=(1000, 100))
    model = REGISTRY.models["gemini-4-hydrogen"]  # 1.50 in, 7.50 out per 1M tokens
    runner, _ = make(tmp_path, provider)
    s = report.summarize(model, runner.run(model, items), PROBLEMS, PRODS)
    assert s["cost_per_1000_usd"] == pytest.approx((1000 * 1.5 + 100 * 7.5) / 1e6 * 1000)
    assert s["valid_json"] == 1.0
    assert s["latency_p50_s"] == pytest.approx(0.5 + 6 / 100)
    assert s["latency_p95_s"] == pytest.approx(0.5 + 12 / 100)


def test_budget_stops_calls_before_the_cap_and_spend_csv_shows_it(tmp_path, many):
    provider = Scripted({i.text: i.label for i in many}, tokens=None)
    model = EXPENSIVE  # about US$2 per call: the US$11 cap allows 5 or 6 calls
    runner, cache = make(tmp_path, provider)
    cap = REGISTRY.budgets_usd["anthropic"]
    with pytest.raises(BudgetExceeded):
        runner.run(model, many)
    spent = Budget(REGISTRY, cache).spent("anthropic")
    assert 0 < spent <= cap
    assert provider.calls < len(many) * 5
    write_spend_csv(REGISTRY, cache, tmp_path / "spend.csv")
    rows = (tmp_path / "spend.csv").read_text().splitlines()
    total = next(r for r in rows if r.startswith("anthropic,TOTAL"))
    assert f"{spent:.6f}" in total and f"{cap:.2f}" in total


def test_budget_survives_a_restart(tmp_path, many):
    provider = Scripted({i.text: i.label for i in many}, tokens=None)
    model = EXPENSIVE
    runner, cache = make(tmp_path, provider)
    with pytest.raises(BudgetExceeded):
        runner.run(model, many)
    restarted = Budget(REGISTRY, Cache(tmp_path / "cache"))
    assert restarted.spent("anthropic") == pytest.approx(Budget(REGISTRY, cache).spent("anthropic"))
    with pytest.raises(BudgetExceeded):
        restarted.reserve("anthropic", 5.0)


def test_local_provider_has_no_budget(tmp_path, items):
    model = REGISTRY.models["local-open"]
    runner, _ = make(tmp_path, Scripted({i.text: i.label for i in items}))
    assert [e for _, e in runner.run(model, items)]
    assert REGISTRY.budgets_usd["local"] == 0.0 and model.cost(10**6, 10**6) == 0.0


def test_readme_table_replaces_only_the_marked_block():
    readme = "intro\n<!-- evals:start -->\nold\n<!-- evals:end -->\noutro\n"
    out = report.with_table(readme, "| new |\n")
    assert out == "intro\n<!-- evals:start -->\n| new |\n<!-- evals:end -->\noutro\n"


def test_offline_check_fails_when_the_summary_names_answers_the_cache_lacks(
    tmp_path, monkeypatch, capsys
):
    from triage_copilot.evals import cli

    summary = {"models": {"claude-haiku-5-5": {"bank": {"sample": 5}}}, "spanish_drop": {}}
    path = tmp_path / "summary.json"
    path.write_text(json.dumps(summary))
    monkeypatch.setattr(C, "SUMMARY_JSON", path)
    monkeypatch.setattr(C, "CACHE_DIR", tmp_path / "empty-cache")
    assert cli.main(["run", "--offline", "--check"]) == 1
    assert "no cached answer" in capsys.readouterr().err
