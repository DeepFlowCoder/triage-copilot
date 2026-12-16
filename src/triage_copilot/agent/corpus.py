"""The three retrieval sources and the ids a draft cites.

Ids are `case:<complaint id>`, `reg_e:<section>[(paragraph)]` and `policy:<section>`. A draft may
cite only ids that exist here and that a tool returned during the same run.
"""

from __future__ import annotations

import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path

from triage_copilot.evals.config import DATA

CORPUS_DIR = DATA / "corpus"
REG_E_JSONL = CORPUS_DIR / "reg_e.jsonl"
POLICY_MD = CORPUS_DIR / "payco_policy.md"
CASES_JSONL = CORPUS_DIR / "cases.jsonl"
ECFR_URL = "https://www.ecfr.gov/api/versioner/v1/full/{date}/title-12.xml?part=1005"
# The eCFR serves a part only as of a date; fixed so the committed text is reproducible.
ECFR_DATE = "2026-12-01"

CASE, REG_E, POLICY = "case", "reg_e", "policy"
KINDS = (CASE, REG_E, POLICY)


@dataclass(frozen=True)
class Doc:
    id: str
    kind: str
    title: str
    text: str
    meta: dict


def read_docs(path: Path) -> list[Doc]:
    if not path.exists():
        return []
    return [Doc(**json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines()]


def write_docs(path: Path, docs: list[Doc]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for d in docs:
            f.write(json.dumps(asdict(d), ensure_ascii=False, sort_keys=True) + "\n")


_PARAGRAPH = re.compile(r"^\(([a-z])\)\s")


def _text(el: ET.Element) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


MAX_CHUNK_CHARS = 5000


def _split(text: str) -> list[str]:
    """Cut a long paragraph at line breaks so one citation never points at pages of text."""
    parts, current = [], ""
    for line in text.split("\n"):
        if current and len(current) + len(line) > MAX_CHUNK_CHARS:
            parts.append(current)
            current = ""
        current = f"{current}\n{line}" if current else line
    return parts + [current]


def parse_reg_e(xml: str) -> list[Doc]:
    """One doc per top-level paragraph, (a), (b)..., of each section of 12 CFR part 1005.

    A section with no lettered paragraphs is one doc. Appendices and the official
    interpretations are left out.
    """
    root = ET.fromstring(xml)
    docs = []
    for sec in root.iter("DIV8"):
        number = sec.get("N")
        head = _text(sec.find("HEAD")).removeprefix("§").strip()
        title = head.split(" ", 1)[1].rstrip(".") if " " in head else head
        paras = [_text(p) for p in sec.findall("P")]
        # Top-level letters run (a), (b), (c)...; any other "(i)" or "(v)" is a nested list item
        # and stays inside the paragraph before it.
        merged: dict[str, list[str]] = {}
        current = ""
        for p in paras:
            m = _PARAGRAPH.match(p)
            if m and m.group(1) == (chr(ord(current) + 1) if current else "a"):
                current = m.group(1)
                merged[current] = [p]
            else:
                merged.setdefault(current, []).append(p)
        if not merged:
            continue
        for letter, ps in merged.items():
            suffix = f"({letter})" if letter else ""
            for part, text in enumerate(_split("\n".join(ps)), 1):
                tail = f"#{part}" if part > 1 or len(text) < len("\n".join(ps)) else ""
                docs.append(
                    Doc(
                        id=f"{REG_E}:{number}{suffix}{tail}",
                        kind=REG_E,
                        title=f"12 CFR {number}{suffix} {title}",
                        text=text,
                        meta={"section": number, "paragraph": letter, "ecfr_date": ECFR_DATE},
                    )
                )
    return docs


def fetch_reg_e() -> list[Doc]:
    req = urllib.request.Request(
        ECFR_URL.format(date=ECFR_DATE), headers={"Accept-Encoding": "gzip"}
    )
    import gzip

    with urllib.request.urlopen(req, timeout=120) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return parse_reg_e(raw.decode("utf-8"))


def parse_policy(markdown: str) -> list[Doc]:
    """Split the PayCo policy at its `## <id> <title>` headings; the id is the first token."""
    docs = []
    for block in re.split(r"^## ", markdown, flags=re.MULTILINE)[1:]:
        head, _, body = block.partition("\n")
        pid, _, title = head.partition(" ")
        docs.append(
            Doc(
                id=f"{POLICY}:{pid}",
                kind=POLICY,
                title=f"PayCo support policy {pid} {title.strip()}",
                text=body.strip(),
                meta={"synthetic": True},
            )
        )
    return docs


def load_static() -> list[Doc]:
    """Regulation and policy docs, both committed."""
    return read_docs(REG_E_JSONL) + parse_policy(POLICY_MD.read_text(encoding="utf-8"))


def case_doc(rec: dict) -> Doc:
    outcome = rec["company_response"]
    return Doc(
        id=f"{CASE}:{rec['id']}",
        kind=CASE,
        title=f"{rec['label']} / {outcome}",
        text=rec["narrative"],
        meta={
            "label": rec["label"],
            "company_response": outcome,
            "company": rec.get("company", ""),
            "date_received": rec["date_received"],
        },
    )
