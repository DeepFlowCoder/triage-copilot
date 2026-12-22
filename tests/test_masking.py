"""Intent: personal data in a pasted complaint is masked before any model sees it, never less
than the repository's own PII check finds (task goal, part datos-sensibles of the plan)."""

import random

import pytest

from triage_copilot.data.pii import find_pii
from triage_copilot.privacy import synthetic
from triage_copilot.privacy.mask import detect_language, get_masker


@pytest.fixture(scope="module")
def masker():
    return get_masker()


@pytest.mark.parametrize(
    ("text", "placeholder"),
    [
        ("They charged my card 4111 1111 1111 1111 twice.", "[CARD]"),
        ("Card 4111-1111-1111-1111 was used.", "[CARD]"),
        ("Write to jane.doe@example.com about it.", "[EMAIL]"),
        ("Call me at (415) 555-0132 please.", "[PHONE]"),
        ("SSN 123-45-6789 was on the form.", "[SSN]"),
        ("Mi cuenta es 012345678901234567 y sigue congelada.", "[ACCOUNT]"),
        ("Vivo en Calle Morelos 123 y nadie responde.", "[ADDRESS]"),
        ("I live at 221 Baker Street and nobody answers.", "[ADDRESS]"),
        ("My name is John Smith and nobody answers.", "[PERSON]"),
        ("Me llamo María Hernández López y nadie responde.", "[PERSON]"),
    ],
)
def test_each_kind_becomes_its_placeholder(masker, text, placeholder):
    out = masker.mask(text)
    assert placeholder in out.text and find_pii(out.text) == []


def test_everything_the_old_check_refuses_is_masked_not_left_behind(masker):
    """The floor: the same texts tests/test_pii.py says find_pii detects leave nothing to find."""
    texts = [
        "They charged my card 4111 1111 1111 1111 twice.",
        "Write to jane.doe@example.com about it.",
        "My number is 415-555-0132.",
        "SSN 123-45-6789 was on the form.",
    ]
    assert all(find_pii(t) for t in texts)
    assert [find_pii(masker.mask(t).text) for t in texts] == [[]] * 4


@pytest.mark.parametrize(
    "text",
    [
        "I sent $1,234.56 on 01/02/2026 and the card ending XXXX 1234 was charged.",
        "Reference 4111111111111112 is not a valid card number.",
        "XXXX XXXX took my money and Cash App never answered me.",
    ],
)
def test_amounts_dates_redactions_and_companies_are_left_alone(masker, text):
    assert masker.mask(text).text == text


def test_language_detection_picks_the_complaints_language():
    assert detect_language("The company froze my wallet and nobody answers.") == "en"
    assert detect_language("La empresa congeló mi cuenta y nadie me responde.") == "es"


def test_masked_text_reports_what_it_replaced(masker):
    out = masker.mask("Email a@example.com or b@example.com, SSN 123-45-6789.")
    assert out.counts == {"EMAIL": 2, "SSN": 1}


@pytest.mark.parametrize("language", ["en", "es"])
def test_injected_values_sit_at_their_recorded_span_and_follow_the_seed(language):
    narrative = "First sentence here. Second sentence there. Third one ends."
    text, spans = synthetic.inject(narrative, language, random.Random("7:a"))
    assert all(text[s.start : s.end] == s.value for s in spans) and len(spans) == 3
    assert synthetic.inject(narrative, language, random.Random("7:a")) == (text, spans)
    assert synthetic.inject(narrative, language, random.Random("7:b")) != (text, spans)


def test_a_generated_card_passes_the_luhn_check():
    from triage_copilot.data.pii import luhn_valid

    rng = random.Random(1)
    for _ in range(50):
        digits = "".join(c for c in synthetic.value("CARD", "en", rng) if c.isdigit())
        assert len(digits) == 16 and luhn_valid(digits)
