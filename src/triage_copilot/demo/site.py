"""The always-on copy of the demo: static files for GitHub Pages, built from committed data.

It holds the same three parts as the live app (precomputed examples, eval tables, ROI
calculator) and needs no server, key or Google Cloud service, so it keeps answering when the live
demo is paused by one of its cost stops. Only the ROI arithmetic runs in the browser.
"""

from __future__ import annotations

import html
import json
import shutil
from dataclasses import asdict
from pathlib import Path

from triage_copilot.demo import examples as EX
from triage_copilot.demo import roi as R
from triage_copilot.demo import texts as T
from triage_copilot.evals import config as EC

ASSETS = Path(__file__).parent / "site_assets"
LIVE_DEMO_URL = "https://triage-copilot-vakaxedora-uc.a.run.app"
REPO_URL = "https://github.com/DeepFlowCoder/triage-copilot"
SWEEP_JSON = EC.RESULTS / "cascade_sweep.json"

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
        return f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{pts}"/>'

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
        f'<text x="{left + 8}" y="24" font-size="12" fill="#0b57d0">exactitud</text>'
        f'<text x="{left + 80}" y="24" font-size="12" fill="#b35900">cobertura local</text>'
    )
    return (
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Exactitud y cobertura local de la '
        f'cascada según el umbral">{grid}{ticks}{line("accuracy", "#0b57d0")}'
        f"{line('coverage', '#b35900')}{legend}</svg>"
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
<title>Triage Copilot</title><link rel="icon" href="data:,"><link rel="stylesheet" href="style.css"></head>
<body><main>
<h1>Triage Copilot</h1>
<p>{_e(intro)}</p>
<p class="notice">Esta es la copia siempre disponible: resultados precalculados y calculadora,
sin servidor. La <a href="{_e(LIVE_DEMO_URL)}">demo en vivo</a> también acepta quejas pegadas,
pero puede estar en pausa. El código está en <a href="{_e(REPO_URL)}">GitHub</a>.</p>
<nav><a href="#probar">Probar</a><a href="#evals">Evals</a><a href="#roi">ROI</a></nav>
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


def build(out: Path, rows: list[dict] | None = None) -> Path:
    """Writes the site into `out` and returns its index.html."""
    out.mkdir(parents=True, exist_ok=True)
    rows = rows if rows is not None else EX.load()
    index = out / "index.html"
    index.write_text(page(rows), encoding="utf-8")
    shutil.copy(ASSETS / "roi.js", out / "roi.js")
    shutil.copy(ASSETS / "style.css", out / "style.css")
    shutil.copy(EC.RESULTS / "cost_curve.png", out / "cost_curve.png")
    # GitHub Pages would otherwise run Jekyll over the files.
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return index
