"""Generate fake personal data and put it into real complaints, from a fixed seed.

Nothing here is committed or stored: `inject` returns new text and the exact span of each fake
value, so the evaluation knows what the masking had to find. Names, streets and domains are
invented lists, never taken from the complaints.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from triage_copilot.data.pii import luhn_valid
from triage_copilot.privacy.mask import ENTITIES

SEED = 20261221
PER_COMPLAINT = 3

_FIRST = {
    "en": "James Mary Robert Patricia Michael Jennifer William Linda David Elizabeth Daniel Susan "
    "Joseph Karen Thomas Nancy Brian Laura Kevin Angela".split(),
    "es": "José María Juan Guadalupe Carlos Fernanda Luis Alejandra Miguel Daniela Javier Paola "
    "Ricardo Mariana Alberto Verónica Héctor Gabriela Sergio Lucía".split(),
}
_LAST = {
    "en": "Smith Johnson Williams Brown Jones Miller Davis Wilson Anderson Taylor Thomas Moore "
    "Jackson Martin Thompson White Harris Clark Lewis Walker".split(),
    "es": "Hernández García Martínez López González Rodríguez Pérez Sánchez Ramírez Torres Flores "
    "Rivera Gómez Díaz Cruz Morales Reyes Gutiérrez Ortiz Vargas Castillo".split(),
}
_STREET = {
    "en": "Maple Oak Cedar Pine Lakeview Sunset Highland Willow Park Franklin".split(),
    "es": "Morelos Juárez Hidalgo Reforma Zaragoza Allende Madero Guerrero Colón Bravo".split(),
}
_STREET_KIND = {"en": ["Street", "Avenue", "Road", "Boulevard", "Drive", "Lane"]}
_STREET_KIND["es"] = ["Calle", "Avenida", "Paseo", "Calzada", "Privada"]

# Each template holds one {} where the value goes; the sentence is dropped between two sentences.
_TEMPLATES = {
    "en": {
        "CARD": ["The charge was on my card {}.", "I paid with {} and it failed."],
        "EMAIL": ["You can write to me at {}.", "My email is {}."],
        "PHONE": ["Call me on {} if you need more.", "My phone number is {}."],
        "SSN": ["They asked for my SSN {}.", "I gave them {} as my social security number."],
        "PERSON": [
            "My name is {}.",
            "The agent told {} to wait.",
            "Then {} said they would call back.",
        ],
        "ADDRESS": ["I live at {}.", "Send the letter to {} please."],
        "ACCOUNT": ["The account number is {}.", "My account number {} was frozen."],
    },
    "es": {
        "CARD": ["El cargo fue a mi tarjeta {}.", "Pagué con {} y falló."],
        "EMAIL": ["Pueden escribirme a {}.", "Mi correo es {}."],
        "PHONE": ["Llámenme al {} si necesitan algo más.", "Mi teléfono es {}."],
        "SSN": ["Me pidieron mi SSN {}.", "Les di {} como mi número de seguro social."],
        "PERSON": [
            "Me llamo {}.",
            "La asesora le dijo a {} que esperara.",
            "Después {} dijo que llamaría.",
        ],
        "ADDRESS": ["Vivo en {}.", "Envíen la carta a {} por favor."],
        "ACCOUNT": ["Mi número de cuenta es {}.", "Mi cuenta {} fue congelada."],
    },
}


def _card(rng: random.Random) -> str:
    body = [rng.choice("45")] + [str(rng.randrange(10)) for _ in range(14)]
    for check in range(10):
        digits = "".join(body) + str(check)
        if luhn_valid(digits):
            break
    sep = rng.choice(["", " ", "-"])
    return sep.join(digits[i : i + 4] for i in range(0, 16, 4))


def _digits(rng: random.Random, n: int) -> str:
    return str(rng.randrange(1, 10)) + "".join(str(rng.randrange(10)) for _ in range(n - 1))


def value(entity: str, language: str, rng: random.Random) -> str:
    first, last = rng.choice(_FIRST[language]), rng.choice(_LAST[language])
    match entity:
        case "CARD":
            return _card(rng)
        case "EMAIL":
            domain = rng.choice(["example.com", "mail.example.org", "correo.example.mx"])
            return f"{first}.{last}{rng.randrange(10, 99)}@{domain}".lower().translate(
                str.maketrans("áéíóúñ", "aeioun")
            )
        case "PHONE":
            a, b, c = rng.randrange(200, 999), rng.randrange(200, 999), rng.randrange(1000, 9999)
            if language == "en":
                return rng.choice([f"({a}) {b}-{c}", f"{a}-{b}-{c}", f"+1 {a} {b} {c}"])
            local = f"{rng.randrange(20, 99)} {rng.randrange(1000, 9999)} {c}"
            return rng.choice([local, f"+52 {local}"])
        case "SSN":
            return f"{rng.randrange(100, 665)}-{rng.randrange(10, 99)}-{rng.randrange(1000, 9999)}"
        case "PERSON":
            return f"{first} {last}"
        case "ADDRESS":
            street, kind = rng.choice(_STREET[language]), rng.choice(_STREET_KIND[language])
            number = rng.randrange(1, 9999)
            return f"{number} {street} {kind}" if language == "en" else f"{kind} {street} {number}"
        case "ACCOUNT":
            return _digits(rng, rng.choice([8, 10, 12, 17]))
    raise ValueError(entity)


@dataclass(frozen=True)
class Injected:
    entity: str
    start: int
    end: int
    value: str


def inject(narrative: str, language: str, rng: random.Random) -> tuple[str, list[Injected]]:
    """Insert PER_COMPLAINT sentences with fake values; return the text and each value's span."""
    sentences = narrative.split(". ")
    chosen = rng.sample(ENTITIES, PER_COMPLAINT)
    slots = sorted(rng.randrange(len(sentences) + 1) for _ in chosen)
    pieces: list[str] = []
    spans: list[Injected] = []
    length = 0

    def add(piece: str) -> None:
        nonlocal length
        pieces.append(piece)
        length += len(piece)

    cursor = 0
    for entity, slot in zip(chosen, slots, strict=True):
        while cursor < slot:
            add(sentences[cursor] + ". ")
            cursor += 1
        fake = value(entity, language, rng)
        template = rng.choice(_TEMPLATES[language][entity])
        head, tail = template.split("{}")
        add(head)
        spans.append(Injected(entity, length, length + len(fake), fake))
        add(fake)
        add(tail + " ")
    while cursor < len(sentences):
        add(sentences[cursor] + (". " if cursor < len(sentences) - 1 else ""))
        cursor += 1
    return "".join(pieces), spans
