"""Intent (the captain's words, part clasificador): prompt triage_v2 is the label guide of
docs/gold-review.md plus the 8 nearest training complaints with their labels, asked through the
JSON-schema output, with results kept beside triage_v1's. Complaints are real ones from the
committed bank; the provider is scripted so no key or money is used."""

import json

import pytest

from triage_copilot.evals import config as C
from triage_copilot.evals import neighbors as N
from triage_copilot.evals import prompt as P
from triage_copilot.evals import report
from triage_copilot.evals.budget import Budget
from triage_copilot.evals.cache import Cache
from triage_copilot.evals.providers import Completion
from triage_copilot.evals.runner import Runner
from triage_copilot.evals.sets import load_set

REGISTRY = C.load_registry()
PROBLEMS, PRODS = C.labels(), P.products()
HAIKU = REGISTRY.models["claude-haiku-5-5"]


@pytest.fixture(scope="module")
def bank():
    return load_set("bank")


def lists(bank, query):
    """Eight real bank complaints stand in for the train split; ids and labels are theirs."""
    train = {i.id: {"narrative": i.text, "label": i.label} for i in bank[100:130]}
    ids = list(train)[:8]
    return N.Neighbors({N.text_key(query.text): ids}, "fp0", lambda: train), train, ids


def test_the_label_guide_is_the_table_of_the_gold_review_page():
    guide = P.label_guide().splitlines()
    assert len(guide) == 7
    assert guide[0].startswith("- Fraud or scam: the consumer was tricked into paying")
    assert guide[-1].startswith("- Other: one of the rare issues folded together")


def test_the_prompt_lists_the_guide_and_eight_labelled_neighbours_before_the_complaint(bank):
    query = bank[0]
    shown, train, ids = lists(bank, query)
    text = P.render(query.text, PROBLEMS, PRODS, P.template(P.PROMPT_V2), shown.render(query.text))
    for label in PROBLEMS:
        assert f"- {label}" in text
    assert text.count('Label "') == 8
    for tid in ids:
        assert f'Label "{train[tid]["label"]}"' in text
    assert text.index("Similar complaints") < text.index(query.text) == text.rindex(query.text)


def test_a_placeholder_written_inside_a_complaint_or_neighbour_is_left_alone():
    out = P.render(
        "pay {neighbors} now", ["A"], ["B"], "{neighbors}\n{complaint}", "see {complaint}"
    )
    assert out == "see {complaint}\npay {neighbors} now"


def test_a_neighbour_is_cut_to_its_snippet_length():
    long = "word " * 400
    assert len(N.snippet(long)) <= N.SNIPPET_CHARS + 4 and N.snippet(long).endswith("...")
    assert N.snippet("short  text\nhere") == "short text here"


class Scripted:
    def __init__(self):
        self.prompts = []

    def __call__(self, model, prompt, max_tokens, response_format=None):
        self.prompts.append(prompt)
        raw = {"problem": "Other", "product": PRODS[0], "confidence": 0.5, "reason": "x"}
        return Completion(json.dumps(raw), 3000, 40, 0.5, "stop")


def test_a_cached_v2_answer_replays_without_the_train_split_and_a_new_list_asks_again(
    tmp_path, bank
):
    query = bank[0]
    shown, _, ids = lists(bank, query)
    cache = Cache(tmp_path / "cache")
    provider = Scripted()
    online = Runner(cache, Budget(REGISTRY, cache), provider, PROBLEMS, PRODS, 1, shown)
    first = online.answer(HAIKU, query.text, P.PROMPT_V2, C.JSON_SCHEMA)
    assert first.prompt_id.startswith("triage_v2:") and ":fp0:json_schema" in first.prompt_id

    # CI has no train split: the same fingerprint finds the entry without reading any train text.
    replay = N.Neighbors(shown.ids, "fp0", None)
    offline = Runner(cache, Budget(REGISTRY, cache), None, PROBLEMS, PRODS, 1, replay)
    assert offline.answer(HAIKU, query.text, P.PROMPT_V2, C.JSON_SCHEMA) == first

    # Another neighbour list is another prompt: the old answer must not be replayed for it.
    changed = N.Neighbors({N.text_key(query.text): ids[::-1]}, "fp1", shown.train)
    again = Runner(cache, Budget(REGISTRY, cache), provider, PROBLEMS, PRODS, 1, changed)
    again.answer(HAIKU, query.text, P.PROMPT_V2, C.JSON_SCHEMA)
    assert len(provider.prompts) == 2 and provider.prompts[0] != provider.prompts[1]


def test_v2_without_neighbour_lists_is_refused_instead_of_sent_without_them(tmp_path, bank):
    cache = Cache(tmp_path / "cache")
    runner = Runner(cache, Budget(REGISTRY, cache), Scripted(), PROBLEMS, PRODS, 1)
    with pytest.raises(ValueError, match="neighbour"):
        runner.answer(HAIKU, bank[0].text, P.PROMPT_V2, C.JSON_SCHEMA)


def test_summary_rows_keep_triage_v1_keys_and_mark_v2_in_the_output_column():
    assert C.row_key("claude-haiku-5-5", C.FREE_TEXT) == "claude-haiku-5-5"
    assert C.row_key("claude-haiku-5-5", C.JSON_SCHEMA, C.PROMPT_V2) == (
        "claude-haiku-5-5@json_schema#triage_v2"
    )
    key = "gpt-6-luna@json_schema#triage_v2"
    assert C.split_row(key) == ("gpt-6-luna", C.JSON_SCHEMA, C.PROMPT_V2)
    assert report.output_label(key) == "JSON schema, triage_v2"
    assert report.output_label("claude-sonnet-5-5@json_schema") == "JSON schema"
