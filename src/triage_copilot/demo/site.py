"""The always-on copy of the demo: static files for GitHub Pages, built from committed data.

It holds the same parts as the live app (precomputed examples, eval tables, ROI calculator and the
Bandeja) and needs no server, key or Google Cloud service, so it keeps answering when the live demo
is paused by one of its cost stops. The ROI arithmetic and the Bandeja's corrections run in the
browser: the Bandeja loads one JSON bundle of the 200 gold candidates with their drafts and the
local model's predictions, keeps corrections in the browser and writes the same review files.
"""

from __future__ import annotations

import html
import json
import shutil
import threading
from dataclasses import asdict
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from triage_copilot.demo import bandeja as B
from triage_copilot.demo import examples as EX
from triage_copilot.demo import roi as R
from triage_copilot.demo import texts as T
from triage_copilot.evals import config as EC

ASSETS = Path(__file__).parent / "site_assets"
LIVE_DEMO_URL = "https://triage-copilot-vakaxedora-uc.a.run.app"
REPO_URL = "https://github.com/DeepFlowCoder/triage-copilot"
SWEEP_JSON = EC.RESULTS / "cascade_sweep.json"
BANDEJA_SHOT = "bandeja.png"
KIT_DOC_URL = f"{REPO_URL}/blob/main/docs/support-ops-kit/reviewing-with-the-bandeja.md"

ROI_FIELDS = (
    ("complaints_per_month", "Quejas por mes", "1"),
    ("minutes_per_manual_triage", "Minutos por clasificación manual", "any"),
    ("hourly_cost_usd", "Costo por hora de una persona (US$)", "any"),
    ("minutes_per_review", "Minutos de revisión por queja automatizada", "any"),
    ("local_share", "Parte que responde el modelo local (0 a 1)", "0.05"),
    ("llm_cost_per_1000_usd", "US$ por 1,000 quejas al LLM", "any"),
)


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def markdown_tables(markdown: str) -> str:
    """HTML for the pipe tables and paragraphs of a results/*.md file; right-aligned columns get
    the class `num`."""
    out: list[str] = []
    for block in markdown.strip().split("\n\n"):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if len(lines) >= 2 and lines[0].startswith("|") and set(lines[1]) <= set("|-: "):
            cells = lambda ln: [c.strip() for c in ln.strip().strip("|").split("|")]  # noqa: E731
            head, aligns = cells(lines[0]), cells(lines[1])
            klass = [' class="num"' if a.endswith(":") else "" for a in aligns]
            out.append('<div class="table-wrap"><table><thead><tr>')
            out.extend(f"<th{k}>{_e(h)}</th>" for h, k in zip(head, klass, strict=True))
            out.append("</tr></thead><tbody>")
            for ln in lines[2:]:
                row = zip(cells(ln), klass, strict=True)
                out.append("<tr>" + "".join(f"<td{k}>{_e(c)}</td>" for c, k in row) + "</tr>")
            out.append("</tbody></table></div>")
        else:
            out.append(f"<p>{_e(' '.join(lines))}</p>")
    return "".join(out)


def sweep_svg(points: list[dict]) -> str:
    """Line chart of accuracy and local coverage against the cascade threshold."""
    w, h, left, bottom = 640, 300, 44, 28

    def x(t: float) -> float:
        return left + (w - left - 10) * t

    def y(v: float) -> float:
        return 10 + (h - bottom - 10) * (1 - v)

    def line(key: str, color: str) -> str:
        pts = " ".join(f"{x(p['threshold']):.1f},{y(p[key]):.1f}" for p in points)
        return (
            f'<polyline fill="none" style="stroke:var({color})" stroke-width="2" points="{pts}"/>'
        )

    grid = "".join(
        f'<line x1="{left}" x2="{w - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#8884"/>'
        f'<text x="{left - 6}" y="{y(v) + 4:.1f}" text-anchor="end" font-size="11" '
        f'fill="currentColor">{int(v * 100)} %</text>'
        for v in (0, 0.25, 0.5, 0.75, 1)
    )
    ticks = "".join(
        f'<text x="{x(t):.1f}" y="{h - 10}" text-anchor="middle" font-size="11" '
        f'fill="currentColor">{t:g}</text>'
        for t in (0, 0.25, 0.5, 0.75, 1)
    )
    legend = (
        f'<text x="{left + 8}" y="24" font-size="12" style="fill:var(--chart-1)">'
        f"exactitud</text>"
        f'<text x="{left + 80}" y="24" font-size="12" style="fill:var(--chart-2)">'
        f"cobertura local</text>"
    )
    return (
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Exactitud y cobertura local de la '
        f'cascada según el umbral">{grid}{ticks}{line("accuracy", "--chart-1")}'
        f"{line('coverage', '--chart-2')}{legend}</svg>"
    )


def example_html(i: int, ex: dict) -> str:
    r, c = ex["reply"], ex["cascade"]
    claims = "".join(
        f'<li>{_e(cl["text"])} <span class="cite">[{_e(", ".join(cl["cites"]))}]</span></li>'
        for cl in r["claims"]
    )
    sources = "".join(
        f'<li><span class="cite">{_e(sid)}</span>: {_e(s["title"])}</li>'
        for sid, s in ex["sources"].items()
    )
    verdict = T.cascade_line(c["label"], c["confidence"], c["source"]).replace("**", "")
    return (
        f'<details id="ejemplo-{i + 1}"><summary>{i + 1:02d} · {_e(ex["true_label"])} '
        f"({_e(ex['language'])})</summary>"
        f"<h4>Queja</h4><blockquote>{_e(ex['complaint'])}</blockquote>"
        f"<p>{_e(verdict)}<br>Etiqueta de la CFPB: <strong>{_e(ex['true_label'])}</strong>.</p>"
        f"<h4>Borrador de respuesta con citas</h4><p>{_e(r['greeting'])}</p><ul>{claims}</ul>"
        f"<p>{_e(r['closing'])}</p>"
        f"<h4>Fuentes citadas</h4><ul>{sources}</ul>"
        f'<p class="meta">Resultado precalculado: borrador de {_e(ex["draft_model"])}, '
        f"verificado por {_e(ex['judge'])}. No hizo llamadas en vivo.</p></details>"
    )


def roi_html() -> str:
    d = asdict(R.Assumptions())
    inputs = "".join(
        f'<label>{_e(label)} <input type="number" id="roi-{name}" min="0" step="{step}" '
        f'value="{d[name]:g}"></label>'
        for name, label, step in ROI_FIELDS
    )
    return (
        f"<p>{_e(T.ROI_INTRO.replace(chr(10), ' '))}</p>"
        f'<form id="roi-form" onsubmit="return false">{inputs}</form>'
        '<div class="table-wrap"><table id="roi-result"><thead><tr><th></th>'
        '<th class="num">US$ al mes</th></tr></thead><tbody></tbody></table></div>'
        '<p id="roi-hours"></p><p id="roi-error" role="alert"></p>'
        '<script src="roi.js"></script><script>'
        f"const FIELDS = {json.dumps([f[0] for f in ROI_FIELDS])};"
        """
function draw() {
  const a = {};
  for (const name of FIELDS) a[name] = parseFloat(document.getElementById("roi-" + name).value);
  const body = document.querySelector("#roi-result tbody");
  const err = document.getElementById("roi-error");
  try {
    const r = TriageRoi.compute(a);
    body.innerHTML = "";
    for (const [k, v] of TriageRoi.text(r)) {
      const tr = body.insertRow();
      tr.insertCell().textContent = k;
      const td = tr.insertCell(); td.className = "num"; td.textContent = v;
    }
    document.getElementById("roi-hours").textContent =
      "Horas de trabajo liberadas al mes: " + TriageRoi.fmt(r.hours_saved, 0) + ".";
    err.textContent = "";
  } catch (e) {
    body.innerHTML = "";
    document.getElementById("roi-hours").textContent = "";
    err.textContent = "Revisa los supuestos: " + e.message;
  }
}
document.getElementById("roi-form").addEventListener("input", draw);
draw();
</script>"""
    )


def page(rows: list[dict]) -> str:
    sweep = json.loads(SWEEP_JSON.read_text(encoding="utf-8"))
    intro = T.HEADER.split("\n", 1)[1].replace("\n", " ")
    ejemplos = "".join(example_html(i, ex) for i, ex in enumerate(rows))
    table = (EC.RESULTS / "table.md").read_text(encoding="utf-8")
    agent = (EC.RESULTS / "agent" / "table.md").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Triage Copilot</title><link rel="icon" href="data:,">
<link rel="stylesheet" href="style.css"></head>
<body><main>
<h1>Triage Copilot</h1>
<p>{_e(intro)}</p>
<p class="notice">Esta es la copia siempre disponible: resultados precalculados y calculadora,
sin servidor. La <a href="{_e(LIVE_DEMO_URL)}">demo en vivo</a> también acepta quejas pegadas,
pero puede estar en pausa. El código está en <a href="{_e(REPO_URL)}">GitHub</a>.</p>
<nav><a href="#probar">Probar</a><a href="#evals">Evals</a><a href="#roi">ROI</a>
<a href="bandeja/">Bandeja</a><a href="kit/bandeja.html">Revisar con la Bandeja</a></nav>
<section id="probar"><h2>Probar</h2>
<p>Abre una de las {len(rows)} quejas reales precalculadas: la respuesta de la cascada y el
borrador con citas. Pegar una queja propia solo se puede en la demo en vivo.</p>
{ejemplos}</section>
<section id="evals"><h2>Evals</h2><p>{_e(T.EVALS_INTRO.replace(chr(10), " "))}</p>
{markdown_tables(table)}
<h3>Cascada: cobertura y exactitud según el umbral ({sweep["n"]} quejas de validación)</h3>
{sweep_svg(sweep["points"])}
<h3>Costo por 1,000 quejas frente a exactitud</h3>
<img src="cost_curve.png" alt="Costo por 1,000 quejas frente a exactitud">
<h3>Agente que redacta con citas</h3>
{markdown_tables(agent)}</section>
<section id="roi"><h2>ROI</h2>{roi_html()}</section>
</main></body></html>
"""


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


def bandeja_page() -> str:
    """The live page's HTML pointed at files beside it, so it works under any Pages path."""
    html_ = (B.STATIC / "index.html").read_text(encoding="utf-8")
    html_ = html_.replace("/bandeja/assets/", "").replace('href="/bandeja"', 'href="./"')
    html_ = html_.replace('href="/"', 'href="../"').replace("Probar · Evals · ROI", "Inicio")
    marker = '<script src="bandeja.js"></script>'
    return html_.replace(
        marker,
        '<script>window.BANDEJA_BUNDLE = "bundle.json";</script>\n'
        '  <script src="review_files.js"></script>\n  ' + marker,
    )


def write_bandeja(out: Path, bandeja: B.Bandeja) -> dict:
    folder = out / "bandeja"
    folder.mkdir(parents=True, exist_ok=True)
    bundle = bandeja_bundle(bandeja)
    (folder / "bundle.json").write_text(
        json.dumps(bundle, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    (folder / "index.html").write_text(bandeja_page(), encoding="utf-8")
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
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Revisar con la Bandeja · Triage Copilot</title><link rel="icon" href="data:,">
<link rel="stylesheet" href="../style.css"></head>
<body><main>
<p><a href="../">Triage Copilot</a> · <a href="../bandeja/">Abrir la Bandeja</a></p>
<h1>Revisar con la Bandeja</h1>
<p>Esta página es para el equipo de soporte que corrige al modelo. La Bandeja lista {n} quejas
públicas con la etiqueta del modelo local y el equipo que la atendería ({_e(teams)}).
{with_drafts} de ellas traen {drafts} borradores de respuesta con citas. Tu trabajo es decidir
la categoría correcta, revisar si cada cita respalda lo que dice el borrador y cerrar la queja.
El sistema es para que lo use una empresa con sus propias quejas;
estas {n} son públicas y sirven para practicar.</p>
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
<p class="meta">Método general de revisión: <a href="{_e(KIT_DOC_URL)}">documento del kit</a>.</p>
</main></body></html>
"""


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
    index.write_text(page(rows), encoding="utf-8")
    shutil.copy(ASSETS / "roi.js", out / "roi.js")
    shutil.copy(ASSETS / "style.css", out / "style.css")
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
