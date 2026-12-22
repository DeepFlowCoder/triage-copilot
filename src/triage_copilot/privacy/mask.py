"""Replace personal data in a complaint with placeholders before any model sees it.

Microsoft Presidio runs the detection. Its built-in recognizers are left out on purpose: the
email one fetches a public-suffix list over the network, and the repository's own checks in
`data/pii.py` (Luhn cards, email, phone, SSN) are the floor this masking must never fall below.
Those same patterns are registered as recognizers, so what the old check refused is now masked,
and the demo still refuses whatever `find_pii` finds in the masked text.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from presidio_analyzer import (
    AnalyzerEngine,
    EntityRecognizer,
    RecognizerRegistry,
    RecognizerResult,
)
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_analyzer.predefined_recognizers import SpacyRecognizer
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig

from triage_copilot.data import pii

LANGUAGES = ("en", "es")
SPACY_MODELS = {"en": "en_core_web_sm", "es": "es_core_news_sm"}
# Entity types and the placeholder each becomes.
ENTITIES = ("CARD", "EMAIL", "PHONE", "SSN", "PERSON", "ADDRESS", "ACCOUNT")

_UPPER = r"[A-ZÁÉÍÓÚÑ]"
_WORD = r"[A-Za-zÁÉÍÓÚÑáéíóúñ'’-]+"
_STREET_EN = (
    r"\b\d{1,5}\s+(?:[NSEW]\.?\s+)?" + _UPPER + _WORD + r"(?:\s+" + _UPPER + _WORD + r"){0,2}\s+"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Court|Ct|Way|Place|Pl)\b"
)
_STREET_ES = (
    r"\b(?:Calle|Avenida|Av\.?|Paseo|Boulevard|Blvd\.?|Calzada|Carretera|Privada|Andador)\s+"
    + _UPPER
    + _WORD
    + r"(?:\s+(?:de\s+|del\s+|la\s+|los\s+|las\s+)?"
    + _UPPER
    + _WORD
    + r"){0,2},?\s+(?:No\.?\s*|Núm\.?\s*|#\s*)?\d{1,5}\b"
)
_ACCOUNT_EN = (
    r"\b(?:account|acct|routing)\s*(?:number|no\.?|num\.?|#)?\s*(?:is|:)?\s*#?\s*(\d{6,17})\b"
)
_ACCOUNT_ES = (
    r"\b(?:cuenta|clabe)\s*(?:bancaria\s+)?(?:número|numero|núm\.?|no\.?|#)?\s*(?:es|:)?\s*#?\s*"
    r"(\d{6,18})\b"
)
# Mexican and Spanish numbers have no US area-code shape, so the repository's phone pattern
# misses them.
_PHONE_INTL = (
    r"(?<!\d)(?:\+\s?(?:52|34)[ .-]?)?"
    r"(?:\d{2,3}[ .-]\d{3,4}[ .-]\d{4}|\d{3}[ .-]\d{3}[ .-]\d{3})(?!\d)"
)


# A name after an introduction is a name even when the small model tags it as a place.
_NAME = _UPPER + r"[a-záéíóúñ]+(?:\s+" + _UPPER + r"[a-záéíóúñ]+){1,3}"
_INTRO_EN = r"\b(?:[Mm]y name is|[Tt]his is|I am|I'm)\s+(" + _NAME + r")"
_INTRO_ES = r"\b(?:[Mm]e llamo|[Mm]i nombre es|[Ss]oy|[Ee]sta es)\s+(" + _NAME + r")"


@dataclass(frozen=True)
class Rule:
    entity: str
    language: str | None  # None: both languages
    pattern: str
    score: float
    group: int = 0
    flags: int = 0
    luhn: bool = False


RULES = (
    Rule("CARD", None, pii.CARD_CANDIDATE.pattern, 0.95, luhn=True),
    Rule("EMAIL", None, pii.EMAIL.pattern, 0.95),
    Rule("PHONE", None, pii.PHONE.pattern, 0.7),
    Rule("PHONE", "es", _PHONE_INTL, 0.6),
    Rule("SSN", None, pii.SSN.pattern, 0.85),
    Rule("ACCOUNT", "en", _ACCOUNT_EN, 0.6, group=1, flags=re.I),
    Rule("ACCOUNT", "es", _ACCOUNT_ES, 0.6, group=1, flags=re.I),
    Rule("PERSON", "en", _INTRO_EN, 0.8, group=1),
    Rule("PERSON", "es", _INTRO_ES, 0.8, group=1),
    Rule("ADDRESS", "en", _STREET_EN, 0.7),
    Rule("ADDRESS", "es", _STREET_ES, 0.7),
)


class RuleRecognizer(EntityRecognizer):
    """One regular expression, one entity type, optionally checked with the Luhn sum."""

    def __init__(self, rule: Rule, language: str):
        self.rule, self.regex = rule, re.compile(rule.pattern, rule.flags)
        super().__init__(
            supported_entities=[rule.entity],
            supported_language=language,
            name=f"{rule.entity}-{language}-rule",
        )

    def load(self) -> None:
        pass

    def analyze(self, text, entities, nlp_artifacts=None):
        found = []
        for m in self.regex.finditer(text):
            start, end = m.span(self.rule.group)
            if self.rule.luhn:
                digits = re.sub(r"\D", "", m.group())
                if not (13 <= len(digits) <= 19 and pii.luhn_valid(digits)):
                    continue
            found.append(RecognizerResult(self.rule.entity, start, end, self.rule.score))
        return found


# Money-service and bank names the small models tag as people in these complaints.
_NOT_NAMES = frozenset(
    "cash app cashapp paypal venmo zelle skrill coinbase remitly wise square chime payward "
    "abound citizens bank banco schwab western union moneygram regulation regulación "
    "complaint narrative debit crédito credit card visa mastercard".split()
)
_CAPITALIZED = re.compile(r"[A-ZÁÉÍÓÚÑ][a-záéíóúñ'’-]+")


def _looks_like_a_name(span: str) -> bool:
    """Two or more capitalized words, none a redaction or a company. A lone capitalized word is
    nearly always a sentence-initial verb in Spanish or a brand in English, so it is not masked
    on spaCy's word alone. A lone first name is left unmasked; the introduction rules need two
    or more capitalized words ("me llamo Ana García")."""
    words = span.split()
    return (
        len(words) >= 2
        and all(_CAPITALIZED.fullmatch(w) for w in words)
        and not any(w.lower() in _NOT_NAMES for w in words)
    )


class PersonRecognizer(SpacyRecognizer):
    def analyze(self, text, entities, nlp_artifacts=None):
        return [
            r
            for r in super().analyze(text, entities, nlp_artifacts)
            if _looks_like_a_name(text[r.start : r.end])
        ]


_ES_WORDS = frozenset(
    "el la los las de del que y en un una mi me no por con para se su es fue pero cuenta "
    "dinero tarjeta pago banco queja".split()
)
_EN_WORDS = frozenset(
    "the and to of i my a in is was that for it not with they me have account money card "
    "payment bank complaint".split()
)


def detect_language(text: str) -> str:
    words = re.findall(r"[a-záéíóúñ]+", text.lower())
    es = sum(w in _ES_WORDS for w in words)
    en = sum(w in _EN_WORDS for w in words)
    return "es" if es > en else "en"


@dataclass(frozen=True)
class Masked:
    text: str
    counts: dict[str, int]
    language: str
    spans: tuple[tuple[str, int, int], ...] = ()  # (entity, start, end) in the original text


class Masker:
    def __init__(self):
        nlp = NlpEngineProvider(
            nlp_configuration={
                "nlp_engine_name": "spacy",
                "models": [{"lang_code": c, "model_name": SPACY_MODELS[c]} for c in LANGUAGES],
                "ner_model_configuration": {
                    "model_to_presidio_entity_mapping": {"PER": "PERSON", "PERSON": "PERSON"},
                    "low_score_entity_names": [],
                    "labels_to_ignore": ["LOC", "GPE", "ORG", "MISC", "NORP", "DATE", "FAC"],
                },
            }
        ).create_engine()
        registry = RecognizerRegistry(supported_languages=list(LANGUAGES))
        for lang in LANGUAGES:
            for rule in RULES:
                if rule.language in (None, lang):
                    registry.add_recognizer(RuleRecognizer(rule, lang))
            registry.add_recognizer(
                PersonRecognizer(supported_language=lang, supported_entities=["PERSON"])
            )
        self.analyzer = AnalyzerEngine(
            registry=registry, nlp_engine=nlp, supported_languages=list(LANGUAGES)
        )
        self.anonymizer = AnonymizerEngine()
        self.operators = {e: OperatorConfig("replace", {"new_value": f"[{e}]"}) for e in ENTITIES}

    def detect(self, text: str, language: str) -> list[RecognizerResult]:
        return self.analyzer.analyze(
            text=text, language=language, entities=list(ENTITIES), score_threshold=0.3
        )

    def mask(self, text: str, language: str | None = None) -> Masked:
        language = language or detect_language(text)
        found = self.detect(text, language)
        if not found:
            return Masked(text, {}, language)
        out = self.anonymizer.anonymize(text=text, analyzer_results=found, operators=self.operators)
        counts = Counter(item.entity_type for item in out.items)
        spans = tuple(sorted((r.entity_type, r.start, r.end) for r in found))
        return Masked(out.text, dict(counts), language, spans)


@lru_cache(maxsize=1)
def get_masker() -> Masker:
    return Masker()
