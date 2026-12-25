"""The public app: FastAPI serving the pages (Probar, Evals, ROI, Bandeja) and their API."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from triage_copilot.cascade import model as M
from triage_copilot.data.pii import find_pii
from triage_copilot.demo import categories as CAT
from triage_copilot.demo import examples as EX
from triage_copilot.demo import pages as P
from triage_copilot.demo import texts as T
from triage_copilot.demo.hardening import Hardening
from triage_copilot.demo.limits import Limiter, MemoryUsage, visitor_id
from triage_copilot.evals import config as EC

if TYPE_CHECKING:
    from triage_copilot.demo.live import LiveResult
    from triage_copilot.privacy.mask import Masked

MIN_PASTE_CHARS, MAX_PASTE_CHARS = 30, 3000
# What Terraform stores in the secret until the owner adds the real key.
UNSET_KEY = "unset"
LIVE, PRECOMPUTED = "live", "precomputed"


@dataclass
class Settings:
    live_key: bool = False  # a Gemini key is configured
    limiter: Limiter = field(default_factory=lambda: Limiter(MemoryUsage()))
    salt: str = field(default_factory=lambda: secrets.token_hex(8))
    live_factory: object = None  # () -> LiveService, called once on the first live request
    masker: object = None  # (text) -> Masked; the Presidio masker when None
    # A file the Bandeja appends its correction log to; None keeps the log in each browser.
    review_log: Path | None = None

    @classmethod
    def from_environment(cls) -> Settings:
        project, dataset = os.environ.get("TRIAGE_BQ_PROJECT"), os.environ.get("TRIAGE_BQ_DATASET")
        salt = os.environ.get("VISITOR_SALT", "")
        limiter = Limiter(MemoryUsage())
        if project and dataset:
            if not salt:
                # A per-process salt would give a returning visitor a new id after every cold
                # start and on the second instance, and the BigQuery count would never apply.
                raise RuntimeError("VISITOR_SALT must be set when the usage store is BigQuery")
            from google.cloud import bigquery

            from triage_copilot.demo.bigquery import USAGE_TABLE, table_id
            from triage_copilot.demo.limits import BigQueryUsage

            limiter = Limiter(
                BigQueryUsage(
                    bigquery.Client(project=project), table_id(project, dataset, USAGE_TABLE)
                )
            )
        return cls(
            live_key=os.environ.get("GEMINI_API_KEY", "") not in ("", UNSET_KEY),
            limiter=limiter,
            salt=salt or secrets.token_hex(8),
            live_factory=_cloud_live_factory(project, dataset),
        )


def _cloud_live_factory(project: str | None, dataset: str | None):
    def make():
        from triage_copilot.agent.index import HybridIndex, load_index
        from triage_copilot.demo.live import LiveService

        index = load_index()
        if project and dataset:
            from google.cloud import bigquery

            from triage_copilot.demo.bigquery import BigQueryCases

            cases = sum(d.kind == "case" for d in index.docs)
            index = HybridIndex(
                index, BigQueryCases(bigquery.Client(project=project), project, dataset, cases)
            )
        return LiveService.from_environment(index)

    return make


def client_ip(request: Request | None) -> str:
    if request is None:
        return "unknown"
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        # Cloud Run appends the real client address last; earlier entries come from the client.
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


@dataclass
class Triage:
    """What the page shows for one complaint."""

    verdict: str
    reply: str
    sources: dict[str, str]
    meter: str
    cfpb: str | None = None  # an example's CFPB label, named beside the cascade's answer
    masking: str = ""  # what masking did to a pasted text, empty when it found nothing
    masked_text: str | None = None  # the text the models saw, present only when masking changed it
    notice: str = ""  # why the local model answered, or that no external model was called

    def as_json(self) -> dict:
        return {
            "verdict": self.verdict,
            "cfpb": self.cfpb,
            "masking": self.masking,
            "masked_text": self.masked_text,
            "notice": self.notice,
            "reply": self.reply,
            "sources": [{"id": i, "title": t} for i, t in self.sources.items()],
            "meter": self.meter,
        }


class Refused(ValueError):
    """A request no model may see, with the reason shown to the person."""


class Demo:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.examples = EX.load()
        self._live = None
        self._cascade = None

    def cascade(self) -> M.TriageModel:
        if self._cascade is None:
            self._cascade = M.load()
        return self._cascade

    def live(self):
        if self._live is None:
            self._live = self.settings.live_factory()
        return self._live

    def precomputed(self, example: dict) -> Triage:
        c = example["cascade"]
        return Triage(
            verdict=T.cascade_line(c["label"], c["confidence"], c["source"]),
            cfpb=CAT.display(example["true_label"]),
            reply=EX.reply_text(example),
            sources={i: s["title"] for i, s in example["sources"].items()},
            meter="Resultado precalculado: no hizo llamadas en vivo.",
        )

    def local_only(self, text: str, notice: str, masking: str, masked_text: str | None) -> Triage:
        pred = self.cascade().predict([text])
        return Triage(
            verdict=T.cascade_line(pred.labels[0], float(pred.confidence[0]), "local"),
            reply="El borrador con citas necesita el modo en vivo.",
            sources={},
            meter="Sin llamadas a modelos de pago: solo el modelo local.",
            masking=masking,
            masked_text=masked_text,
            notice=notice,
        )

    def run(
        self, example: int | None, pasted: str | None, mode: str, ip: str = "unknown"
    ) -> Triage:
        """A precomputed example when nothing is pasted, else the pasted text: masked, then the
        live agent within the limits, or the local cascade. Raises Refused before any model."""
        pasted = (pasted or "").strip()
        if not pasted:
            if example is None or not 0 <= example < len(self.examples):
                raise Refused("Elige una queja o pega una.")
            return self.precomputed(self.examples[example])
        text, masked, refused = self.prepare(pasted)
        if refused:
            raise Refused(refused)
        masking = T.mask_summary(masked)
        shown = text if masking else None
        if mode != LIVE:
            notice = "Modo precalculado: no se llama a ningún modelo externo."
            return self.local_only(text, notice, masking, shown)
        result, reason = self.try_live(text, ip)
        if result is None:
            # Local cascade on the pasted text: a reply drafted for another complaint would mislead.
            notice = f"{reason} Muestro solo el resultado del modelo local."
            return self.local_only(text, notice, masking, shown)
        return Triage(
            verdict=T.cascade_line(result.label, result.confidence, result.source),
            reply=result.reply,
            sources=dict(result.sources),
            meter=T.meter_line(result),
            masking=masking,
            masked_text=shown,
        )

    def prepare(self, pasted: str) -> tuple[str, Masked | None, str | None]:
        """The text to send on and what masking did to it, or a reason no model may see it."""
        if len(pasted) < MIN_PASTE_CHARS or len(pasted) > MAX_PASTE_CHARS:
            msg = f"La queja debe tener entre {MIN_PASTE_CHARS} y {MAX_PASTE_CHARS} caracteres."
            return pasted, None, msg
        # Imported here: Presidio and spaCy add about a second to every cold start otherwise.
        from triage_copilot.privacy.mask import get_masker

        masked = (self.settings.masker or get_masker(gliner=False).mask)(pasted)
        # Never weaker than refusing: whatever the old check still finds after masking stops here.
        if find_pii(masked.text):
            return pasted, None, T.PII_REFUSED
        return masked.text, masked, None

    def try_live(self, pasted: str, ip: str) -> tuple[LiveResult | None, str]:
        """The live result, or None with the reason the local model answers instead."""
        if not self.settings.live_key:
            return None, "El modo en vivo no está activo en esta instancia."
        decision = self.settings.limiter.take(visitor_id(ip, self.settings.salt))
        if not decision.allowed:
            return None, decision.reason
        try:
            result = self.live().run(pasted)
        except Exception as e:
            return None, f"El modo en vivo falló ({type(e).__name__})."
        if result.reply is None:
            return None, "El agente no produjo un borrador con citas y afirmaciones verificadas."
        return result, ""


class TriageBody(BaseModel):
    example: int | None = Field(None, ge=0)
    # Longer than the limit so Demo.prepare, not the schema, says why a long paste is refused.
    text: str | None = Field(None, max_length=MAX_PASTE_CHARS * 4)
    mode: Literal["precomputed", "live"] = PRECOMPUTED


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    demo = Demo(settings)
    app = FastAPI(title="Triage Copilot", docs_url=None, redoc_url=None)

    # Not /healthz: Cloud Run's front end answers some paths ending in z with its own 404 and
    # never passes them to the container.
    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "examples": len(demo.examples), "live": settings.live_key}

    @app.get("/api/examples")
    def list_examples() -> list[dict]:
        return [
            {"index": i, "id": e["id"], "language": e["language"], "label": e["true_label"]}
            for i, e in enumerate(demo.examples)
        ]

    @app.get("/api/examples/{index}")
    def get_example(index: int) -> dict:
        if not 0 <= index < len(demo.examples):
            raise HTTPException(404, "no such example")
        return demo.examples[index]

    @app.post("/api/triage")
    def triage(body: TriageBody, request: Request) -> dict:
        try:
            return demo.run(body.example, body.text, body.mode, client_ip(request)).as_json()
        except Refused as e:
            raise HTTPException(422, str(e)) from None

    @app.get("/", include_in_schema=False)
    def probar() -> HTMLResponse:
        return HTMLResponse(P.probar_page(demo.examples, P.LIVE))

    @app.get("/evals", include_in_schema=False)
    def evals() -> HTMLResponse:
        return HTMLResponse(P.evals_page(P.LIVE))

    @app.get("/roi", include_in_schema=False)
    def roi() -> HTMLResponse:
        return HTMLResponse(P.roi_page(P.LIVE))

    @app.get("/assets/cost_curve.png", include_in_schema=False)
    def cost_curve() -> FileResponse:
        return FileResponse(EC.RESULTS / "cost_curve.png")

    from triage_copilot.demo import bandeja_routes

    bandeja_routes.mount(app, demo, settings.review_log)
    app.mount("/assets", StaticFiles(directory=P.ASSETS), name="site-assets")
    app.add_middleware(Hardening)
    return app


def main(review_log: Path | None = None) -> None:
    import uvicorn

    from triage_copilot.demo import tracing

    tracing.configure(os.environ.get("TRIAGE_TRACE", "none"))
    settings = Settings.from_environment()
    settings.review_log = review_log
    uvicorn.run(create_app(settings), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))  # noqa: S104
