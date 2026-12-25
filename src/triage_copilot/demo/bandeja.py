"""The Bandeja: an inbox where a company's own staff manage complaints and correct the model.

Everything the page changes is one line of a correction log, `{id, field, before, after, reviewer,
at}`. The server never holds a person's state: the page keeps the log in the browser, or posts it
to a file when the app is started with a review log. From the log this module derives the files the
repository already reads (`data/gold_review.jsonl`, `data/judge_ratings.jsonl`) and a documented
`data/translation_review.jsonl`, and recomputes quality with the same code the evals use, so no
model is called and nothing costs money.

The page keeps no server-side session: a held connection per visitor would keep a Cloud Run
instance billed.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from triage_copilot.agent import corpus as C
from triage_copilot.agent.verdicts import agreement, faithful
from triage_copilot.demo.categories import NAMES_ES
from triage_copilot.evals import config as EC
from triage_copilot.evals import metrics as M
from triage_copilot.evals.config import STRONG_VOTERS
from triage_copilot.evals.sets import ReviewError, load_set, parse_review

ROUTING = EC.ROOT / "config" / "routing.yaml"
EXAMPLES_LOG = EC.DATA / "bandeja_examples.jsonl"
STATIC = Path(__file__).parent / "static" / "bandeja"

STATUSES = ("Nueva", "En revisión", "Respondida", "Cerrada")
# What the CFPB publishes as the company's response once a complaint is closed.
OUTCOMES = (
    "Closed with explanation",
    "Closed with monetary relief",
    "Closed with non-monetary relief",
)
NO_DECISION = "no_decision"
TRANSLATION = ("fine", "wrong")
DRAFT_DECISIONS = ("approved", "rejected")
MAX_ENTRIES_PER_POST = 200
MAX_VALUE_BYTES = 12_000
QUALITY_CACHE_SIZE = 32

_NEW_ID = re.compile(r"^N-[a-z0-9]{1,16}$")
_FIELD = re.compile(
    r"^(status|final_label|translation|outcome|complaint|claim:[\w.-]{1,40}:\d{1,2}|draft:[\w.-]{1,40})$"
)


class LogError(ValueError):
    """A correction-log line that the page could not have written."""


def load_routing(path: Path = ROUTING) -> dict:
    """The teams and the label guide, refused unless they cover exactly the 12 categories."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    labels = EC.labels()
    team_of: dict[str, str] = {}
    for team, members in raw["teams"].items():
        for label in members:
            if label in team_of:
                raise ValueError(f"{path.name}: {label!r} is under {team_of[label]} and {team}")
            team_of[label] = team
    for name, covered in (("teams", set(team_of)), ("guide", set(raw["guide"]))):
        if covered != set(labels):
            missing, extra = sorted(set(labels) - covered), sorted(covered - set(labels))
            raise ValueError(f"{path.name} {name}: missing {missing}, unknown {extra}")
    return {"team_of": team_of, "teams": list(raw["teams"]), "guide": dict(raw["guide"])}


def _read(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x]


def read_log(path: Path) -> list[dict]:
    return _read(path) if path.exists() else []


@dataclass
class Bandeja:
    """The read-only side: complaints, drafts and what a log means; built once per app."""

    data: Path = EC.DATA
    results: Path = EC.RESULTS
    routing_path: Path = ROUTING
    cascade_loader: object = None  # () -> TriageModel; the committed cascade when None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _quality_lock: threading.Lock = field(default_factory=threading.Lock)
    _quality_cache: OrderedDict = field(default_factory=OrderedDict)
    _complaints: dict[int, dict] | None = None
    _drafts: dict[int, list[dict]] | None = None
    _docs: dict[str, C.Doc] | None = None
    _published: dict[int, str] | None = None
    _answers: dict[str, dict] | None = None

    def __post_init__(self):
        self.routing = load_routing(self.routing_path)
        self.labels = EC.labels()

    # -- data ---------------------------------------------------------------------------------

    def complaints(self) -> dict[int, dict]:
        with self._lock:
            if self._complaints is None:
                self._complaints = self._build_complaints()
            return self._complaints

    def _build_complaints(self) -> dict[int, dict]:
        from triage_copilot.cascade import model as CM

        gold = _read(self.data / "gold_candidates.jsonl")
        mirror = {r["id"]: r["narrative"] for r in _read(self.data / "gold_es.jsonl")}
        flags = {r["id"]: r for r in _read(self.results / "gold_flags.jsonl")}
        summary = json.loads((self.results / "summary.json").read_text(encoding="utf-8"))
        votes = {
            m: summary["models"][m]["gold"]["predictions"]
            for m in STRONG_VOTERS
            if m in summary["models"]
        }
        cascade = (self.cascade_loader or CM.load)()
        prediction = cascade.predict([r["narrative"] for r in gold])
        out = {}
        for r, label, conf in zip(gold, prediction.labels, prediction.confidence, strict=True):
            flag = flags.get(r["id"])
            out[r["id"]] = {
                "id": r["id"],
                "date": r["date_received"],
                "company": r["company"],
                "sub_product": r["sub_product"],
                "text": r["narrative"],
                "text_es": mirror[r["id"]],
                "cfpb_label": r["label"],
                "company_response": r["company_response"],
                "local_label": label,
                "local_confidence": round(float(conf), 4),
                "team": self.routing["team_of"][label],
                "flagged": flag is not None,
                "flag_reason": flag["reason"] if flag else None,
                "votes": flag["votes"]
                if flag
                else {m: v.get(str(r["id"])) for m, v in votes.items()},
            }
        return out

    def _doc(self, doc_id: str) -> C.Doc | None:
        with self._lock:
            if self._docs is None:
                docs = C.read_docs(self.data / "corpus" / "cases.jsonl") + C.read_docs(
                    self.data / "corpus" / "reg_e.jsonl"
                )
                policy = self.data / "corpus" / "payco_policy.md"
                docs += C.parse_policy(policy.read_text(encoding="utf-8"))
                self._docs = {d.id: d for d in docs}
            return self._docs.get(doc_id)

    def draft_rows(self) -> list[dict]:
        with self._lock:
            if self._drafts is None:
                rows = _read(self.results / "agent" / "drafts.jsonl")
                self._drafts = {}
                for r in rows:
                    self._drafts.setdefault(r["id"], []).append(r)
            return [r for rows in self._drafts.values() for r in rows]

    def drafts_of(self, complaint_id: int) -> list[dict]:
        self.draft_rows()
        c = self.complaints()[complaint_id]
        shown = []
        for r in sorted(self._drafts.get(complaint_id, []), key=lambda r: r["model"]):
            draft = r.get("draft")
            if not draft:
                continue
            complaint_text = c["text_es"] if draft["language"] == "es" else c["text"]
            claims = []
            for claim in draft["claims"]:
                cites = []
                for cite in claim["cites"]:
                    if cite == "complaint":
                        cites.append({"id": cite, "title": "La queja", "text": complaint_text})
                        continue
                    doc = self._doc(cite)
                    cites.append(
                        {
                            "id": cite,
                            "title": doc.title if doc else cite,
                            "text": doc.text if doc else "",
                        }
                    )
                claims.append({"text": claim["text"], "cites": cites})
            judges = [("judge", "verdict"), ("cross_judge", "cross_verdict")]
            verdicts = [
                {"judge": r[j], "supported": r[v]["supported"], "notes": r[v]["notes"]}
                for j, v in judges
                if r.get(v)
            ]
            shown.append(
                {
                    "model": r["model"],
                    "language": draft["language"],
                    "greeting": draft["greeting"],
                    "closing": draft["closing"],
                    "claims": claims,
                    "verdicts": verdicts,
                }
            )
        return shown

    def listing(self) -> list[dict]:
        keep = ("id", "date", "company", "cfpb_label", "local_label", "local_confidence", "team")
        self.draft_rows()
        return sorted(
            (
                {
                    **{k: c[k] for k in keep},
                    "flagged": c["flagged"],
                    "drafts": sum(1 for r in self._drafts.get(c["id"], []) if r.get("draft")),
                }
                for c in self.complaints().values()
            ),
            key=lambda c: (c["date"], c["id"]),
            reverse=True,
        )

    def detail(self, complaint_id: int) -> dict | None:
        c = self.complaints().get(complaint_id)
        return None if c is None else {**c, "drafts": self.drafts_of(complaint_id)}

    def settings(self) -> dict:
        return {
            "statuses": list(STATUSES),
            "outcomes": list(OUTCOMES),
            "labels": self.labels,
            "labels_es": dict(NAMES_ES),
            "teams": self.routing["teams"],
            "team_of": self.routing["team_of"],
            "guide": self.routing["guide"],
            "no_decision": NO_DECISION,
        }

    # -- the log ------------------------------------------------------------------------------

    def check_entry(self, e: object) -> dict:
        """One log line, or LogError. The page is the only writer, so anything else is refused."""
        if not isinstance(e, dict) or set(e) != {
            "id",
            "field",
            "before",
            "after",
            "reviewer",
            "at",
        }:
            raise LogError("each line needs exactly id, field, before, after, reviewer and at")
        cid, name, after = e["id"], e["field"], e["after"]
        if isinstance(cid, bool) or not (
            (isinstance(cid, int) and cid in self.complaints())
            or (isinstance(cid, str) and _NEW_ID.match(cid))
        ):
            raise LogError(f"id {cid!r} is not a gold candidate or a new complaint")
        if not isinstance(name, str) or not _FIELD.match(name):
            raise LogError(f"field {name!r} is not one the page writes")
        if name == "complaint" and not isinstance(cid, str):
            raise LogError("only a new complaint has a complaint field")
        kind = name.split(":")[0]
        allowed = {
            "status": lambda v: v in STATUSES,
            "final_label": lambda v: v is None or v in self.labels or v == NO_DECISION,
            "translation": lambda v: v is None or v in TRANSLATION,
            "outcome": lambda v: v is None or v in OUTCOMES,
            "claim": lambda v: v is None or isinstance(v, bool),
            "draft": lambda v: v is None or v in DRAFT_DECISIONS,
            "complaint": lambda v: isinstance(v, dict) and isinstance(v.get("text"), str),
        }[kind]
        if not allowed(after):
            raise LogError(f"{name}: {after!r} is not a value the page writes")
        reviewer = e["reviewer"]
        if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 80:
            raise LogError("reviewer must be 1 to 80 characters")
        try:
            dt.datetime.fromisoformat(e["at"])
        except (TypeError, ValueError):
            raise LogError(f"at {e['at']!r} is not an ISO date and time") from None
        if len(json.dumps(e, ensure_ascii=False).encode()) > MAX_VALUE_BYTES:
            raise LogError("the line is too large")
        return e

    def check_log(self, log: object) -> list[dict]:
        if not isinstance(log, list) or len(log) > 20_000:
            raise LogError("the log must be a list")
        return [self.check_entry(e) for e in log]

    # -- files and quality --------------------------------------------------------------------

    @staticmethod
    def latest(log: list[dict]) -> dict[tuple, dict]:
        """The last line for each (complaint, field): the last decision wins."""
        return {(e["id"], e["field"]): e for e in log}

    def gold_review(self, log: list[dict]) -> list[dict]:
        cfpb = {i: c["cfpb_label"] for i, c in self.complaints().items()}
        rows = []
        for (cid, name), e in sorted(self.latest(log).items(), key=lambda kv: str(kv[0])):
            if name != "final_label" or not isinstance(cid, int) or e["after"] is None:
                continue
            if e["after"] == NO_DECISION:
                rows.append({"id": cid, "decision": "drop"})
            elif e["after"] == cfpb[cid]:
                rows.append({"id": cid, "decision": "keep"})
            else:
                rows.append({"id": cid, "decision": "relabel", "label": e["after"]})
        rows.sort(key=lambda r: r["id"])
        parse_review(rows)  # the exporter may never write a file the evals refuse
        return rows

    def judge_ratings(self, log: list[dict]) -> list[dict]:
        """A draft is rated once every one of its claims has a yes or no from the person."""
        latest = self.latest(log)
        rows = []
        for r in sorted(self.draft_rows(), key=lambda r: (r["id"], r["model"])):
            if not r.get("draft"):
                continue
            given = [
                latest.get((r["id"], f"claim:{r['model']}:{n}"))
                for n in range(1, len(r["draft"]["claims"]) + 1)
            ]
            if all(g is not None and isinstance(g["after"], bool) for g in given):
                rows.append(
                    {"id": r["id"], "model": r["model"], "faithful": all(g["after"] for g in given)}
                )
        return rows

    def translation_review(self, log: list[dict]) -> list[dict]:
        """No reviewer names: the docs say to commit this file to a public repository."""
        rows = [
            {"id": cid, "translation": e["after"], "at": e["at"]}
            for (cid, name), e in self.latest(log).items()
            if name == "translation" and isinstance(cid, int) and e["after"] is not None
        ]
        return sorted(rows, key=lambda r: r["id"])

    def export(self, log: list[dict]) -> dict[str, str]:
        def lines(rows):
            return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)

        return {
            "gold_review.jsonl": lines(self.gold_review(log)),
            "judge_ratings.jsonl": lines(self.judge_ratings(log)),
            "translation_review.jsonl": lines(self.translation_review(log)),
        }

    def _fixed(self) -> tuple[dict[int, str], dict[str, dict]]:
        """The published truth and every model's gold answers; neither depends on a log."""
        with self._lock:
            if self._published is None:
                path = self.results / "summary.json"
                summary = json.loads(path.read_text(encoding="utf-8"))
                self._answers = {
                    key: sets["gold"]["predictions"]
                    for key, sets in summary["models"].items()
                    if "gold" in sets and sets["gold"].get("sample") is None
                }
                self._published = {i.id: i.label for i in load_set("gold", self.data)}
        answers = {
            **self._answers,
            "local-cascade": {str(i): c["local_label"] for i, c in self.complaints().items()},
        }
        return self._published, answers

    def quality(self, log: list[dict]) -> dict:
        """Gold accuracy per model on the reviewed truth, and person-judge agreement.

        Reads the answers already in results/summary.json and the judge verdicts in
        results/agent/drafts.jsonl; no model is called. One call costs about 0.4 s of CPU on the
        single instance, so the result is kept by the hash of the log: the inputs besides the log
        are files that do not change while the process runs.
        """
        key = hashlib.sha256(json.dumps(log, sort_keys=True).encode()).hexdigest()
        with self._quality_lock:
            if key in self._quality_cache:
                self._quality_cache.move_to_end(key)
                return self._quality_cache[key]
        result = self._quality(log)
        with self._quality_lock:
            self._quality_cache[key] = result
            while len(self._quality_cache) > QUALITY_CACHE_SIZE:
                self._quality_cache.popitem(last=False)
        return result

    def _quality(self, log: list[dict]) -> dict:
        try:
            review = parse_review(self.gold_review(log))
            reviewed = {i.id: i.label for i in load_set("gold", self.data, review)}
        except ReviewError as e:
            raise LogError(str(e)) from None
        published, answers = self._fixed()

        def accuracy(truth: dict[int, str], predictions: dict[str, str | None]) -> dict:
            ids = sorted(truth)
            t = [truth[i] for i in ids]
            p = [predictions.get(str(i)) for i in ids]
            return {"value": M.accuracy(t, p)}

        def interval(truth: dict[int, str], predictions: dict[str, str | None]) -> dict:
            ids = sorted(truth)
            t = [truth[i] for i in ids]
            p = [predictions.get(str(i)) for i in ids]
            lo, hi = M.bootstrap(
                lambda idx: M.accuracy([t[i] for i in idx], [p[i] for i in idx]), len(ids)
            )
            return {"value": M.accuracy(t, p), "low": lo, "high": hi}

        models = []
        for key, predictions in sorted(answers.items()):
            name, protocol, prompt = EC.split_row(key)
            models.append(
                {
                    "model": name,
                    "protocol": protocol,
                    "prompt": prompt,
                    "published": accuracy(published, predictions),
                    "reviewed": interval(reviewed, predictions),
                }
            )
        ratings = {(r["id"], r["model"]): r["faithful"] for r in self.judge_ratings(log)}
        return {
            "n_gold": len(reviewed),
            "n_published": len(published),
            "decisions": len(review),
            "models": models,
            "agreement": agreement(self.draft_rows(), ratings),
            "judge_drafts": len([r for r in self.draft_rows() if faithful(r) is not None]),
        }
