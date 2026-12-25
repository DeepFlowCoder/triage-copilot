"""Intent: the masking finds the per-type shapes the task names (names after labels, greetings and
sign-offs, European addresses, phone shapes, IBAN, ABA, CLABE, SSN, CURP, RFC, DNI/NIE, cards
without the Luhn sum) and never hides CFPB X redactions, amounts or valid-looking-only digits
(task goal: local rules by type, part reglas-por-tipo of the plan)."""

import pytest

from triage_copilot.privacy.mask import CTX_LABEL, ContextNameRecognizer, get_masker


@pytest.fixture(scope="module")
def masker():
    return get_masker()


def kinds(masker, text):
    return {(k, text[s:e]) for k, s, e in masker.mask(text).spans}


@pytest.mark.parametrize(
    ("text", "entity", "value"),
    [
        (
            "Please wire to GB82 WEST 1234 5698 7654 32 today.",
            "ACCOUNT",
            "GB82 WEST 1234 5698 7654 32",
        ),
        ("Routing 021000021 for the transfer.", "ACCOUNT", "021000021"),
        ("Transferí a la CLABE 002010077777777771 ayer.", "ACCOUNT", "002010077777777771"),
        ("Account number 87654321098 was frozen.", "ACCOUNT", "87654321098"),
        ("Mi DNI es 12345678Z y no cambia.", "SSN", "12345678Z"),
        ("Mi NIE es X1234567L en el formulario.", "SSN", "X1234567L"),
        ("Mi CURP es GOMC800101HDFNRL09 en la solicitud.", "SSN", "GOMC800101HDFNRL09"),
        ("Mi RFC es GOMC800101AB1 y consta.", "SSN", "GOMC800101AB1"),
        ("My social security number is 123 45 6789 on file.", "SSN", "123 45 6789"),
        ("Charged on card 4111 1111 1111 1112 twice.", "CARD", "4111 1111 1111 1112"),
        ("The card ending ****1234 was used.", "CARD", "****1234"),
        ("Call +44 20 7946 0958 after noon.", "PHONE", "+44 20 7946 0958"),
        ("Telephone 79460958 is the one.", "PHONE", "79460958"),
        ("Cellphone: 4155550123 works.", "PHONE", "4155550123"),
        ("Telephone number: 79460958 is the one.", "PHONE", "79460958"),
        ("Cellphone number 4155550123 works.", "PHONE", "4155550123"),
        ("Mastercard 5500005555555558 was charged.", "CARD", "5500005555555558"),
        ("Dear Maria Lopez,\nYou froze my funds.", "PERSON", "Maria Lopez"),
        ("Thanks,\nJohn A. Smith\n", "PERSON", "John A. Smith"),
        ("Customer Name: Priya Natarajan\nIssue: frozen", "PERSON", "Priya Natarajan"),
        ("I live at 4521 Oak Hill Road, Austin, TX 78701 now.", "ADDRESS", "4521 Oak Hill Road"),
        (
            "Vivo en Calle Morelos 123, Colonia Centro, 64000 Monterrey.",
            "ADDRESS",
            "Calle Morelos 123",
        ),
        ("Ich wohne in der Hauptstrasse 12 in Berlin.", "ADDRESS", "Hauptstrasse 12"),
    ],
)
def test_each_named_shape_is_found(masker, text, entity, value):
    assert any(k == entity and value in v for k, v in kinds(masker, text)), masker.mask(text).text


def test_a_name_found_once_is_masked_wherever_it_repeats(masker):
    out = masker.mask("Dear Maria Lopez,\nMaria never answered and Lopez kept my funds.")
    assert out.text.count("[PERSON]") == 3 and "Maria" not in out.text.split("\n", 1)[1]


@pytest.mark.parametrize(
    "text",
    [
        "Dear XXXX XXXX,\nthe charge was disputed.",
        "Customer Name: XXXX\nIssue: frozen",
        "The number 021000022 was typed wrong.",
        "Seguro 002010077777777772 no es una CLABE válida.",
        "Hay un código 12345678A que falla.",
        "I paid 123456 dollars in 2023 and 1,234 fees.",
    ],
)
def test_redactions_and_numbers_that_fail_their_check_are_left_alone(masker, text):
    assert masker.mask(text).text == text


def test_a_label_name_stops_at_the_line_break(masker):
    text = "Customer Name: Priya Natarajan\nIssue: frozen funds. Issue again."
    assert masker.mask(text).text == "Customer Name: [PERSON]\nIssue: frozen funds. Issue again."


@pytest.mark.parametrize("next_line", ["Email", "Address", "Teléfono", "Fecha"])
def test_the_label_rule_alone_takes_the_name_whatever_line_follows(next_line):
    """spaCy also finds this name, so the label rule is read on its own output."""
    text = f"Customer Name: Priya Natarajan\n{next_line}: none"
    rule = ContextNameRecognizer(CTX_LABEL, "en")
    spans = [text[r.start : r.end] for r in rule.analyze(text, ["PERSON"])]
    assert spans == ["Priya Natarajan"]


@pytest.mark.parametrize(
    "text",
    [
        "My claim was denied 123456789 times.",
        "The hotel 87654321 charged me twice.",
        "A significant fee 987654321 appeared.",
    ],
)
def test_a_context_word_inside_another_word_marks_nothing(masker, text):
    assert masker.mask(text).text == text
