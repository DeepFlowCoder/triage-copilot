"""An optional local GLiNER recognizer, off unless `TRIAGE_GLINER` asks for it.

The text is analysed on this computer. The first use downloads the weights (about 1.1 GB) from
Hugging Face at a pinned revision; later runs read them from the local cache and work offline.
Nothing but the weights' own download crosses the network, and the text never does.

The span filter below was designed on real CFPB complaints, not on the independent set, because
the model alone tags pronouns, redaction tokens and one-word fragments.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache

from triage_copilot.privacy.entities import ENTITIES

SETTING = "TRIAGE_GLINER"
MODEL = "urchade/gliner_multi_pii-v1"  # Apache-2.0
# A commit hash, not a branch: a moved branch would change what the masking finds without a diff.
REVISION = "1fcf13e85f4eef5394e1fcd406cf2ca9ea82351d"
# The model's config names this base model only for its tokenizer; without a pin the tokenizer
# would be fetched from its moving main branch.
TOKENIZER = "microsoft/mdeberta-v3-base"
TOKENIZER_REVISION = "a0484667b22365f84929a935b5e50a51f71f159d"
THRESHOLD = 0.5
CHUNK_CHARS = 1200

# The model's free-text labels, mapped to the masking's seven types.
LABELS = {
    "person": "PERSON",
    "address": "ADDRESS",
    "street address": "ADDRESS",
    "phone number": "PHONE",
    "email": "EMAIL",
    "credit card number": "CARD",
    "social security number": "SSN",
    "national id number": "SSN",
    "tax identification number": "SSN",
    "bank account number": "ACCOUNT",
    "iban": "ACCOUNT",
    "bank routing number": "ACCOUNT",
}
assert set(LABELS.values()) == set(ENTITIES)

_TRUE, _FALSE = {"1", "true", "yes", "on"}, {"", "0", "false", "no", "off"}


class GlinerUnavailable(RuntimeError):
    """GLiNER was asked for and cannot run; the caller must stop, never mask with rules alone."""


def enabled(environ=None) -> bool:
    """True only for an explicit yes. An unknown value is an error, not a silent no: someone who
    typed `TRIAGE_GLINER=enable` expects the stronger masking."""
    value = (environ if environ is not None else os.environ).get(SETTING, "").strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise GlinerUnavailable(f"{SETTING}={value!r} is not understood; use 1 to turn GLiNER on")


_PRONOUNS = frozenset(
    "i me my mine myself you your yours he him his she her hers it its we us our they them "
    "their yo mí mi tú usted él ella ellos ellas nosotros nosotras ustedes".split()
)
_CAPITALIZED = re.compile(r"[A-ZÀ-ÖØ-ÞĀ-Ž][A-Za-zÀ-ÖØ-öø-ÿĀ-žḀ-ỿ'’]*(?:-[A-ZÀ-ÖØ-ÞĀ-Ž][\w'’]*)*")
_REDACTION = re.compile(r"X{2,}\w*")
_MIN_DIGITS = 4


def keep(entity: str, span: str, not_names: frozenset[str] = frozenset()) -> bool:
    """Whether a GLiNER span is worth masking.

    A person needs a capitalized word and is not a pronoun, a known non-name or a CFPB X
    redaction; an email needs an at sign; an address needs a digit; the other numbers need at
    least four digits."""
    if entity == "PERSON":
        words = span.split()
        return (
            any(_CAPITALIZED.fullmatch(w) for w in words)
            and span.lower() not in _PRONOUNS
            and span.lower() not in not_names
            and not any(_REDACTION.fullmatch(w) for w in words)
        )
    if entity == "EMAIL":
        return "@" in span
    if entity == "ADDRESS":
        return bool(re.search(r"\d", span)) and not re.fullmatch(r"[X/ ]+", span)
    return len(re.sub(r"\D", "", span)) >= _MIN_DIGITS


@lru_cache(maxsize=1)
def _model():
    """One copy of the weights for both languages' recognizers (about 2.3 GB resident)."""
    try:
        from gliner import GLiNER
    except ImportError as exc:
        raise GlinerUnavailable(
            f"{SETTING} is on but GLiNER is not installed; run `uv sync --group gliner`. "
            "Nothing was masked."
        ) from exc

    class Pinned(GLiNER):
        # `_get_tokenizer_source` is private: GLiNER offers no public way to pin the tokenizer.
        # tests/test_masking_gliner.py loads the real weights, so a rename there fails loudly.
        @classmethod
        def _get_tokenizer_source(cls, config):
            from huggingface_hub import snapshot_download

            return snapshot_download(
                TOKENIZER,
                revision=TOKENIZER_REVISION,
                allow_patterns=["*.json", "spm.model"],
            )

    model = Pinned.from_pretrained(MODEL, revision=REVISION)
    model.eval()
    return model


def recognizer(language: str, not_names: frozenset[str] = frozenset()):
    """A Presidio recognizer for `language`. Importing it needs the `gliner` dependency group."""
    try:
        from presidio_analyzer.chunkers import CharacterBasedTextChunker
        from presidio_analyzer.predefined_recognizers import GLiNERRecognizer
    except ImportError as exc:
        raise GlinerUnavailable(
            f"{SETTING} is on but presidio-analyzer[gliner] is not installed; "
            "run `uv sync --group gliner`. Nothing was masked"
        ) from exc

    class FilteredGliner(GLiNERRecognizer):
        def load(self) -> None:
            self.gliner = _model()

        def analyze(self, text, entities, nlp_artifacts=None):
            return [
                r
                for r in super().analyze(text, entities, nlp_artifacts)
                if keep(r.entity_type, text[r.start : r.end], not_names)
            ]

    return FilteredGliner(
        entity_mapping=LABELS,
        name=f"gliner-{language}",
        supported_language=language,
        threshold=THRESHOLD,
        map_location="cpu",
        text_chunker=CharacterBasedTextChunker(chunk_size=CHUNK_CHARS, chunk_overlap=0),
    )
