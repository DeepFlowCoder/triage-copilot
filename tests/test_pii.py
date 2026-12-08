"""Intent: no card numbers (Luhn), emails or phones in the committed data (plan, piece 1)."""

import pytest

from triage_copilot.data.pii import find_pii, luhn_valid


def test_luhn_accepts_the_standard_test_card_and_rejects_a_changed_digit():
    assert luhn_valid("4111111111111111")
    assert not luhn_valid("4111111111111112")


@pytest.mark.parametrize(
    ("text", "kinds"),
    [
        ("They charged my card 4111 1111 1111 1111 twice.", ["card"]),
        ("Card 4111-1111-1111-1111 was used.", ["card"]),
        ("Write to jane.doe@example.com about it.", ["email"]),
        ("Call me at (415) 555-0132 please.", ["phone"]),
        ("My number is 415-555-0132.", ["phone"]),
        ("SSN 123-45-6789 was on the form.", ["ssn"]),
    ],
)
def test_detects_each_kind(text, kinds):
    assert find_pii(text) == kinds


@pytest.mark.parametrize(
    "text",
    [
        "I sent $1,234.56 on 01/02/2026 and the card ending XXXX 1234 was charged.",
        "Reference 4111111111111112 is not a valid card number.",
        "Transaction ID 20260102123456 failed.",
    ],
)
def test_ignores_amounts_dates_redactions_and_non_luhn_numbers(text):
    assert find_pii(text) == []
