"""The always-on copy of the demo: static files for GitHub Pages, built from committed data.

It draws the same four pages as the live app (Probar, Evals, ROI and the Bandeja) from
`demo.pages`, in the same shell and stylesheet, and needs no server, key or Google Cloud service,
so it keeps answering when the live demo is paused by one of its cost stops. Probar shows the
precomputed examples from one JSON file. The ROI arithmetic and the Bandeja's corrections run in
the browser: the Bandeja loads one JSON bundle of the 200 gold candidates with their drafts and the
local model's predictions, keeps corrections in the browser and writes the same review files.
"""

from __future__ import annotations

import html
import json
import shutil
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from triage_copilot.demo import app as A
from triage_copilot.demo import bandeja as B
from triage_copilot.demo import examples as EX
from triage_copilot.demo import pages as P
from triage_copilot.evals import config as EC

LIVE_DEMO_URL = P.LIVE_DEMO_URL
BANDEJA_SHOT = "bandeja.png"


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def bandeja_bundle(bandeja: B.Bandeja) -> dict:
    """What the Bandeja's API answers, in one file: settings, the listing, every complaint's detail
    and the example decisions. Corrections are not part of it; the page keeps them."""
    listing = bandeja.listing()
    return {
        "config": {
            **bandeja.settings(),
            "storage": "browser",
            "live": False,
            "live_url": LIVE_DEMO_URL,
            "limits": {},
        },
        "complaints": listing,
        "details": {str(c["id"]): bandeja.detail(c["id"]) for c in listing},
        "examples": B.read_log(B.EXAMPLES_LOG),
    }


def write_bandeja(out: Path, bandeja: B.Bandeja) -> dict:
    folder = out / "bandeja"
    folder.mkdir(parents=True, exist_ok=True)
    bundle = bandeja_bundle(bandeja)
    (folder / "bundle.json").write_text(
        json.dumps(bundle, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    # Its files sit beside the page, so the copy works under any Pages path.
    page = P.bandeja_page(P.Where("../", "../", "", "/", True))
    (folder / "index.html").write_text(page, encoding="utf-8")
    for name in ("bandeja.css", "bandeja.js", "review_files.js"):
        shutil.copy(B.STATIC / name, folder / name)
    return bundle


def kit_page(bundle: dict, with_picture: bool) -> str:
    """The support-team page on reviewing with the Bandeja. Its counts come from the bundle."""
    rows = bundle["complaints"]
    n, flagged = len(rows), sum(1 for c in rows if c["flagged"])
    drafts = sum(c["drafts"] for c in rows)
    with_drafts = sum(1 for c in rows if c["drafts"])
    cfg = bundle["config"]
    teams = ", ".join(cfg["teams"])
    picture = (
        f'<figure><img src="../{BANDEJA_SHOT}" alt="La Bandeja con una queja abierta: a la '
        "izquierda la lista de quejas con la etiqueta del modelo local y el equipo, a la derecha "
        'el texto, la categoría final y los borradores para calificar."></figure>'
        if with_picture
        else ""
    )
    steps = [
        "Escribe tu nombre en «Revisor». Cada cambio queda con quién lo hizo y cuándo.",
        f"Filtra por «Por revisar»: son las {flagged} de {n} quejas donde tres modelos fuertes no "
        "coinciden con la etiqueta del consumidor, o entre ellos.",
        "Abre una queja. Lee el texto, y si hay espejo en español, marca si la traducción es fiel.",
        "Elige la categoría final con la guía de categorías a la vista, o «No se puede decidir» "
        "si ninguna encaja. Ese caso sale del conjunto de oro.",
        "Califica cada afirmación del borrador contra el texto que cita: ¿la fuente la respalda? "
        "El veredicto del juez aparece hasta que calificas todas, para que no te influya.",
        "Aprueba o rechaza cada borrador. Aprobar pide haber calificado todas sus afirmaciones.",
        "Cierra la queja con el resultado que la CFPB publica: explicación, compensación "
        "monetaria o compensación no monetaria.",
        "Pulsa «Exportar archivos» y guarda los tres archivos en la carpeta data/ del repositorio.",
    ]
    li = "".join(f"<li>{_e(x)}</li>" for x in steps)
    body = f"""<h1>Revisar con la Bandeja</h1>
<p class="intro">Esta página es para el equipo de soporte que corrige al modelo. La Bandeja lista
{n} quejas públicas con la etiqueta del modelo local y el equipo que la atendería
({_e(teams)}). {with_drafts} de ellas traen {drafts} borradores de respuesta con citas. Tu trabajo
es decidir la categoría correcta, revisar si cada cita respalda lo que dice el borrador y cerrar
la queja. El sistema es para que lo use una empresa con sus propias quejas; estas {n} son públicas
y sirven para practicar. <a href="../bandeja/">Abrir la Bandeja</a>.</p>
{picture}
<h2>Paso a paso</h2><ol>{li}</ol>
<h2>Qué se guarda y dónde</h2>
<p>En esta copia las correcciones se quedan solo en tu navegador: no llegan a ningún servidor y
otra persona no las ve. «Reiniciar» las borra. Si instalas la Bandeja en tu red, un archivo del
equipo guarda el registro de todas las personas.</p>
<h2>Qué hacen los archivos exportados</h2>
<ul>
<li><code>data/gold_review.jsonl</code>: tus decisiones de categoría; <code>triage-evals run
--offline</code> recalcula la exactitud de cada modelo con ellas.</li>
<li><code>data/judge_ratings.jsonl</code>: tus calificaciones de borradores;
<code>triage-agent agreement</code> mide cuánto coincide el juez automático contigo.</li>
<li><code>data/translation_review.jsonl</code>: tu revisión de las traducciones.</li>
</ul>
<p>La pestaña Calidad de esta copia cuenta lo que hiciste. Para recalcular exactitud y kappa sin
instalar nada, abre la <a href="{_e(LIVE_DEMO_URL)}/bandeja">demo en vivo</a> y exporta ahí
los mismos archivos; no llama a ningún modelo y no tiene costo.</p>
<p class="meta">Método general de revisión:
<a href="{_e(P.KIT_DOC_URL)}">documento del kit</a>.</p>"""
    return P.shell("Revisar con la Bandeja", "", body, P.static_where(1))


def screenshot(out: Path, complaint_id: int, size: tuple[int, int] = (1280, 1900)) -> Path:
    """Renders the static Bandeja with one complaint open to `out`/bandeja.png through the runner's
    Chrome. The page fetches its bundle, which `file:` URLs forbid, so a local server hosts it."""
    from triage_copilot.deck import build as deck

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = partial(Quiet, directory=str(out))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    png = out / BANDEJA_SHOT
    try:
        url = f"http://127.0.0.1:{server.server_port}/bandeja/index.html#{complaint_id}"
        deck.shot_url(url, png, *size, wait_ms=8000)
    finally:
        server.shutdown()
        server.server_close()
    return png


def build(
    out: Path,
    rows: list[dict] | None = None,
    bandeja: B.Bandeja | None = None,
    picture: bool = False,
) -> Path:
    """Writes the site into `out` and returns its index.html. `picture` also renders the Bandeja's
    screenshot, which needs Chrome."""
    out.mkdir(parents=True, exist_ok=True)
    rows = rows if rows is not None else EX.load()
    index = out / "index.html"
    index.write_text(P.probar_page(rows, P.static_where(0)), encoding="utf-8")
    demo = A.Demo(A.Settings())
    results = [demo.precomputed(ex).as_json() for ex in rows]
    (out / "triage.json").write_text(
        json.dumps(results, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    for name, make in (("evals", P.evals_page), ("roi", P.roi_page)):
        (out / name).mkdir(exist_ok=True)
        (out / name / "index.html").write_text(make(P.static_where(1)), encoding="utf-8")
    for name in ("site.css", "roi.js", "roi_page.js", "probar.js"):
        shutil.copy(P.ASSETS / name, out / name)
    shutil.copy(EC.RESULTS / "cost_curve.png", out / "cost_curve.png")
    bundle = write_bandeja(out, bandeja or B.Bandeja())
    if picture:
        # The shortest complaint with drafts and no example decision on it, so the picture holds
        # the translation, the category and the first claims of a blank review in one frame.
        decided = {e["id"] for e in bundle["examples"]}
        shown = min(
            (c for c in bundle["complaints"] if c["drafts"] and c["id"] not in decided),
            key=lambda c: len(bundle["details"][str(c["id"])]["text"]),
        )
        screenshot(out, shown["id"])
    kit = out / "kit"
    kit.mkdir(exist_ok=True)
    (kit / "bandeja.html").write_text(kit_page(bundle, picture), encoding="utf-8")
    return index
