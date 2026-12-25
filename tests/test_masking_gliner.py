"""Intent: an optional local GLiNER recognizer, off unless TRIAGE_GLINER says so, filtered the way
the approved plan (part gliner-local) fixed it: a person must be capitalized and not a pronoun or
an X-only redaction, an email needs an @, an address a digit, card, phone, SSN and account at least
four digits; mapped to the seven types and run beside the rules; never in the demo."""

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


class Predictions:
    """The GLiNER interface this module calls, answering with spans a real model tags: a name, a
    pronoun and a street."""

    def predict_entities(self, text, labels, flat_ner=True, threshold=0.5, multi_label=False):
        spans = []
        for value, label, score in (
            ("Rosa Martinez", "person", 0.97),
            ("She", "person", 0.9),
            ("Oak Avenue", "address", 0.8),
            ("77 Oak Avenue", "street address", 0.8),
        ):
            start = text.find(value)
            if start >= 0 and score >= threshold:
                spans.append(
                    {"start": start, "end": start + len(value), "label": label, "score": score}
                )
        return spans


def test_gliner_runs_beside_the_rules_and_its_filter_drops_what_it_should(monkeypatch):
    monkeypatch.setattr(G, "_model", lambda: Predictions())
    masker = Masker(gliner=True)
    text = "Rosa Martinez says She lives at 77 Oak Avenue and her card is 4111 1111 1111 1111."
    masked = masker.mask(text, "en")
    # the rules' card and the model's name and street, and no placeholder for the pronoun
    assert masked.text == "[PERSON] says She lives at [ADDRESS] and her card is [CARD]."
    assert set(masked.counts) == {"PERSON", "ADDRESS", "CARD"}


def test_asked_for_but_not_installed_it_stops_instead_of_masking_with_rules_alone(monkeypatch):
    monkeypatch.setenv(G.SETTING, "1")
    monkeypatch.setattr(
        G, "_model", lambda: (_ for _ in ()).throw(G.GlinerUnavailable("not installed"))
    )
    with pytest.raises(G.GlinerUnavailable, match="not installed"):
        get_masker()


@pytest.mark.gliner
def test_the_pinned_real_weights_find_the_seven_kinds_and_run_offline(monkeypatch):
    """Needs the `gliner` dependency group and about 1.1 GB of weights in the Hugging Face cache;
    run with `uv run --group gliner pytest -m gliner`. Offline, so it also proves later runs
    need no network."""
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    G._model.cache_clear()
    masker = Masker(gliner=True)
    text = (
        "Hi, my name is Carolina Ruiz and my email is carolina.ruiz@example.org. "
        "My card 4111 1111 1111 1111 was charged. I live at 55 Maple Street, Springfield."
    )
    masked = masker.mask(text, "en")
    assert masked.text == (
        "Hi, my name is [PERSON] and my email is [EMAIL]. My card [CARD] was charged. "
        "I live at [ADDRESS]."
    )


def test_masked_characters_count_overlapping_spans_once():
    from triage_copilot.privacy.gliner_eval import _union_chars

    spans = [("PERSON", 0, 10), ("ADDRESS", 5, 12), ("CARD", 20, 25)]
    assert _union_chars(spans) == 12 + 5


def test_the_published_row_equals_the_saved_measurement():
    from triage_copilot.evals import config as C
    from triage_copilot.privacy import evaluate, gliner_eval

    doc = C.TECH_REF.read_text(encoding="utf-8")
    assert gliner_eval.with_block(doc, gliner_eval.load(), evaluate.load()) == doc
