"""Intent: a run goes through a cache keyed by model, prompt and text, stops at the provider's
budget, and CI can replay it offline with no key, as the project owner asked. Records are real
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

    def __init__(
        self, truth_by_text, tokens=(400, 40), latency=0.5
    ):  # tokens None: from prompt size
        self.truth = truth_by_text
        self.tokens, self.latency, self.calls, self.max_tokens = tokens, latency, 0, []
        self.finish_reason = "stop"

    def __call__(self, model, prompt, max_tokens):
        self.calls += 1
        self.max_tokens.append(max_tokens)
        label = next(v for t, v in self.truth.items() if t in prompt)
        if self.calls % 4 == 0:
            label = "Other"
        raw = json.dumps(
            {"problem": label, "product": PRODS[0], "confidence": 0.9, "reason": "scripted"}
        )
        tokens = self.tokens or (len(prompt) // 4, 40)  # about 4 characters per token
        return Completion(raw, *tokens, self.latency + self.calls / 100, self.finish_reason)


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
    assert again == first and provider.calls == 12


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
    assert provider.calls < len(many)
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
    model = REGISTRY.models["qwen3-4b-instruct-q4"]
    runner, _ = make(tmp_path, Scripted({i.text: i.label for i in items}))
    assert all(e is not None for _, e in runner.run(model, items))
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


def test_eight_workers_share_one_budget_without_errors(tmp_path, many):
    provider = Scripted({i.text: i.label for i in many}, tokens=(500, 40))
    model = REGISTRY.models["claude-haiku-5-5"]
    runner, cache = make(tmp_path, provider, workers=8)
    rows = runner.run(model, many)
    assert all(e is not None for _, e in rows)
    assert runner.calls == 40 == len(cache.entries())
    # 40 calls at 500 input and 40 output tokens, Haiku at 0.10 and 0.50 per 1M tokens.
    assert runner.budget.spent("anthropic") == pytest.approx(40 * (500 * 0.10 + 40 * 0.50) / 1e6)


def test_translation_cap_scales_with_the_complaint_and_triage_leaves_room_to_think():
    from triage_copilot.evals.providers import TRIAGE_OUTPUT_CAP, output_cap

    longest = 2837  # the longest gold candidate, in characters
    assert output_cap(P.TRANSLATE_VERSION, "x" * longest) >= longest // 2
    assert output_cap(P.TRANSLATE_VERSION, "x" * 100) < output_cap(
        P.TRANSLATE_VERSION, "x" * longest
    )
    assert output_cap(P.PROMPT_VERSION, "short") == TRIAGE_OUTPUT_CAP >= 1000


def test_cut_answer_is_billed_but_never_cached_or_scored(tmp_path, items):
    from triage_copilot.evals.providers import TruncatedAnswer, output_cap

    provider = Scripted({i.text: i.label for i in items})
    provider.finish_reason = "length"
    model = REGISTRY.models["gemini-3.1-flash-lite"]
    runner, cache = make(tmp_path, provider)
    with pytest.raises(TruncatedAnswer):
        runner.answer(model, items[0].text)
    assert (
        runner.cache.get(cache_key(model.name, runner._prompt_id(P.PROMPT_VERSION), items[0].text))
        is None
    )
    assert Budget(REGISTRY, cache).spent("gemini") > 0  # the tokens were paid for
    assert provider.max_tokens == [output_cap(P.PROMPT_VERSION, items[0].text)]
    provider.finish_reason = "stop"
    assert runner.answer(model, items[0].text).finish_reason == "stop"  # a rerun asks again


def test_run_with_failed_calls_makes_no_table_and_exits_nonzero(tmp_path, monkeypatch, capsys):
    from triage_copilot.evals import cli

    def failing(model, prompt, max_tokens):
        raise ConnectionError("provider down")

    monkeypatch.setattr(cli, "litellm_provider", failing)
    monkeypatch.setattr(C, "SUMMARY_JSON", tmp_path / "summary.json")
    monkeypatch.setattr(C, "TABLE_MD", tmp_path / "table.md")
    monkeypatch.setattr(C, "SPEND_CSV", tmp_path / "spend.csv")
    monkeypatch.setattr(C, "CACHE_DIR", tmp_path / "cache")
    rc = cli.main(
        ["run", "--models", "claude-haiku-5-5", "--sets", "gold", "--sample", "5", "--workers", "1"]
    )
    assert rc == 1 and "5 of 5 complaints unanswered" in capsys.readouterr().err
    assert not (tmp_path / "summary.json").exists() and not (tmp_path / "table.md").exists()
    assert (tmp_path / "spend.csv").exists()


def test_local_model_never_gets_the_openai_key(monkeypatch):
    import litellm

    from triage_copilot.evals.providers import LOCAL_PLACEHOLDER_KEY, litellm_provider

    seen = {}

    class Resp:
        usage = type("U", (), {"prompt_tokens": 3, "completion_tokens": 2})
        choices = [
            type("C", (), {"message": type("M", (), {"content": "{}"}), "finish_reason": "stop"})
        ]

    def fake(**kwargs):
        seen.update(kwargs)
        return Resp

    monkeypatch.setattr(litellm, "completion", fake)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-real")
    litellm_provider(REGISTRY.models["qwen3-4b-instruct-q4"], "hi", 50)
    assert seen["api_key"] == LOCAL_PLACEHOLDER_KEY and seen["api_base"].startswith("http://127.")
    seen.clear()
    litellm_provider(REGISTRY.models["claude-haiku-5-5"], "hi", 50)
    assert "api_key" not in seen


class SchemaScripted(Scripted):
    """Records the response_format each call carried; free-text calls carry none."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.formats, self.prompts = [], []

    def __call__(self, model, prompt, max_tokens, response_format=None):
        self.formats.append(response_format)
        self.prompts.append(prompt)
        return super().__call__(model, prompt, max_tokens)


def test_schema_protocol_sends_the_label_enums_with_the_same_prompt_and_its_own_cache_key(
    tmp_path, items
):
    # Intent: only the output protocol changes between the two Sonnet runs; triage_v1 stays.
    provider = SchemaScripted({i.text: i.label for i in items})
    model = REGISTRY.models["claude-sonnet-5-5"]
    runner, cache = make(tmp_path, provider)
    free = runner.answer(model, items[0].text)
    structured = runner.answer(model, items[0].text, protocol=C.JSON_SCHEMA)
    assert provider.calls == 2  # the free-text entry did not answer the schema request
    assert free.key != structured.key
    assert free.prompt_id.endswith(P.template_hash()) and structured.prompt_id.endswith(
        f"{P.template_hash()}:json_schema"
    )
    assert provider.prompts[0] == provider.prompts[1]
    assert provider.formats[0] is None
    schema = provider.formats[1]["json_schema"]["schema"]
    assert provider.formats[1]["type"] == "json_schema"
    assert schema["properties"]["problem"]["enum"] == PROBLEMS
    assert schema["properties"]["product"]["enum"] == PRODS
    assert schema["additionalProperties"] is False
    assert runner.answer(model, items[0].text, protocol=C.JSON_SCHEMA) == structured  # cached


def test_litellm_provider_asks_each_provider_for_its_own_schema_field(monkeypatch):
    # Anthropic's generally available field is output_config.format; the others take
    # response_format. LiteLLM would turn response_format into Anthropic's deprecated field.
    import litellm

    from triage_copilot.evals.providers import litellm_provider

    seen = []

    class Resp:
        usage = type("U", (), {"prompt_tokens": 3, "completion_tokens": 2})
        choices = [
            type("C", (), {"message": type("M", (), {"content": "{}"}), "finish_reason": "stop"})
        ]

    monkeypatch.setattr(litellm, "completion", lambda **kw: seen.append(kw) or Resp)
    fmt = P.response_format(PROBLEMS, PRODS)
    sonnet, luna = REGISTRY.models["claude-sonnet-5-5"], REGISTRY.models["gpt-6-luna"]
    litellm_provider(sonnet, "hi", 50)
    litellm_provider(sonnet, "hi", 50, fmt)
    litellm_provider(luna, "hi", 50, fmt)
    assert "response_format" not in seen[0] and "output_config" not in seen[0]
    assert "response_format" not in seen[1]
    assert seen[1]["output_config"] == {
        "format": {"type": "json_schema", "schema": fmt["json_schema"]["schema"]}
    }
    assert seen[2]["response_format"] == fmt and "output_config" not in seen[2]


def test_the_table_marks_each_rows_output_protocol(tmp_path, items):
    model = REGISTRY.models["claude-sonnet-5-5"]
    runner, _ = make(tmp_path, Scripted({i.text: i.label for i in items}))
    rows = runner.run(model, items)
    summary = {"models": {}, "spanish_drop": {}}
    for protocol in C.PROTOCOLS:
        s = report.summarize(model, rows, PROBLEMS, PRODS)
        summary["models"][C.row_key(model.name, protocol)] = {"gold": s}
    lines = report.table(summary).splitlines()
    assert "| claude-sonnet-5-5 | free text | gold | 12 |" in lines[2]
    assert "| claude-sonnet-5-5 | JSON schema | gold | 12 |" in lines[3]
    assert C.split_row_key("claude-sonnet-5-5@json_schema") == ("claude-sonnet-5-5", "json_schema")
    assert C.split_row_key("claude-sonnet-5-5") == ("claude-sonnet-5-5", "free_text")
