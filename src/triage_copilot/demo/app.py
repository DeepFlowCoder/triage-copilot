"""The public app: FastAPI for health and examples, Gradio for the page (Probar, Evals, ROI)."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import gradio as gr
from fastapi import FastAPI, HTTPException

from triage_copilot.cascade import model as M
from triage_copilot.cascade.router import SWEEP_JSON
from triage_copilot.data.pii import find_pii
from triage_copilot.demo import examples as EX
from triage_copilot.demo import roi as R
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
LIVE, PRECOMPUTED = "En vivo (Gemini gratuito)", "Precalculado"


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


def client_ip(request: gr.Request | None) -> str:
    if request is None:
        return "unknown"
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        # Cloud Run appends the real client address last; earlier entries come from the client.
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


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

    def example_names(self) -> list[str]:
        return [
            f"{i + 1:02d} · {e['true_label']} ({e['language']})"
            for i, e in enumerate(self.examples)
        ]

    def find_example(self, name: str) -> dict | None:
        names = self.example_names()
        return self.examples[names.index(name)] if name in names else None

    def precomputed(self, example: dict, notice: str = "") -> tuple[str, str, str, str]:
        c = example["cascade"]
        verdict = T.cascade_line(c["label"], c["confidence"], c["source"])
        verdict += f"\n\nEtiqueta de la CFPB: **{example['true_label']}**."
        sources = "\n".join(f"- `{i}`: {s['title']}" for i, s in example["sources"].items())
        meter = "Resultado precalculado: no hizo llamadas en vivo."
        return (notice + verdict).strip(), EX.reply_text(example), sources, meter

    def local_only(self, text: str, notice: str) -> tuple[str, str, str, str]:
        pred = self.cascade().predict([text])
        verdict = T.cascade_line(pred.labels[0], float(pred.confidence[0]), "local")
        return (
            f"{notice}\n\n{verdict}".strip(),
            "El borrador con citas necesita el modo en vivo.",
            "",
            "Sin llamadas a modelos de pago: solo el modelo local.",
        )

    def run(self, example_name: str, pasted: str, mode: str, request: gr.Request | None = None):
        pasted = (pasted or "").strip()
        example = self.find_example(example_name)
        if not pasted:
            if example is None:
                return "Elige una queja o pega una.", "", "", ""
            return self.precomputed(example)
        pasted, masked, refused = self.prepare(pasted)
        if refused:
            return refused, "", "", ""
        mask_notice = T.mask_notice(masked)
        if mode != LIVE:
            return self.local_only(
                pasted,
                mask_notice + "Modo precalculado: no se llama a ningún modelo externo.",
            )
        result, reason = self.try_live(pasted, client_ip(request))
        if result is None:
            return self._fallback(pasted, mask_notice + reason)
        return (
            mask_notice + T.cascade_line(result.label, result.confidence, result.source),
            result.reply,
            "\n".join(f"- `{i}`: {t}" for i, t in result.sources.items()),
            T.meter_line(result),
        )

    def prepare(self, pasted: str) -> tuple[str, Masked | None, str | None]:
        """The text to send on and what masking did to it, or a reason no model may see it."""
        if len(pasted) < MIN_PASTE_CHARS or len(pasted) > MAX_PASTE_CHARS:
            msg = f"La queja debe tener entre {MIN_PASTE_CHARS} y {MAX_PASTE_CHARS} caracteres."
            return pasted, None, msg
        # Imported here: Presidio and spaCy add about a second to every cold start otherwise.
        from triage_copilot.privacy.mask import get_masker

        masked = (self.settings.masker or get_masker().mask)(pasted)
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

    def _fallback(self, pasted: str, reason: str):
        """Local cascade on the pasted text: a reply drafted for another complaint would mislead."""
        return self.local_only(pasted, f"{reason} Muestro solo el resultado del modelo local.")


def _evals_tab() -> None:
    gr.Markdown(T.EVALS_INTRO)
    gr.Markdown((EC.RESULTS / "table.md").read_text(encoding="utf-8"))
    gr.Markdown("### Cascada: cobertura y exactitud según el umbral (999 quejas de validación)")
    sweep = json.loads(SWEEP_JSON.read_text(encoding="utf-8"))
    rows = [
        {"umbral": p["threshold"], "serie": "exactitud", "valor": p["accuracy"]}
        for p in sweep["points"]
    ] + [
        {"umbral": p["threshold"], "serie": "cobertura local", "valor": p["coverage"]}
        for p in sweep["points"]
    ]
    import pandas as pd

    gr.LinePlot(pd.DataFrame(rows), x="umbral", y="valor", color="serie", height=300)
    gr.Markdown("### Costo por 1,000 quejas frente a exactitud")
    gr.Image(str(EC.RESULTS / "cost_curve.png"), show_label=False, interactive=False)
    gr.Markdown((EC.RESULTS / "agent" / "table.md").read_text(encoding="utf-8"))


def _roi_tab() -> None:
    d = R.Assumptions()
    gr.Markdown(T.ROI_INTRO)
    with gr.Row():
        with gr.Column():
            n = gr.Number(d.complaints_per_month, label="Quejas por mes", minimum=0)
            m = gr.Number(
                d.minutes_per_manual_triage, label="Minutos por clasificación manual", minimum=0
            )
            h = gr.Number(d.hourly_cost_usd, label="Costo por hora de una persona (US$)", minimum=0)
            rv = gr.Number(
                d.minutes_per_review, label="Minutos de revisión por queja automatizada", minimum=0
            )
            sh = gr.Slider(
                0, 1, d.local_share, step=0.05, label="Parte que responde el modelo local"
            )
            lc = gr.Number(d.llm_cost_per_1000_usd, label="US$ por 1,000 quejas al LLM", minimum=0)
        out = gr.Markdown(T.roi_text(R.compute(d)))

    def calc(*values):
        try:
            return T.roi_text(R.compute(R.Assumptions(*values)))
        except (ValueError, TypeError) as e:
            return f"Revisa los supuestos: {e}"

    inputs = [n, m, h, rv, sh, lc]
    for box in inputs:
        box.change(calc, inputs, out)
    gr.Button("Calcular").click(calc, inputs, out)


def build_blocks(demo: Demo) -> gr.Blocks:
    with gr.Blocks(title="Triage Copilot") as page:
        gr.Markdown(T.HEADER + "\n\n" + T.BANDEJA_LINK)
        with gr.Tabs():
            with gr.Tab("Probar"):
                gr.Markdown(T.PROBAR_INTRO)
                names = demo.example_names()
                example = gr.Dropdown(names, value=names[0], label="Queja real precalculada")
                shown = gr.Textbox(
                    demo.examples[0]["complaint"],
                    label="Texto de la queja",
                    lines=6,
                    interactive=False,
                )
                pasted = gr.Textbox(
                    label="O pega una queja", lines=4, placeholder="Texto en inglés o español"
                )
                gr.Markdown(T.PII_NOTICE)
                mode = gr.Radio([PRECOMPUTED, LIVE], value=PRECOMPUTED, label="Modo")
                go = gr.Button("Clasificar y redactar", variant="primary")
                verdict = gr.Markdown(label="Cascada")
                reply = gr.Textbox(
                    label="Borrador de respuesta con citas", lines=8, interactive=False
                )
                sources = gr.Markdown()
                meter = gr.Markdown()
                example.change(
                    lambda n: demo.find_example(n)["complaint"] if demo.find_example(n) else "",
                    example,
                    shown,
                )
                go.click(demo.run, [example, pasted, mode], [verdict, reply, sources, meter])
            with gr.Tab("Evals"):
                _evals_tab()
            with gr.Tab("ROI"):
                _roi_tab()
    return page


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

    from triage_copilot.demo import bandeja_routes

    # Before the Gradio mount at "/", which would otherwise answer every path.
    bandeja_routes.mount(app, demo, settings.review_log)
    app.add_middleware(Hardening)
    return gr.mount_gradio_app(app, build_blocks(demo), path="/")


def main(review_log: Path | None = None) -> None:
    import uvicorn

    from triage_copilot.demo import tracing

    tracing.configure(os.environ.get("TRIAGE_TRACE", "none"))
    settings = Settings.from_environment()
    settings.review_log = review_log
    uvicorn.run(create_app(settings), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))  # noqa: S104
