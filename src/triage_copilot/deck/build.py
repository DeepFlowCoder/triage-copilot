"""Render the presentation to HTML, PDF and PNG with a headless Chrome.

Chrome is the build machine's own (`google-chrome`, or the path in $CHROME), not a Python
dependency, so nothing here enters the container image. Per-slide HTML goes to a scratch folder
and is deleted; the published folder holds the viewable HTML, the PDFs and the PNGs.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from triage_copilot.deck import copy, copy_social, pages
from triage_copilot.deck.facts import Facts
from triage_copilot.evals import config as C

FONTS = C.ROOT / "deck" / "fonts"
THEMES = ("light", "dark")
THEME_IDS = tuple(copy_social.SOCIAL)


def chrome_path() -> str:
    found = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
    if not found:
        raise SystemExit("no Chrome found: install google-chrome or set $CHROME")
    return found


def _run(args: list[str]) -> None:
    # A headless Chrome occasionally hangs before it paints; a fresh profile and one more try
    # clears it, so a hang costs one retry and a second failure stops the build.
    for attempt in (1, 2):
        with tempfile.TemporaryDirectory() as profile:
            cmd = [
                chrome_path(),
                "--headless",
                "--no-sandbox",
                "--disable-gpu",
                "--hide-scrollbars",
                "--force-device-scale-factor=1",
                "--run-all-compositor-stages-before-draw",
                f"--user-data-dir={profile}",
                *args,
            ]
            try:
                done = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            except subprocess.TimeoutExpired:
                if attempt == 2:
                    raise SystemExit(f"chrome timed out twice on {args[-1]}") from None
                continue
        if done.returncode != 0:
            raise SystemExit(f"chrome failed: {done.stderr[-400:]}")
        return


def shot(html: Path, png: Path, w: int, h: int) -> None:
    png.parent.mkdir(parents=True, exist_ok=True)
    _run([f"--window-size={w},{h}", f"--screenshot={png}", html.as_uri()])


def pdf(html: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    _run(["--no-pdf-header-footer", f"--print-to-pdf={out}", html.as_uri()])


def build(fx: Facts, out: Path, jobs: int = 4, png: bool = True) -> list[Path]:
    """Write the whole site under `out`; return the files made."""
    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(FONTS, out / "fonts", dirs_exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="deck-"))
    shots: list[tuple[Path, Path, int, int]] = []
    made: list[Path] = []

    def write(path: Path, html: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
        made.append(path)
        return path

    def scratch(name: str, lang: str, body: str, theme: str, page: str = "") -> Path:
        p = work / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            pages.shell(lang, "triage-copilot", body, FONTS.as_uri() + "/", theme, page),
            encoding="utf-8",
        )
        return p

    for lang in copy.LANGS:
        ui = copy_social.UI[lang]
        font_rel = "../../fonts/"
        # Viewable pages follow the reader's colour scheme.
        slides = pages.deck_slides(fx, lang)
        write(
            out / "deck" / lang / "index.html",
            pages.shell(lang, ui["deck"], "".join(slides), font_rel, "auto"),
        )
        write(
            out / "case" / lang / "index.html",
            pages.shell(lang, ui["case"], pages.case_page(fx, lang), font_rel, "auto", "A4"),
        )
        for theme in THEMES:
            for i, body in enumerate(slides, 1):
                p = scratch(f"deck-{lang}-{theme}-{i:02d}.html", lang, body, theme)
                shots.append(
                    (p, out / "deck" / lang / f"slides-{theme}" / f"{i:02d}.png", 1920, 1080)
                )
            case = scratch(
                f"case-{lang}-{theme}.html", lang, pages.case_page(fx, lang), theme, "A4"
            )
            shots.append((case, out / "case" / lang / f"case-{theme}.png", 794, 1123))
            for t in THEME_IDS:
                for i, body in enumerate(pages.social_slides(fx, lang, t), 1):
                    p = scratch(f"social-{lang}-{t}-{theme}-{i}.html", lang, body, theme)
                    shots.append((p, out / "social" / lang / t / theme / f"{i}.png", 1080, 1350))
                p = scratch(
                    f"link-{lang}-{t}-{theme}.html", lang, pages.link_image(fx, lang, t), theme
                )
                shots.append((p, out / "social" / lang / t / theme / "link.png", 1200, 627))
        deck_print = scratch(
            f"deck-{lang}-print.html", lang, "".join(slides), "light", "1920px 1080px"
        )
        case_print = scratch(
            f"case-{lang}-print.html", lang, pages.case_page(fx, lang), "light", "A4"
        )
        try:
            if png:
                with ThreadPoolExecutor(jobs) as pool:
                    list(
                        pool.map(
                            lambda a: shot(*a), [s for s in shots if f"/{lang}/" in s[1].as_posix()]
                        )
                    )
                made += [s[1] for s in shots if f"/{lang}/" in s[1].as_posix()]
            pdf(deck_print, out / "deck" / lang / "deck.pdf")
            pdf(case_print, out / "case" / lang / "case.pdf")
            made += [out / "deck" / lang / "deck.pdf", out / "case" / lang / "case.pdf"]
        finally:
            pass
    shutil.rmtree(work, ignore_errors=True)
    write(out / "index.html", index_page(fx))
    return made


def index_page(fx: Facts) -> str:
    rows = []
    for lang in copy.LANGS:
        ui = copy_social.UI[lang]
        links = [
            f'<a href="deck/{lang}/index.html">{ui["deck"]}</a> (<a href="deck/{lang}/deck.pdf">PDF</a>)',
            f'<a href="case/{lang}/index.html">{ui["case"]}</a> (<a href="case/{lang}/case.pdf">PDF</a>)',
        ] + [f'<a href="social/{lang}/{t}/light/1.png">{ui["social"]}: {t}</a>' for t in THEME_IDS]
        rows.append(f"<h2>{lang.upper()}</h2><ul>{''.join(f'<li>{x}</li>' for x in links)}</ul>")
    return pages.shell(
        "en",
        "triage-copilot presentation",
        "<main style='padding:48px;max-width:760px;font-size:18px'><h1>triage-copilot presentation</h1>"
        + "".join(rows)
        + "</main>",
        "fonts/",
        "auto",
    )
