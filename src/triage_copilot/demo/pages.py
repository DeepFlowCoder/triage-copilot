"""The demo's pages as HTML, one set for the live app and for the GitHub Pages copy.

Both draw the same four pages (Probar, Evals, ROI, Bandeja) in the same shell with the same
navigation and stylesheet; only the prefixes of their links differ (`Where`). The live app also
answers a pasted complaint through POST /api/triage; the copy has no server and shows the
precomputed examples only.
"""

from __future__ import annotations

import html
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from triage_copilot.demo import bandeja as B
from triage_copilot.demo import categories as CAT
from triage_copilot.demo import roi as R
from triage_copilot.demo import texts as T
from triage_copilot.evals import config as EC

ASSETS = Path(__file__).parent / "static" / "site"
SWEEP_JSON = EC.RESULTS / "cascade_sweep.json"
REPO_URL = "https://github.com/DeepFlowCoder/triage-copilot"
LIVE_DEMO_URL = "https://triage-copilot-vakaxedora-uc.a.run.app"
KIT_DOC_URL = f"{REPO_URL}/blob/main/docs/support-ops-kit/reviewing-with-the-bandeja.md"

# (key, label, path from the site's root): the navigation every page shows.
NAV = (
    ("probar", "Probar", ""),
    ("evals", "Evals", "evals"),
    ("roi", "ROI", "roi"),
    ("bandeja", "Bandeja", "bandeja"),
)

ROI_FIELDS = (
    ("complaints_per_month", "Quejas por mes", "1"),
    ("minutes_per_manual_triage", "Minutos por clasificación manual", "any"),
    ("hourly_cost_usd", "Costo por hora de una persona (US$)", "any"),
    ("minutes_per_review", "Minutos de revisión por queja automatizada", "any"),
    ("local_share", "Parte que responde el modelo local (0 a 1)", "0.05"),
    ("llm_cost_per_1000_usd", "US$ por 1,000 quejas al LLM", "any"),
)


@dataclass(frozen=True)
class Where:
    """Link prefixes of one page: where the site's root, the shared files and the Bandeja's files
    are, as seen from the page's own URL."""

    root: str
    assets: str
    bandeja_assets: str
    suffix: str  # "/" when a page is a folder's index.html, "" for a route
    static: bool  # the Pages copy: no server behind the page

    def href(self, path: str) -> str:
        return (self.root + path + (self.suffix if path else "")) or "./"


LIVE = Where("/", "/assets/", "/bandeja/assets/", "", False)


def static_where(depth: int, bandeja_assets: str | None = None) -> Where:
    root = "../" * depth
    return Where(root, root, bandeja_assets or root + "bandeja/", "/", True)


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def shell(
    title: str, active: str, body: str, where: Where, *, scripts=(), styles=(), body_attrs: str = ""
) -> str:
    """One page: head, the navigation every page shares, `body` inside <main>, the footer."""
    links = ""
    for key, label, path in NAV:
        current = ' aria-current="page"' if key == active else ""
        links += f'<a href="{_e(where.href(path))}"{current}>{label}</a>'
    css = "".join(
        f'<link rel="stylesheet" href="{_e(href)}">'
        for href in (where.assets + "site.css", *styles)
    )
    js = "".join(f'<script src="{_e(src)}" defer></script>' for src in scripts)
    if where.static:
        foot = (
            f'Copia siempre disponible, sin servidor. La <a href="{_e(LIVE_DEMO_URL)}">demo en '
            "vivo</a> también acepta quejas pegadas, pero puede estar en pausa. "
            f'<a href="{_e(where.root + "kit/bandeja.html")}">Revisar con la Bandeja</a> · '
            f'<a href="{_e(REPO_URL)}">Código en GitHub</a>'
        )
    else:
        foot = f'<a href="{_e(REPO_URL)}">Código en GitHub</a>'
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)} · Triage Copilot</title><link rel="icon" href="data:,">
{css}</head>
<body{body_attrs}>
<header class="top"><a class="brand" href="{_e(where.href(""))}">Triage Copilot</a>
<nav aria-label="Páginas de la demo">{links}</nav></header>
<main>
{body}
</main>
<footer class="foot">{foot}</footer>
{js}</body></html>
"""


# ---- Evals ----------------------------------------------------------------------------------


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
    """Line chart of accuracy and local coverage against the cascade threshold. Colors come from
    classes in site.css, since the live page's CSP refuses inline style attributes."""
    w, h, left, bottom = 640, 300, 44, 28

    def x(t: float) -> float:
        return left + (w - left - 10) * t

    def y(v: float) -> float:
        return 10 + (h - bottom - 10) * (1 - v)

    def line(key: str, klass: str) -> str:
        pts = " ".join(f"{x(p['threshold']):.1f},{y(p[key]):.1f}" for p in points)
        return f'<polyline class="{klass}" fill="none" stroke-width="2" points="{pts}"/>'

    grid = "".join(
        f'<line x1="{left}" x2="{w - 10}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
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
        f'<text x="{left + 8}" y="24" font-size="12" class="chart-1-text">exactitud</text>'
        f'<text x="{left + 80}" y="24" font-size="12" class="chart-2-text">cobertura local</text>'
    )
    return (
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Exactitud y cobertura local de la '
        f'cascada según el umbral">{grid}{ticks}{line("accuracy", "chart-1")}'
        f"{line('coverage', 'chart-2')}{legend}</svg>"
    )


def evals_html(where: Where) -> str:
    sweep = json.loads(SWEEP_JSON.read_text(encoding="utf-8"))
    table = (EC.RESULTS / "table.md").read_text(encoding="utf-8")
    agent = (EC.RESULTS / "agent" / "table.md").read_text(encoding="utf-8")
    return f"""<h1>Evals</h1>
<p class="intro">{_e(T.EVALS_INTRO.replace(chr(10), " "))}</p>
{markdown_tables(table)}
<h2>Cascada: cobertura y exactitud según el umbral ({sweep["n"]} quejas de validación)</h2>
{sweep_svg(sweep["points"])}
<h2>Costo por 1,000 quejas frente a exactitud</h2>
<img src="{_e(where.assets)}cost_curve.png" alt="Costo por 1,000 quejas frente a exactitud">
<h2>Agente que redacta con citas</h2>
{markdown_tables(agent)}"""


# ---- ROI ------------------------------------------------------------------------------------


def roi_html() -> str:
    d = asdict(R.Assumptions())
    inputs = "".join(
        f'<label class="field">{_e(label)} <input type="number" id="roi-{name}" min="0" '
        f'step="{step}" value="{d[name]:g}"></label>'
        for name, label, step in ROI_FIELDS
    )
    fields = _e(json.dumps([f[0] for f in ROI_FIELDS]))
    return f"""<h1>ROI</h1>
<p class="intro">{_e(T.ROI_INTRO.replace(chr(10), " "))}</p>
<div class="roi" id="roi" data-fields="{fields}">
<form id="roi-form" aria-label="Supuestos">{inputs}</form>
<div><div class="table-wrap"><table id="roi-result">
<thead><tr><th></th><th class="num">US$ al mes</th></tr></thead><tbody></tbody></table></div>
<p id="roi-hours"></p><p id="roi-error" role="alert"></p></div></div>"""


# ---- Probar ---------------------------------------------------------------------------------


def _json_block(data: object) -> str:
    """JSON for a <script type="application/json"> block, which a CSP without inline scripts
    still allows because the browser never runs it."""
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def probar_html(rows: list[dict], where: Where, results_file: str = "triage.json") -> str:
    """The complaint and its result side by side. The Pages copy reads `results_file`, the JSON
    of precomputed results; the live page posts to /api/triage instead."""
    options = "".join(
        f'<option value="{i}">{i + 1:02d} · {_e(CAT.spanish(ex["true_label"]))} '
        f"({_e(ex['language'])})</option>"
        for i, ex in enumerate(rows)
    )
    examples = [
        {"complaint": ex["complaint"], "cfpb": CAT.display(ex["true_label"])} for ex in rows
    ]
    if where.static:
        data = f'data-results="{_e(results_file)}"'
        paste = (
            '<label class="field">O pega una queja'
            '<textarea id="pasted" rows="3" disabled placeholder="Pegar una queja propia solo se '
            'puede en la demo en vivo"></textarea></label>'
        )
        note = (
            '<p class="muted probar-note">Esta copia no tiene servidor: muestra los resultados '
            f'precalculados. <a href="{_e(LIVE_DEMO_URL)}">La demo en vivo</a> acepta quejas '
            "pegadas.</p>"
        )
        modes = ""
    else:
        data = 'data-endpoint="/api/triage"'
        paste = (
            '<label class="field">O pega una queja'
            '<textarea id="pasted" rows="2" placeholder="Texto en inglés o español"></textarea>'
            "</label>"
        )
        note = (
            f'<p class="notice probar-note">{_e(T.PII_NOTICE)} '
            f'<a href="{_e(T.GEMINI_TERMS_URL)}" target="_blank" rel="noopener">Términos de la '
            "API de Gemini</a></p>"
        )
        modes = (
            '<fieldset class="modes"><legend class="sr-only">Modo</legend>'
            '<label><input type="radio" name="mode" value="precomputed" checked> Precalculado'
            '</label><label><input type="radio" name="mode" value="live"> En vivo (Gemini '
            "gratuito)</label></fieldset>"
        )
    intro = _e(T.HEADER.split("\n", 1)[1].replace("\n", " "))
    return f"""<h1>Probar</h1>
<p class="intro">{intro}</p>
<form id="triage" class="probar" {data}>
<section aria-labelledby="queja-h"><h2 id="queja-h">Queja</h2><div class="stack">
<label class="field">Queja real precalculada<select id="example">{options}</select></label>
<p id="complaint" class="complaint"></p>
{paste}{modes}
<div><button class="primary" id="go" type="submit">Clasificar y redactar</button></div>
{note}
</div></section>
<section aria-labelledby="resultado-h"><h2 id="resultado-h">Resultado</h2>
<div class="result" id="result" aria-live="polite"><p class="muted">Cargando el resultado…</p></div>
</section></form>
<script type="application/json" id="examples-data">{_json_block(examples)}</script>
<noscript><p class="notice">Probar necesita JavaScript.</p></noscript>"""


def probar_page(rows: list[dict], where: Where) -> str:
    return shell(
        "Probar", "probar", probar_html(rows, where), where, scripts=(where.assets + "probar.js",)
    )


def evals_page(where: Where) -> str:
    return shell("Evals", "evals", evals_html(where), where)


def roi_page(where: Where) -> str:
    return shell(
        "ROI",
        "roi",
        roi_html(),
        where,
        scripts=(where.assets + "roi.js", where.assets + "roi_page.js"),
    )


def bandeja_page(where: Where) -> str:
    """The Bandeja inside the shared shell. `where.bandeja_assets` says where its files are."""
    body = (B.STATIC / "body.html").read_text(encoding="utf-8")
    scripts = [where.bandeja_assets + "bandeja.js"]
    attrs = ""
    if where.static:
        scripts.insert(0, where.bandeja_assets + "review_files.js")
        attrs = ' data-bundle="bundle.json"'
    return shell(
        "Bandeja",
        "bandeja",
        body,
        where,
        scripts=tuple(scripts),
        styles=(where.bandeja_assets + "bandeja.css",),
        body_attrs=attrs,
    )
