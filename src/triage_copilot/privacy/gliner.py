"""An optional local GLiNER recognizer, off unless `TRIAGE_GLINER` asks for it.

The text is analysed on this computer. The first use downloads the weights (about 1.1 GB) from
Hugging Face at a pinned revision; later runs read them from the local cache and work offline.
Nothing but the downloads of the weights and of the base model's tokenizer files crosses the
network, and the text never does.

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
# The model's config names this base model for its tokenizer and its encoder config; without a
# pin both would be fetched from its moving main branch.
TOKENIZER = "microsoft/mdeberta-v3-base"
TOKENIZER_REVISION = "a0484667b22365f84929a935b5e50a51f71f159d"
THRESHOLD = 0.5
# The model reads at most 384 words per text and silently drops the rest (`max_len` in its config).
# A word is a run of letters and digits or one other symbol, as in GLiNER's own splitter; a
# margin covers the splitter's finer handling of combining marks.
CHUNK_WORDS = 300
_WORD = re.compile(r"\w+(?:[-_]\w+)*|\S")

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


_PINNED_DIR = None  # keeps the folder of `_model` alive for the life of the process


def _pinned_folder() -> str:
    """A folder with the model's files at REVISION whose config names the tokenizer's pinned local
    snapshot instead of its Hugging Face name.

    GLiNER reads `model_name` from the config twice, for the tokenizer and for the encoder's
    config, and fetches both by name from the base model's moving main branch; a local path makes
    both read the snapshot at TOKENIZER_REVISION. Both snapshots resolve from the local cache when
    offline."""
    global _PINNED_DIR
    import json
    import tempfile
    from pathlib import Path

    from huggingface_hub import snapshot_download

    weights = Path(snapshot_download(MODEL, revision=REVISION))
    tokenizer = snapshot_download(
        TOKENIZER, revision=TOKENIZER_REVISION, allow_patterns=["*.json", "spm.model"]
    )
    _PINNED_DIR = tempfile.TemporaryDirectory(prefix="triage-gliner-")
    folder = Path(_PINNED_DIR.name)
    for item in weights.iterdir():
        if item.name != "gliner_config.json":
            (folder / item.name).symlink_to(item.resolve())
    config = json.loads((weights / "gliner_config.json").read_text(encoding="utf-8"))
    config["model_name"] = tokenizer
    (folder / "gliner_config.json").write_text(json.dumps(config), encoding="utf-8")
    return str(folder)


@lru_cache(maxsize=1)
def _model():
    """One copy of the weights for both languages' recognizers (about 2.3 GB resident)."""
    try:
        from gliner import GLiNER
    except ImportError as exc:
        raise GlinerUnavailable(
            f"{SETTING} is on but GLiNER is not installed; run `uv sync --group gliner`"
        ) from exc
    try:
        model = GLiNER.from_pretrained(_pinned_folder())
    except Exception as exc:  # no network on first use, a full disk, a refused symlink
        raise GlinerUnavailable(
            f"{SETTING} is on but the GLiNER model could not be loaded ({type(exc).__name__}: "
            f"{exc}); the first use needs a network connection to download it"
        ) from exc
    model.eval()
    return model


def chunks(text: str) -> list[tuple[int, int]]:
    """(start, end) of consecutive pieces of `text`, none longer than CHUNK_WORDS words."""
    starts = [m.start() for m in _WORD.finditer(text)]
    cuts = [0, *starts[CHUNK_WORDS::CHUNK_WORDS], len(text)]
    return [(a, b) for a, b in zip(cuts, cuts[1:], strict=False) if text[a:b].strip()]


def recognizer(language: str, not_names: frozenset[str] = frozenset()):
    """A Presidio recognizer for `language`, reading the shared model."""
    from presidio_analyzer.chunkers import BaseTextChunker
    from presidio_analyzer.chunkers.base_chunker import TextChunk
    from presidio_analyzer.predefined_recognizers import GLiNERRecognizer

    class WordChunker(BaseTextChunker):
        def chunk(self, text):
            return [TextChunk(text=text[a:b], start=a, end=b) for a, b in chunks(text)]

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
        text_chunker=WordChunker(),
    )
