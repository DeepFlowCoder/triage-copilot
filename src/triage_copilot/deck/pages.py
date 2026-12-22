"""HTML for the deck, the social images and the case study. Pure functions of `Facts`."""

from __future__ import annotations

import re
from html import escape

from triage_copilot.deck import copy, copy_social, figures
from triage_copilot.deck.facts import Facts

LISTS = {"questions": 5, "metrics": 4}

CSS = """
@font-face{font-family:'Liberation Sans';src:url('{fonts}LiberationSans-Regular.ttf');font-weight:400}
@font-face{font-family:'Liberation Sans';src:url('{fonts}LiberationSans-Bold.ttf');font-weight:700}
@font-face{font-family:'Liberation Mono';src:url('{fonts}LiberationMono-Regular.ttf');font-weight:400}
:root{--bg:#fff;--fg:#111;--mute:#595959;--rule:#d6d6d6;--grey:#b5b5b5;--greyd:#6b6b6b;--accent:#c8102e}
body.dark{--bg:#0d0d0d;--fg:#f4f4f4;--mute:#a3a3a3;--rule:#333;--grey:#5a5a5a;--greyd:#a3a3a3;--accent:#ff5566}
@media (prefers-color-scheme:dark){body.auto{--bg:#0d0d0d;--fg:#f4f4f4;--mute:#a3a3a3;--rule:#333;--grey:#5a5a5a;--greyd:#a3a3a3;--accent:#ff5566}}
*{box-sizing:border-box;margin:0}
html,body{background:var(--bg);color:var(--fg);font-family:'Liberation Sans',sans-serif}
.mono,.kicker,header,.tick{font-family:'Liberation Mono',monospace}
.slide{position:relative;overflow:hidden;background:var(--bg);display:flex;flex-direction:column;break-after:page}
.slide header{display:flex;justify-content:space-between;color:var(--mute);text-transform:lowercase}
.kicker{color:var(--accent);text-transform:uppercase;letter-spacing:.08em}
h1{font-weight:700;line-height:1.08}
p,li{line-height:1.38}
ul{padding-left:1.1em}
li+li,p+p{margin-top:.55em}
figure{width:100%}
svg{display:block;overflow:visible}
.lbl{fill:var(--fg);font-family:'Liberation Sans',sans-serif}.lbl.hot{fill:var(--accent);font-weight:700}
.tick{fill:var(--mute)}.tick.hot{fill:var(--accent)}
.grid{stroke:var(--rule);stroke-width:2}.zero{stroke:var(--fg);stroke-width:2}
.ci{stroke:var(--grey);stroke-width:6}.ci.hot{stroke:var(--accent)}
.dot{fill:var(--greyd)}.dot.hot{fill:var(--accent)}
.bar{fill:var(--greyd)}.bar.hot{fill:var(--accent)}.track{fill:var(--rule)}
.line{stroke:var(--greyd);stroke-width:5;fill:none}
.link{stroke:var(--grey);stroke-width:2}.ring{stroke:var(--bg);stroke-width:2}
.onbar{fill:var(--bg);font-weight:700}
.nw{white-space:nowrap}
.stats{display:flex;gap:64px;align-items:flex-end}
.stat b{display:block;font-size:var(--big);line-height:1;color:var(--fg)}
.stat.hot b{color:var(--accent)}
.stat span{display:block;color:var(--mute);margin-top:.3em}
/* deck 1920x1080 */
.slide.deck{width:1920px;height:1080px;padding:72px 112px 64px}
.deck header{font-size:22px}
.deck .kicker{font-size:24px;margin-top:64px}
.deck h1{font-size:62px;margin-top:20px;max-width:1500px}
.deck .cols{display:grid;grid-template-columns:600px 1fr;gap:96px;margin-top:56px;flex:1;align-items:start}
.deck .cols.solo{grid-template-columns:1fr}
.deck .cols.solo .text{max-width:1300px}
.deck .text{font-size:32px}
.deck .cols.solo .text{font-size:40px}
.deck .stat span{font-size:28px}
.social .stat span{font-size:34px}
.deck{--big:150px}
/* social 1080x1350 */
.slide.social{width:1080px;height:1350px;padding:64px 72px}
.social header{font-size:22px}
.social .kicker{font-size:24px;margin-top:56px}
.social .mid{flex:1;display:flex;flex-direction:column;justify-content:center;gap:56px}
.social h1{font-size:84px}
.social .text{font-size:46px}
.social{--big:150px}
/* link image 1200x627 */
.slide.link{width:1200px;height:627px;padding:52px 64px;justify-content:space-between}
.link h1{font-size:60px}
.link header{font-size:22px}
.link .stats{margin-top:8px}.link{--big:96px}
.link .stat span{font-size:26px}
/* case study, A4 at 96 dpi */
.slide.case{width:794px;height:1123px;padding:48px 56px;font-size:13.5px}
.case header{font-size:11px}.case .kicker{font-size:12px;margin-top:28px}
.case h1{font-size:25px;margin-top:8px}
.case .stats{align-items:start;display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin:22px 0 14px;--big:30px}
.case .stat{border-top:2px solid var(--fg);padding-top:6px}.case .stat span{font-size:11px}
.case h2{font-size:13px;margin-top:14px;text-transform:uppercase;letter-spacing:.05em}
.case p{margin-top:4px}
.case figure{margin-top:12px}
@media screen{body.auto .slide{zoom:var(--fit,1);margin-bottom:12px}}
@page{size:1920px 1080px;margin:0}
@media print{body{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""


# Slides are drawn at a fixed pixel size; on screen each shrinks to the window, never above 1:1.
# Print and the PNG renders use other themes and stay 1:1.
FIT = (
    "<script>(function(){function f(){document.querySelectorAll('.slide').forEach(function(s){"
    "s.style.setProperty('--fit',Math.min(1,document.documentElement.clientWidth/(s.classList.contains('case')?794:1920)))})}"
    "addEventListener('resize',f);f()})()</script>"
)


def shell(lang: str, title: str, body: str, fonts: str, theme: str, page: str = "") -> str:
    css = CSS.replace("{fonts}", fonts)
    if page:
        css += f"@page{{size:{page};margin:0}}"
    return (
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta name="color-scheme" content="light dark"><title>{escape(title)}</title>'
        f'<style>{css}</style></head><body class="{theme}">{body}{FIT if theme == "auto" else ""}</body></html>'
    )


def fill(s: str, fx: Facts) -> str:
    return s.format_map(fx.t)


# A model id such as gpt-6-2-sol reads as one word, so a line never breaks at its hyphens.
MODEL_ID = re.compile(r"\b[a-z][a-z0-9.]*(?:-[a-z0-9.]+)*-[a-z0-9.]*\d[a-z0-9.-]*\b")


def keep_ids(html: str) -> str:
    return MODEL_ID.sub(lambda m: f'<span class="nw">{m.group(0)}</span>', html)


def para(s: str, fx: Facts) -> str:
    return f"<p>{keep_ids(escape(fill(s, fx)))}</p>"


def stat_block(theme: str, lang: str, fx: Facts) -> str:
    table = copy_social.STAT if lang == "en" else copy_social.STAT_ES
    items = table[theme]
    cells = "".join(
        f'<div class="stat{" hot" if i == 0 else ""}"><b>{escape(fill(n, fx))}</b>'
        f"<span>{escape(fill(lbl, fx))}</span></div>"
        for i, (n, lbl) in enumerate(items)
    )
    return f'<div class="stats">{cells}</div>'


def figure(
    name: str, fx: Facts, lang: str, w: int = 1000, fs: int = 24, theme: str = "local"
) -> str:
    F = copy.FIG[lang]
    if name == "stat":
        return stat_block(theme, lang, fx)
    if name == "eval":
        rows = []
        for r in fx.routes:
            label = {
                "baseline": F["baseline"].format(name=r["name"]),
                "local": F["local"],
            }.get(r["kind"], r["name"])
            if w < 1000 and r["kind"] == "baseline":
                label = F["baseline_short"]
            rows.append(
                dict(
                    label=label,
                    v=r["acc"],
                    lo=r["lo"],
                    hi=r["hi"],
                    hot=r["kind"] == "local",
                    val=fx.num(r["acc"], 1),
                    note=(f"US${fx.num(r['cost'], 4)}" if r["kind"] == "llm" else ""),
                )
            )
        return figures.interval_chart(
            fx,
            rows,
            F["alt_eval"],
            w=w,
            fs=fs,
            lo_axis=int(min(r["lo"] for r in fx.routes) // 10 * 10),
            label_w=400,
            right_w=90,
        )
    if name == "curve":
        return figures.curve_chart(fx, F["alt_curve"], F, w=w, h=int(w * 0.62), fs=fs)
    if name == "noise":
        g = fx.gold
        parts = [
            (F["kept"], g["n"] - g["flagged"], False),
            (F["disagree"], g["disagree"], True),
            (F["none"], g["none"], True),
        ]
        return figures.split_bar(fx, F["alt_noise"], parts, w=w, fs=fs)
    if name == "spanish":
        rows = [
            dict(
                label=x["name"], v=x["v"], lo=x["lo"], hi=x["hi"], val=fx.num(x["v"], 1), hot=False
            )
            for x in fx.spanish
        ]
        return figures.interval_chart(
            fx,
            rows,
            F["alt_es"],
            w=w,
            fs=fs,
            lo_axis=min(x["lo"] for x in fx.spanish) - 1,
            label_w=400,
            right_w=90,
            zero_line=True,
            unit="",
        )
    if name == "faith":
        return figures.before_after_chart(
            fx, F["alt_faith"], F, w=w, fs=fs, label_w=int(w * 0.36), right_w=int(w * 0.17)
        )
    if name == "roi":
        return figures.savings_chart(fx, F["alt_roi"], F, w=w, fs=fs)
    if name == "meter":
        return figures.meter(fx, F["alt_meter"], fx.spend["total"], fx.spend["cap"], F, w=w, fs=fs)
    raise KeyError(name)


def _bullets(sid: str, body: list[str], fx: Facts) -> str:
    n = LISTS.get(sid)
    if not n:
        return "".join(para(b, fx) for b in body)
    lis = "".join(f"<li>{escape(fill(b, fx))}</li>" for b in body[:n])
    return f"<ul>{lis}</ul>" + "".join(para(b, fx) for b in body[n:])


def deck_slides(fx: Facts, lang: str) -> list[str]:
    """One <section> per slide, in order."""
    data = copy.DECK[lang]
    total = len(data)
    out = []
    for i, s in enumerate(data, 1):
        fig = ""
        if s["fig"]:
            fig = f"<figure>{figure(s['fig'], fx, lang, 1020, 28)}</figure>"
        cols = "cols" if fig else "cols solo"
        out.append(
            f'<section class="slide deck" id="s{i:02d}" lang="{lang}">'
            f"<header><span>triage-copilot</span><span data-structural>{i:02d} / {total:02d}</span></header>"
            f'<div class="kicker">{escape(s["kicker"])}</div><h1>{escape(fill(s["title"], fx))}</h1>'
            f'<div class="{cols}"><div class="text">{_bullets(s["id"], s["body"], fx)}</div>{fig}</div></section>'
        )
    return out


def social_slides(fx: Facts, lang: str, theme: str) -> list[str]:
    spec = copy_social.SOCIAL[theme][lang]
    total = len(spec["slides"])
    out = []
    for i, (title, body, fig) in enumerate(spec["slides"], 1):
        figure_html = f"<figure>{figure(fig, fx, lang, 936, 32, theme)}</figure>" if fig else ""
        out.append(
            f'<section class="slide social" lang="{lang}">'
            f"<header><span>triage-copilot</span><span data-structural>{i} / {total}</span></header>"
            f'<div class="mid"><h1>{escape(fill(title, fx))}</h1>{figure_html}'
            f'<div class="text">{para(body, fx)}</div></div></section>'
        )
    return out


def link_image(fx: Facts, lang: str, theme: str) -> str:
    spec = copy_social.SOCIAL[theme][lang]
    stats = stat_block(theme, lang, fx) if theme != "pii" else "<div></div>"
    return (
        f'<section class="slide link" lang="{lang}"><header><span>triage-copilot</span>'
        f"<span>{escape(copy_social.UI[lang]['social'].lower())}</span></header>"
        f"<h1>{escape(fill(spec['link'], fx))}</h1>{stats}</section>"
    )


def case_page(fx: Facts, lang: str) -> str:
    c = copy_social.CASE[lang]
    stats = "".join(
        f'<div class="stat{" hot" if i == 0 else ""}"><b>{escape(fill(n, fx))}</b><span>{escape(fill(lbl, fx))}</span></div>'
        for i, (n, lbl) in enumerate(c["stats"])
    )
    secs = "".join(f"<h2>{escape(h)}</h2>{para(t, fx)}" for h, t in c["sections"])
    fig = f"<figure>{figure('eval', fx, lang, 680, 15)}</figure>"
    return (
        f'<section class="slide case" lang="{lang}"><header><span>triage-copilot</span><span>{escape(c["kicker"])}</span></header>'
        f'<h1>{escape(c["title"])}</h1><div class="stats">{stats}</div>{fig}{secs}</section>'
    )
