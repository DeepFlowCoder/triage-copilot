"""Replace personal data in a complaint with placeholders before any model sees it.

Microsoft Presidio runs the detection. Its built-in recognizers are left out on purpose: the
email one fetches a public-suffix list over the network, and the repository's own checks in
`data/pii.py` (Luhn cards, email, phone, SSN) are the floor this masking must never fall below.
Those same patterns are registered as recognizers, so what the old check refused is now masked,
and the demo still refuses whatever `find_pii` finds in the masked text.

Beyond that floor the rules are local only: regular expressions, check digits and the two medium
spaCy models, with no new dependency and nothing sent anywhere. They were written from the
failures on the `dev` half of the independent set (`independent.py`), frozen, and measured once
on its `heldout` half; only that half is quoted. Shapes common in that set but rarer in this
project's own complaints (European addresses and national IDs, card numbers that fail the Luhn
sum) account for part of the gain, and the set holds no CURP, RFC or CLABE value, so those three
are untested against independent text.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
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
from triage_copilot.privacy.entities import ENTITIES

LANGUAGES = ("en", "es")
SPACY_MODELS = {"en": "en_core_web_md", "es": "es_core_news_md"}


L = "A-Za-zÀ-ÖØ-öø-ÿĀ-žḀ-ỿ"  # Latin letters with diacritics
UP = "A-ZÀ-ÖØ-ÞĀ-Ž"
CAPW = rf"[{UP}][{L}'’]*(?:-[{UP}][{L}'’]*){{0,3}}"  # capitalized word, up to four hyphenated parts

# ---------- check digits ----------


def _iban_ok(s: str) -> bool:
    s = re.sub(r"\s", "", s).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s):
        return False
    n = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(n) % 97 == 1


def _aba_ok(s: str) -> bool:
    d = [int(c) for c in s]
    return (
        len(d) == 9
        and (3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5] + d[8])) % 10 == 0
    )


def _clabe_ok(s: str) -> bool:
    if len(s) != 18:
        return False
    w = [3, 7, 1] * 6
    tot = sum((int(c) * w[i]) % 10 for i, c in enumerate(s[:17]))
    return (10 - tot % 10) % 10 == int(s[17])


def _phone_ok(s: str) -> bool:
    return 8 <= len(re.sub(r"\D", "", s)) <= 15


def _dni_ok(s: str) -> bool:
    s = re.sub(r"-", "", s.upper())
    s = {"X": "0", "Y": "1", "Z": "2"}.get(s[0], s[0]) + s[1:]
    return s[:-1].isdigit() and "TRWAGMYFPDXBNJZSQVHLCKE"[int(s[:-1]) % 23] == s[-1]


def _many_digits(s: str) -> bool:
    return len(re.sub(r"\D", "", s)) >= 7


def _luhn_card(s: str) -> bool:
    digits = re.sub(r"\D", "", s)
    return 13 <= len(digits) <= 19 and pii.luhn_valid(digits)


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


# A name after an introduction is a name even when the model tags it as a place.
_NAME = _UPPER + r"[a-záéíóúñ]+(?:\s+" + _UPPER + r"[a-záéíóúñ]+){1,3}"
_INTRO_EN = r"\b(?:[Mm]y name is|[Tt]his is|I am|I'm)\s+(" + _NAME + r")"
_INTRO_ES = r"\b(?:[Mm]e llamo|[Mm]i nombre es|[Ss]oy|[Ee]sta es)\s+(" + _NAME + r")"


# ---------- PHONE ----------
PHONE_INTL_ANY = (
    r"(?<![\w+])(?:\(\+?\d{1,3}\)|\+\s?\d{1,3})(?:\s?\(0\))?[ .-]?"  # +CC or (+CC) or (CC), optional (0)
    r"(?:\(\d{1,4}\)[ .-]?)?\d{1,4}(?:[ .-]\d{2,4}){1,4}(?![\w])"
)
PHONE_NATIONAL = (  # 0800 123 4567, 020-1234567, (0116) 4960891, 03 22 40 80 04
    r"(?<![\w.])(?:\(0\d{2,4}\)\s?\d{6,8}|0\d{1,4}(?:[ -]\d{2,4}){2,4}|0\d{2,3}-\d{6,8})(?![\w]|:\d)"
)
PHONE_CTX = (  # a run of digits right after a phone label
    r"(?<![A-Za-z])(?i:tel[eé]fono|(?:tele|cell)?phone(?: number)?|tel\.?|m[oó]vil|celular|fax|contact number)\s*[:=]?\s*"
    r"(\+?[\d()][\d ()+.-]{6,20}\d)"
)

# ---------- CARD ----------
CARD_GROUPED = r"(?<![\d-])(?:\d{4}[ -]){2,3}\d{1,4}(?![\d-])"  # 4-4-4-x shape, no Luhn
CARD_CTX = (
    r"(?<![A-Za-z])(?i:card|mastercard|tarjeta|credit|cr[eé]dito|d[eé]bito)[^\n\d]{0,30}?"
    r"((?<!\d)\d(?:[ -]?\d){12,18}(?!\d))"
)
CARD_LAST4 = r"(?<![\w*])(?:[*•]{3,}[ -]?){1,4}\d{4}(?!\d)"

# ---------- SSN / national IDs ----------
SSN_CTX = (
    r"(?<![A-Za-z])(?i:ssn|social security(?: number)?|seguro social|nss|n[uú]mero de seguro social)"
    r"[^\n\d]{0,12}?((?<!\d)\d{3}[ -]?\d{2}[ -]?\d{4}(?!\d))"
)
SSN_MASKED = r"(?<![\w*])[*Xx#]{3}-[*Xx#]{2}-\d{4}(?!\d)"
CURP = r"\b[A-Z][AEIOUX][A-Z]{2}\d{6}[HM][A-Z]{5}[A-Z\d]\d\b"
RFC = r"\b[A-ZÑ&]{3,4}\d{6}[A-Z\d]{3}\b"
DNI = r"(?<![\w])\d{8}-?[A-HJ-NP-TV-Z](?![\w])"
NIE = r"(?<![\w])[XYZ]-?\d{7}-?[A-HJ-NP-TV-Z](?![\w])"
IT_CF = r"\b[A-Z]{6}\d{2}[A-EHLMPR-T]\d{2}[A-Z]\d{3}[A-Z]\b"
UK_NINO = r"\b[A-CEGHJ-PR-TW-Z]{2} ?\d{2} ?\d{2} ?\d{2} ?[A-D]\b"
SE_PNR = r"(?<![\d-])\d{6}-\d{4}(?![\d-])"
FR_NIR = r"(?<!\d)[12]\d{14}(?!\d)"
ID_CTX = (
    r"(?<![A-Za-z])(?i:ssn|social security(?: number)?|seguro social|national id|id number|tax id(?: number)?|"
    r"nif|nie|dni|curp|rfc|personnummer|identificaci[oó]n)[^\n\w]{0,8}(?:\w+[^\n\w]{1,3}){0,2}?"
    r"([A-Z0-9][A-Z0-9-]{7,17}[A-Z0-9])"
)

# ---------- ACCOUNT ----------
IBAN = r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b"
BBAN_UK = r"\b[A-Z]{4}\d{14}\b"
ABA = r"(?<!\d)\d{9}(?!\d)"
CLABE = r"(?<!\d)\d{18}(?!\d)"
ACCT_CTX = (
    r"(?<![A-Za-z])(?i:account|acct|iban|bban|routing|cuenta|clabe|ruta(?: bancaria| de banco)?|afiliado)"
    r"(?:[^\n]{0,40}?)(?<![\w])((?:[A-Z]{1,4})?\d[\d -]{6,26}\d)(?![\w])"
)

# ---------- ADDRESS ----------
US_SUFFIX = (
    "Alley Aly Annex Arcade Avenue Ave Av Bayou Beach Bend Bluff Bluffs Bottom Boulevard Blvd Branch "
    "Bridge Brook Brooks Burg Burgs Bypass Camp Canyon Cape Causeway Center Centers Circle Cir Circles "
    "Cliff Cliffs Club Common Commons Corner Corners Course Court Ct Courts Cove Coves Creek Crescent "
    "Crest Crossing Crossroad Curve Dale Dam Divide Drive Dr Drives Estate Estates Expressway Extension "
    "Extensions Fall Falls Ferry Field Fields Flat Flats Ford Fords Forest Forge Forges Fork Forks Fort "
    "Freeway Garden Gardens Gateway Glen Glens Green Greens Grove Groves Harbor Harbors Haven Heights "
    "Highway Hwy Hill Hills Hollow Inlet Island Islands Isle Junction Junctions Key Keys Knoll Knolls "
    "Lake Lakes Land Landing Lane Ln Light Lights Loaf Lock Locks Lodge Loop Mall Manor Manors Meadow "
    "Meadows Mews Mill Mills Mission Motorway Mount Mountain Mountains Neck Orchard Oval Overpass Park "
    "Parks Parkway Parkways Pass Passage Path Pike Pine Pines Place Pl Plain Plains Plaza Point Points "
    "Port Ports Prairie Quay Radial Ramp Ranch Rapid Rapids Rest Ridge Ridges River Road Rd Roads Route "
    "Row Rue Run Shoal Shoals Shore Shores Skyway Spring Springs Spur Spurs Square Sq Squares Station "
    "Stravenue Stream Street St Streets Summit Terrace Ter Throughway Trace Track Trafficway Trail "
    "Trailer Tunnel Turnpike Underpass Union Unions Valley Valleys Via Viaduct View Views Village "
    "Villages Ville Vista Walk Walks Wall Way Ways Well Wells Wharf"
).split()
SUFFIX_RX = "(?:" + "|".join(sorted(US_SUFFIX, key=len, reverse=True)) + r")\.?"
UNIT = r"(?:,?\s*(?:Apt\.?|Apartment|Suite|Ste\.?|Unit|Flat|Studio|Floor|Fl\.?|Piso|Depto\.?|Dpto\.?|Int\.?|Interior|#)\s*[\w/-]{1,6})"
POSTAL = r"(?:\d{4,5}(?:-\d{4})?|[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}|[A-Z]\d[A-Z] ?\d[A-Z]\d|\d{4} ?[A-Z]{2}|C\.?P\.? ?\d{5}|CP ?\d{5})"
PLACE = rf"(?:{CAPW}(?:[ \t]+(?:(?:de|del|la|las|los|of|on|upon|en|y)[ \t]+)?{CAPW}){{0,3}})"
TAIL = rf"(?:(?:,[ \t]*|[ \t]+)(?:(?:Col\.?|Colonia|Fracc\.?)[ \t]+{PLACE}|{POSTAL}|[A-Z]{{2}}(?=[\s,]|$)|{PLACE})(?:[ \t]+{POSTAL})?){{0,4}}"
STREET_US = rf"(?<![\w])\d{{1,6}}[A-Za-z]?,?\s+(?:[NSEW]\.?\s+)?(?:{CAPW}\s+){{1,3}}(?i:{SUFFIX_RX})(?![\w]){UNIT}?"
STREET_US_THE = rf"(?<![\w])\d{{1,6}},?\s+The\s+{CAPW}(?![\w])"

ES_TYPES = r"(?:Calle|C\.(?=\s+de\b)|Avenida|Av\.?|Avda\.?|Paseo|Boulevard|Blvd\.?|Bulevar|Calzada|Carretera|Privada|Andador|Plaza|Pza\.?|Pasaje|Callej[oó]n|Rambla|Ronda|Glorieta|Camino|Vial|Cerrada|Prolongaci[oó]n|Circuito|Retorno)"
STREET_ES = (
    rf"(?<![\w])(?:\d{{1,5}},?\s+)?{ES_TYPES}\s+(?:(?:de|del|la|las|los|el|y)\s+|{CAPW}\s+|\d{{1,2}}\s+de\s+){{0,5}}(?:{CAPW}|\d{{1,4}})"
    rf"(?:,?\s+(?:No\.?|N[uú]m\.?|#)?\s*\d{{1,5}}[A-Za-z]?(?![\w]))?{UNIT}?"
)
EU_TYPES = r"(?:rue|chemin|avenue|boulevard|all[ée]e|impasse|place|quai|cours|route|via|viale|piazza|corso|contrada|incrocio|canale|largo|vicolo|strada|borgo|rotonda|stretto|piazzale|calle)"
EU_TYPES_CAP = re.sub(r"(?<=[(|:])([a-z])", lambda m: m.group(1).upper(), EU_TYPES)
STREET_EU = rf"(?<![\w])(?:\d{{1,5}}(?:/\d+)?,?\s+(?i:{EU_TYPES})|{EU_TYPES_CAP})\s+(?:(?:de|du|des|la|le|del|della|di|d')\s*)?{CAPW}(?:\s+{CAPW}){{0,3}}(?:,?\s+\d{{1,5}}(?![\w]))?{UNIT}?"
GERMANIC = r"(?:stra(?:ß|ss)e|str\.|weg|gasse|allee|platz|laan|straat|singel|steeg|baan|pad|gracht|kade|plein|v[äa]gen|gatan|gr[äa]nd|torget|stigen|g[åa]rden|backen|leden|plan|gata|väg|torg)"
STREET_DE = rf"(?<![\w])(?:\d{{1,5}}(?:/\d+)?\s+)?[{UP}][{L}-]{{0,40}}{GERMANIC}(?:\s+\d{{1,5}}(?:/\d+)?[a-z]?)?(?![\w]){UNIT}?"
APT_ALONE = r"(?<![\w])(?:Apt\.|Suite|Flat|Piso)\s+\d{1,5}[A-Za-z]?(?![\w])"


ADDRESS_PATTERNS = (
    rf"(?:{STREET_US}|{STREET_US_THE}){TAIL}",
    APT_ALONE,
    rf"{STREET_ES}{TAIL}",
    rf"{STREET_EU}{TAIL}",
    rf"{STREET_DE}{TAIL}",
)

# Money-service and bank names the medium models tag as people in these complaints.
_MONEY_SERVICES = (
    "cash app cashapp paypal venmo zelle skrill coinbase remitly wise square chime payward "
    "abound citizens bank banco schwab western union moneygram regulation regulación "
    "complaint narrative debit crédito credit card visa mastercard"
).split()
# ---------- PERSON ----------
HONOR = r"(?:Dr|Dra|Mr|Mrs|Ms|Mx|Miss|Sr|Sra|Srta|Lic|Ing|Prof|Profa|Don|Doña|Sir|Madam)\.?"
PARTICLE = (
    r"(?:de|del|de la|van|von|der|den|da|di|du|le|la|y|e|dos|das|van der|van den|ter|ten|bin|al)"
)
INITIAL = rf"[{UP}]\."
NAMEPART = rf"(?:{CAPW}|{INITIAL})"
# Blanks and tabs only: a name never continues on the next line.
FULLNAME = rf"(?:{HONOR}[ \t]+)?{CAPW}(?:[ \t]+(?:{PARTICLE}[ \t]+)?{NAMEPART}){{0,3}}"
NAME_LABELS = (
    r"(?:Full(?: Legal)? Name|Legal Name|Name|Customer(?: Name)?|Client(?: Name)?|Account Holder|Policy ?Holder|"
    r"Policyholder|Cardholder(?: Name)?|Card Holder|Borrower|Applicant|Recipient(?:_Name)?|Beneficiary|Insured|"
    r"Shipper|Consignee|Patient(?: Name)?|User|Affected User|Employee(?: Name)?|Contact(?: Person| Name)?|"
    r"Signature|Signed|Agent|Investor|Owner|Tenant|Guarantor|Payee|Payer|Sender|Debtor|Creditor|"
    r"Nombre(?: completo| del (?:cliente|titular|paciente|solicitante))?|Apellidos?|Titular|Cliente|"
    r"Beneficiario|Solicitante|Paciente|Inversor|Usuari[oa]|Firma|Remitente|Destinatario|Consignatario|"
    r"Asegurado|Deudor|Acreedor|Contacto|Propietario|Arrendatario|Aval)"
)
CTX_LABEL = rf"(?:^|(?<=[\n|*\-•>:]\s)|(?<=[\n|*]))\s*(?:\*\*)?{NAME_LABELS}(?:\*\*)?\s*[:=]\s*(?:\*\*)?\s*({FULLNAME})"
CTX_GREET = rf"(?i:dear|hi|hello|hey|estimad[oa]s?|querid[oa]|hola|buenos d[ií]as|buenas tardes)\s+({FULLNAME})(?=\s*[,!:.\n])"
CTX_DECLARE = rf"(?:\bI|\bYo),\s+({FULLNAME}),"
CTX_SIGNOFF = rf"(?i:sincerely|regards|best regards|kind regards|thanks|thank you|atentamente|saludos(?: cordiales)?|cordialmente|gracias)\s*,?\s*\n+\s*({FULLNAME})(?=\s*(?:\n|$))"
CTX_BETWEEN = rf"(?i:between|by and between|entre|con|with)\s+({FULLNAME}),\s+(?i:residing|with|con|residente|domiciliad[oa]|hereinafter|en adelante|a\b|an\b)"

CONTEXT_NAME_PATTERNS = (CTX_LABEL, CTX_GREET, CTX_DECLARE, CTX_SIGNOFF, CTX_BETWEEN)

# Words that look like names but are not
NOT_NAMES = set(_MONEY_SERVICES) | set(
    "inc ltd llc corp company group bank banco services department team support customer service "
    "manager officer director account policy number date address email phone total payment amount "
    "chief executive operating financial information head legal compliance dear hello thank thanks "
    "monday tuesday wednesday thursday friday saturday sunday january february march april may june "
    "july august september october november december enero febrero marzo abril mayo junio julio agosto "
    "septiembre octubre noviembre diciembre lunes martes miércoles jueves viernes sábado domingo "
    "street avenue road calle avenida plaza méxico mexico españa spain usa uk london madrid "
    "hola hello hi dear name nombre fecha dirección teléfono estimado estimada".split()
)


def looks_like_name(span: str) -> bool:
    words = [w for w in re.split(r"\s+", span.strip()) if w]
    if not words:
        return False
    core = [w for w in words if not re.fullmatch(PARTICLE, w) and not re.fullmatch(HONOR, w)]
    if len(core) < 2:
        return False
    for w in core:
        if not (re.fullmatch(CAPW, w) or re.fullmatch(INITIAL, w)):
            return False
        if re.fullmatch(r"X{2,}\w*|\w*X{3,}", w):  # CFPB redaction tokens are not names
            return False
        if w.lower().strip(".") in NOT_NAMES:
            return False
    return True


@dataclass(frozen=True)
class Rule:
    entity: str
    pattern: str
    score: float = 0.6
    group: int = 0
    flags: int = 0
    validate: Callable[[str], bool] | None = None  # the matched text must pass it


def _rules(
    entity: str, patterns, validate: Callable[[str], bool] | None = None, group: int = 0
) -> tuple[Rule, ...]:
    return tuple(Rule(entity, p, group=group, validate=validate) for p in patterns)


RULES = (
    # The floor: what the repository's own PII check (`data/pii.py`) refuses.
    Rule("CARD", pii.CARD_CANDIDATE.pattern, 0.95, validate=_luhn_card),
    Rule("EMAIL", pii.EMAIL.pattern, 0.95),
    Rule("PHONE", pii.PHONE.pattern, 0.7),
    Rule("PHONE", _PHONE_INTL, 0.6),
    Rule("SSN", pii.SSN.pattern, 0.85),
    Rule("ACCOUNT", _ACCOUNT_EN, group=1, flags=re.I),
    Rule("ACCOUNT", _ACCOUNT_ES, group=1, flags=re.I),
    Rule("PERSON", _INTRO_EN, 0.8, group=1),
    Rule("PERSON", _INTRO_ES, 0.8, group=1),
    Rule("ADDRESS", _STREET_EN, 0.7),
    Rule("ADDRESS", _STREET_ES, 0.7),
    # Shapes with a check or a context word, written from the dev half of the independent set.
    *_rules("PHONE", (PHONE_INTL_ANY, PHONE_NATIONAL), _phone_ok),
    *_rules("PHONE", (PHONE_CTX,), _phone_ok, group=1),
    *_rules("CARD", (CARD_GROUPED, CARD_LAST4)),
    *_rules("CARD", (CARD_CTX,), group=1),
    *_rules("SSN", (SSN_CTX,), group=1),
    *_rules("SSN", (SSN_MASKED, CURP, RFC, IT_CF, UK_NINO, SE_PNR, FR_NIR)),
    *_rules("SSN", (DNI, NIE), _dni_ok),
    *_rules("SSN", (ID_CTX,), _many_digits, group=1),
    *_rules("ACCOUNT", (IBAN,), _iban_ok),
    *_rules("ACCOUNT", (BBAN_UK,)),
    *_rules("ACCOUNT", (ABA,), _aba_ok),
    *_rules("ACCOUNT", (CLABE,), _clabe_ok),
    *_rules("ACCOUNT", (ACCT_CTX,), group=1),
    *_rules("ADDRESS", ADDRESS_PATTERNS),
)


class RuleRecognizer(EntityRecognizer):
    """One regular expression, one entity type, optionally a check on the matched text."""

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
            if start < 0 or start == end:
                continue
            if self.rule.validate and not self.rule.validate(text[start:end]):
                continue
            found.append(RecognizerResult(self.rule.entity, start, end, self.rule.score))
        return found


class PersonRecognizer(SpacyRecognizer):
    """spaCy's person spans, repaired and filtered.

    The models run a name into the next line ("Sarah Lee\nAddress") or a possessive,
    and stop at a middle initial ("Erika S" + ". Matteotti"); a span that is not at least two
    name words, or holds a company or an X-only CFPB redaction, is dropped."""

    def analyze(self, text, entities, nlp_artifacts=None):
        out = []
        for r in super().analyze(text, entities, nlp_artifacts):
            cut = re.sub(r"['’]s$", "", re.split(r"\s*\n", text[r.start : r.end])[0])
            r = RecognizerResult(r.entity_type, r.start, r.start + len(cut), r.score)
            span = cut
            ok = looks_like_name(span)
            if not ok:
                tail = re.match(
                    rf"\.?(?:[ \t]+(?:{PARTICLE}[ \t]+)?{NAMEPART}){{1,2}}", text[r.end :]
                )
                if re.search(rf"(?:^|\s)[{UP}]$", span) and tail:
                    r = RecognizerResult(r.entity_type, r.start, r.end + tail.end(), r.score)
                    ok = looks_like_name(text[r.start : r.end])
            if not ok:
                continue
            lead = text[max(0, r.start - 8) : r.start]
            honorific = re.search(rf"{HONOR}\s+$", lead)
            if honorific:
                r = RecognizerResult(
                    r.entity_type, r.start - (len(lead) - honorific.start()), r.end, r.score
                )
            out.append(r)
        return out


class ContextNameRecognizer(RuleRecognizer):
    """A name after a label, greeting, sign-off or introduction. The captured span must look like
    a name, or be one capitalized word when `lone_ok` (a first name after "Dear")."""

    def __init__(self, pattern: str, language: str, lone_ok: bool = True):
        super().__init__(Rule("PERSON", pattern, 0.75, group=1, flags=re.M), language)
        self.lone_ok = lone_ok

    def analyze(self, text, entities, nlp_artifacts=None):
        out = []
        for r in super().analyze(text, entities, nlp_artifacts):
            span = re.sub(r"['’]s$", "", text[r.start : r.end]).rstrip(".")
            lone = (
                self.lone_ok
                and re.fullmatch(CAPW, span)
                and span.lower() not in NOT_NAMES
                and len(span) > 2
                and not re.fullmatch(r"X{2,}\w*", span)
            )
            if looks_like_name(span) or lone:
                out.append(RecognizerResult("PERSON", r.start, r.start + len(span), r.score))
        return out


def propagate_names(text: str, results: list[RecognizerResult]) -> list[RecognizerResult]:
    """Mask every other occurrence of a found name and of its parts (first, last name)."""
    names = {text[r.start : r.end] for r in results if r.entity_type == "PERSON"}
    lower = set(re.findall(rf"(?<![{L}])[a-zà-ÿ][{L}]+", text))
    parts = set()
    for n in names:
        parts.add(n)
        if not looks_like_name(n):
            continue
        for w in re.split(r"\s+", n):
            w = w.strip(".")
            if (
                re.fullmatch(CAPW, w)
                and len(w) > 2
                and w.lower() not in NOT_NAMES
                and w.lower() not in lower
                and not re.fullmatch(HONOR, w)
            ):
                parts.add(w)
    if not parts:
        return results
    covered = [(r.start, r.end) for r in results]
    extra = []
    rx = re.compile(
        r"(?<![\w])(?:"
        + "|".join(re.escape(p) for p in sorted(parts, key=len, reverse=True))
        + r")(?![\w])"
    )
    for m in rx.finditer(text):
        s, e = m.span()
        if any(a <= s and e <= b for a, b in covered):
            continue
        extra.append(RecognizerResult("PERSON", s, e, 0.6))
    return results + extra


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
    def __init__(self, gliner: bool = False):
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
                registry.add_recognizer(RuleRecognizer(rule, lang))
            registry.add_recognizer(
                PersonRecognizer(supported_language=lang, supported_entities=["PERSON"])
            )
            # First name, middle initial, last name is a name whatever spaCy says.
            registry.add_recognizer(
                ContextNameRecognizer(
                    rf"(?<![\w])({CAPW}[ \t]+{INITIAL}[ \t]+(?:{PARTICLE}[ \t]+)?{CAPW})(?![\w])",
                    lang,
                    lone_ok=False,
                )
            )
            for pattern in CONTEXT_NAME_PATTERNS:
                registry.add_recognizer(ContextNameRecognizer(pattern, lang))
            if gliner:
                from triage_copilot.privacy import gliner as G

                # Beside the rules, never instead of them: a span either finds is masked.
                registry.add_recognizer(G.recognizer(lang, frozenset(NOT_NAMES)))
        self.gliner = gliner
        self.analyzer = AnalyzerEngine(
            registry=registry, nlp_engine=nlp, supported_languages=list(LANGUAGES)
        )
        self.anonymizer = AnonymizerEngine()
        self.operators = {e: OperatorConfig("replace", {"new_value": f"[{e}]"}) for e in ENTITIES}

    def detect(self, text: str, language: str) -> list[RecognizerResult]:
        found = self.analyzer.analyze(
            text=text, language=language, entities=list(ENTITIES), score_threshold=0.3
        )
        return propagate_names(text, found)

    def mask(self, text: str, language: str | None = None) -> Masked:
        language = language or detect_language(text)
        found = self.detect(text, language)
        if not found:
            return Masked(text, {}, language)
        out = self.anonymizer.anonymize(text=text, analyzer_results=found, operators=self.operators)
        counts = Counter(item.entity_type for item in out.items)
        spans = tuple(sorted((r.entity_type, r.start, r.end) for r in found))
        return Masked(out.text, dict(counts), language, spans)


@lru_cache(maxsize=2)
def _masker(gliner: bool) -> Masker:
    return Masker(gliner)


def get_masker(gliner: bool | None = None) -> Masker:
    """The shared masker. GLiNER joins the rules only when asked: `gliner=True`, or the
    `TRIAGE_GLINER` setting when `gliner` is None. The public demo passes False."""
    from triage_copilot.privacy import gliner as G

    return _masker(G.enabled() if gliner is None else gliner)
