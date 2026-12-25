"""Intent: an optional local GLiNER recognizer, off unless TRIAGE_GLINER says so, filtered the way
the approved plan (part gliner-local) fixed it: a person must be capitalized and not a pronoun or
an X-only redaction, an email needs an @, an address a digit, card, phone, SSN and account at least
four digits; mapped to the seven types and run beside the rules; never in the demo."""

import json
import os
import subprocess
import sys

import pytest

from triage_copilot.privacy import gliner as G
from triage_copilot.privacy.entities import ENTITIES
from triage_copilot.privacy.mask import Masker, get_masker


@pytest.mark.parametrize(
    ("entity", "span", "kept"),
    [
        ("PERSON", "Carolina Ruiz", True),
        ("PERSON", "Müller-Lopez", True),
        ("PERSON", "carolina", False),
        ("PERSON", "My", False),
        ("PERSON", "she", False),
        ("PERSON", "She", False),
        ("PERSON", "Yo", False),
        ("PERSON", "XXXX", False),
        ("PERSON", "John XXXX", False),
        ("EMAIL", "ana.perez@example.org", True),
        ("EMAIL", "ana dot perez", False),
        ("ADDRESS", "55 Maple Street", True),
        ("ADDRESS", "Maple Street", False),
        ("ADDRESS", "XX/XX/XXXX", False),
        ("CARD", "4111 1111 1111 1111", True),
        ("CARD", "card", False),
        ("PHONE", "(415) 555-0123", True),
        ("PHONE", "123", False),
        ("SSN", "123-45-6789", True),
        ("SSN", "social", False),
        ("ACCOUNT", "GB82 WEST 1234 5698 7654 32", True),
        ("ACCOUNT", "my account", False),
    ],
)
def test_the_filter_keeps_what_the_plan_keeps(entity, span, kept):
    assert G.keep(entity, span) is kept


def test_a_known_non_name_is_not_a_person():
    assert not G.keep("PERSON", "Venmo", frozenset({"venmo"}))


def test_the_labels_cover_exactly_the_seven_types():
    assert set(G.LABELS.values()) == set(ENTITIES)


@pytest.mark.parametrize("value", ["1", "true", "YES", " on "])
def test_an_explicit_yes_turns_it_on(value):
    assert G.enabled({G.SETTING: value}) is True


@pytest.mark.parametrize("environ", [{}, {G.SETTING: ""}, {G.SETTING: "0"}, {G.SETTING: "off"}])
def test_nothing_or_a_no_leaves_it_off(environ):
    assert G.enabled(environ) is False


def test_an_unknown_value_is_an_error_not_a_silent_no():
    with pytest.raises(G.GlinerUnavailable, match="enable"):
        G.enabled({G.SETTING: "enable"})


def recognizers(masker):
    return {r.name for r in masker.analyzer.registry.recognizers}


def test_the_default_masker_has_no_gliner_and_loads_no_weights(monkeypatch):
    monkeypatch.delenv(G.SETTING, raising=False)
    G._model.cache_clear()
    masker = get_masker()
    masker.mask("My name is Carolina Ruiz and my phone is 415 555 0123.", "en")
    assert masker.gliner is False
    assert not {n for n in recognizers(masker) if n.startswith("gliner")}
    assert G._model.cache_info().currsize == 0


MASKED = "Wire ref [ACCOUNT] went to [PERSON], She said; order ref 12 is unrelated."


class Predictions:
    """The GLiNER interface this module calls. It tags what the rules do not know (a transfer
    reference as a bank account, a nickname as a person) and what the filter must drop (a
    pronoun, a two-digit number as an account)."""

    TEXT = "Wire ref ZK 4471 9920 went to Quillon, She said; order ref 12 is unrelated."
    TAGS = (
        ("ZK 4471 9920", "bank account number"),
        ("Quillon", "person"),
        ("She", "person"),
        ("12", "bank account number"),
    )

    def __init__(self):
        self.seen = []

    def predict_entities(self, text, labels, flat_ner=True, threshold=0.5, multi_label=False):
        self.seen.append(text)
        return [
            {"start": text.find(v), "end": text.find(v) + len(v), "label": label, "score": 0.9}
            for v, label in self.TAGS
            if v in text
        ]


def test_gliner_adds_what_the_rules_miss_and_its_filter_drops_the_rest(monkeypatch):
    stand_in = Predictions()
    monkeypatch.setattr(G, "_model", lambda: stand_in)
    rules_only = Masker().mask(Predictions.TEXT, "en")
    masked = Masker(gliner=True).mask(Predictions.TEXT, "en")
    assert "[ACCOUNT]" not in rules_only.text and "Quillon" in rules_only.text
    assert (
        masked.text == "Wire ref [ACCOUNT] went to [PERSON], She said; order ref 12 is unrelated."
    )


def test_a_text_is_cut_so_the_model_never_gets_more_than_its_word_limit(monkeypatch):
    stand_in = Predictions()
    monkeypatch.setattr(G, "_model", lambda: stand_in)
    filler = "the card was charged twice again, " * 150  # 900 words, 1,050 symbols' worth
    text = filler + Predictions.TEXT
    masked = Masker(gliner=True).mask(text, "en")
    assert all(len(G._WORD.findall(piece)) <= 384 for piece in stand_in.seen)
    assert len(stand_in.seen) > 3
    assert masked.text.endswith(
        "Wire ref [ACCOUNT] went to [PERSON], She said; order ref 12 is unrelated."
    )


def test_chunks_cover_the_text_without_gaps_or_cutting_a_word():
    text = " ".join(f"w{i}" for i in range(1000))
    cuts = G.chunks(text)
    assert cuts[0][0] == 0 and cuts[-1][1] == len(text)
    assert all(a2 == b1 for (_, b1), (a2, _) in zip(cuts, cuts[1:], strict=False))
    assert all(text[a:b].split()[0].startswith("w") for a, b in cuts)
    assert len(cuts) == 4


def test_the_setting_never_changes_the_default_masker(monkeypatch):
    """The published tables and the demo come from get_masker(); only the server asks for GLiNER."""
    monkeypatch.setenv(G.SETTING, "1")
    assert get_masker().gliner is False


def test_a_failed_download_or_load_is_a_plain_error_not_a_raw_exception(monkeypatch):
    def refused():
        raise OSError("no route to host")

    pytest.importorskip("gliner")
    monkeypatch.setattr(G, "_pinned_folder", refused)
    G._model.cache_clear()
    with pytest.raises(G.GlinerUnavailable, match="OSError: no route to host"):
        Masker(gliner=True)


def test_asked_for_but_not_installed_it_stops_instead_of_masking_with_rules_alone(monkeypatch):
    monkeypatch.setitem(sys.modules, "gliner", None)  # `import gliner` raises ImportError
    G._model.cache_clear()
    with pytest.raises(G.GlinerUnavailable, match="uv sync --group gliner"):
        Masker(gliner=True)


OFFLINE = """
import json, socket, sys
def refuse(*a, **k):
    raise OSError("network is cut off")
socket.socket.connect = refuse
socket.create_connection = refuse
from triage_copilot.privacy import gliner as G
from triage_copilot.privacy.entities import ENTITIES
model = G._model()
rec = G.recognizer("en")
text = sys.argv[1]
results = rec.analyze(text, list(ENTITIES))
found = sorted({(r.entity_type, text[r.start:r.end]) for r in results})
tokenizer = model.data_processor.transformer_tokenizer.name_or_path
print(json.dumps({"found": found, "tokenizer": tokenizer}))
"""


@pytest.mark.gliner
def test_the_pinned_weights_load_offline_with_the_pinned_tokenizer_and_tag_four_kinds(tmp_path):
    """Needs the `gliner` group and the weights in the Hugging Face cache (a first online run
    fills it): `uv run --group gliner pytest -m gliner`. A fresh process with the Hub's offline
    switch set before it imports, and with sockets refused, so nothing can be fetched."""
    text = (
        "Hi, my name is Carolina Ruiz and my email is carolina.ruiz@example.org. "
        "My card 4111 1111 1111 1111 was charged. I live at 55 Maple Street, Springfield."
    )
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    run = subprocess.run(
        [sys.executable, "-I", "-c", OFFLINE, text],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(run.stdout.strip().splitlines()[-1])
    kinds = {kind for kind, _ in out["found"]}
    assert {"PERSON", "EMAIL", "CARD", "ADDRESS"} <= kinds
    assert G.TOKENIZER_REVISION in out["tokenizer"]


def test_masked_characters_count_overlapping_spans_once():
    from triage_copilot.privacy.gliner_eval import _union_chars

    spans = [("PERSON", 0, 10), ("ADDRESS", 5, 12), ("CARD", 20, 25)]
    assert _union_chars(spans) == 12 + 5


def test_the_published_row_equals_the_saved_measurement():
    from triage_copilot.evals import config as C
    from triage_copilot.privacy import evaluate, gliner_eval

    doc = C.TECH_REF.read_text(encoding="utf-8")
    assert gliner_eval.with_block(doc, gliner_eval.load(), evaluate.load()) == doc
