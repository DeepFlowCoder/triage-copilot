"""HTTP side of the Bandeja: the static page, its data, the optional team log file, Calidad.

The page is plain HTML, CSS and JS served as files; it holds no per-visitor session, which would
keep a connection open and the Cloud Run instance billed.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from triage_copilot.demo import app as A
from triage_copilot.demo import limits
from triage_copilot.demo import pages as P
from triage_copilot.demo import texts as T
from triage_copilot.demo.bandeja import (
    EXAMPLES_LOG,
    MAX_ENTRIES_PER_POST,
    STATIC,
    Bandeja,
    LogError,
    read_log,
)

NO_FILE = "the team log file is not active; the log stays in the browser"


class LogBody(BaseModel):
    log: list[dict] = Field(max_length=20_000)


class EntriesBody(BaseModel):
    entries: list[dict] = Field(max_length=MAX_ENTRIES_PER_POST)


class NewBody(BaseModel):
    text: str = Field(max_length=A.MAX_PASTE_CHARS * 4)


def mount(app: FastAPI, demo: A.Demo, review_log: Path | None, bandeja: Bandeja | None = None):
    bandeja = bandeja or Bandeja(cascade_loader=demo.cascade)
    api = APIRouter(prefix="/api")
    write_lock = threading.Lock()

    def valid(entries: list[dict]) -> list[dict]:
        try:
            return bandeja.check_log(entries)
        except LogError as e:
            raise HTTPException(422, str(e)) from None

    @app.get("/bandeja", include_in_schema=False)
    def page() -> HTMLResponse:
        return HTMLResponse(P.bandeja_page(P.LIVE))

    @api.get("/bandeja/config")
    def config() -> dict:
        return {
            **bandeja.settings(),
            "storage": "file" if review_log else "browser",
            "live": demo.settings.live_key,
            "privacy": {"notice": T.PII_NOTICE, "terms_url": T.GEMINI_TERMS_URL},
            "limits": {
                "per_visitor_per_day": limits.PER_VISITOR_PER_DAY,
                "total_per_day": limits.TOTAL_PER_DAY,
                "min_chars": A.MIN_PASTE_CHARS,
                "max_chars": A.MAX_PASTE_CHARS,
            },
        }

    @api.get("/bandeja/complaints")
    def complaints() -> list[dict]:
        return bandeja.listing()

    @api.get("/bandeja/complaints/{complaint_id}")
    def complaint(complaint_id: int) -> dict:
        found = bandeja.detail(complaint_id)
        if found is None:
            raise HTTPException(404, "no such complaint")
        return found

    @api.get("/bandeja/examples")
    def examples() -> list[dict]:
        return read_log(EXAMPLES_LOG)

    @api.get("/bandeja/log")
    def read_team_log() -> list[dict]:
        if review_log is None:
            raise HTTPException(
                404, "the team log file is not active; the log stays in the browser"
            )
        return read_log(review_log)

    @api.post("/bandeja/log")
    def append_team_log(body: EntriesBody) -> list[dict]:
        if review_log is None:
            raise HTTPException(
                404, "the team log file is not active; the log stays in the browser"
            )
        entries = valid(body.entries)
        with write_lock:
            review_log.parent.mkdir(parents=True, exist_ok=True)
            with review_log.open("a", encoding="utf-8") as f:
                for e in entries:
                    f.write(json.dumps(e, ensure_ascii=False) + "\n")
            return read_log(review_log)

    @api.post("/bandeja/export")
    def export(body: LogBody) -> dict[str, str]:
        return bandeja.export(valid(body.log))

    @api.post("/quality")
    def quality(body: LogBody) -> dict:
        try:
            return bandeja.quality(valid(body.log))
        except LogError as e:
            raise HTTPException(422, str(e)) from None

    @api.post("/bandeja/new")
    def new_complaint(body: NewBody, request: Request) -> dict:
        text = body.text.strip()
        text, masked, refused = demo.prepare(text)
        if refused:
            raise HTTPException(422, refused)
        mask_notice = T.mask_summary(masked) + " " if masked and masked.counts else ""
        pred = demo.cascade().predict([text])
        label, confidence = pred.labels[0], float(pred.confidence[0])
        result, reason = demo.try_live(text, A.client_ip(request))
        out = {
            "text": text,
            "label": label,
            "confidence": round(confidence, 4),
            "source": "local",
            "team": bandeja.routing["team_of"][label],
            "notice": mask_notice,
            "reply": None,
            "claims": [],
            "sources": {},
        }
        if result is None:
            out["notice"] = f"{mask_notice}{reason} Muestro solo el resultado del modelo local."
            return out
        if result.label not in bandeja.routing["team_of"]:
            # No valid LLM label: the answer, its source and its confidence are the local ones.
            return {
                **out,
                "reply": result.reply,
                "claims": result.claims,
                "sources": result.sources,
            }
        return {
            **out,
            "label": result.label,
            "confidence": round(result.confidence, 4),
            "source": result.source,
            "team": bandeja.routing["team_of"][result.label],
            "reply": result.reply,
            "claims": result.claims,
            "sources": result.sources,
        }

    app.include_router(api)
    app.mount("/bandeja/assets", StaticFiles(directory=STATIC), name="bandeja-assets")
