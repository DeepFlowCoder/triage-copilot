"""Intent: the presentation is built from the result files and shows no hand-typed number (the
captain's plan: "un test que demuestra que cada número mostrado sale de los archivos de
resultados"); it uses only bundled fonts and gives every figure alt text. Expected values are read
straight from the files with plain json/csv, not through the code under test."""

import csv
import json
import shutil
import struct
import subprocess
from html.parser import HTMLParser

import pytest

from triage_copilot.deck import build, copy, copy_social, facts, pages, posts
from triage_copilot.evals import config as C

R = C.ROOT / "results"


class Visible(HTMLParser):
    """Text and alt text a reader meets; page counters marked data-structural are layout."""

    def __init__(self):
        super().__init__()
        self.text: list[str] = []
        self.skip = 0
        self.structural_end: list[str] = []
        self.stack: list[tuple[str, bool]] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("style", "script"):
            self.skip += 1
        if "aria-label" in a:
            self.text.append(a["aria-label"])
        if tag not in ("meta", "link", "br", "img", "line", "circle", "rect", "path"):
            self.stack.append((tag, "data-structural" in a))
            if "data-structural" in a:
                self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.skip -= 1
        if self.stack and self.stack[-1][0] == tag:
            _, structural = self.stack.pop()
            if structural:
                self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.text.append(data)


def unexplained(html: str, allowed: set[str]) -> set[str]:
    v = Visible()
    v.feed(html)
    return facts.numbers_in(" ".join(v.text)) - allowed


@pytest.fixture(scope="module")
def fx():
    return facts.load()


def all_pages(fx):
    for lang in copy.LANGS:
        yield from pages.deck_slides(fx, lang)
        yield pages.case_page(fx, lang)
        for theme in copy_social.SOCIAL:
            yield from pages.social_slides(fx, lang, theme)
            yield pages.link_image(fx, lang, theme)


def test_every_number_shown_comes_from_the_results(fx):
    # Figure labels register their numbers while the pages are built, so check after building.
    bad = {i: unexplained(h, fx.allowed) for i, h in enumerate(all_pages(fx))}
    bad = {i: n for i, n in bad.items() if n}
    assert not bad


def test_a_typed_number_is_caught(fx):
    html = pages.deck_slides(fx, "en")[1].replace("every complaint", "every 1234 complaint")
    assert unexplained(html, fx.allowed) == {"1234"}


def test_facts_match_the_result_files_read_directly(fx):
    test = json.loads((R / "cascade_test.json").read_text())
    summary = json.loads((R / "summary.json").read_text())
    flags = [json.loads(x) for x in (R / "gold_flags.jsonl").read_text().splitlines() if x]
    best = max(
        (m["bank"]["accuracy"]["value"], n) for n, m in summary["models"].items() if "bank" in m
    )
    spent = 0.0
    for f in (R / "spend.csv", R / "agent" / "spend.csv"):
        for row in csv.DictReader(f.read_text().splitlines()):
            if row["model"] != "TOTAL":
                spent += float(row["spent_usd"])
    assert fx.t["local_acc"] == f"{test['rows']['local_only']['accuracy']['value'] * 100:.1f}"
    assert next(r for r in fx.routes if r["kind"] == "llm")["name"] == best[1]
    assert fx.t["best_llm_acc"] == f"{best[0] * 100:.1f}"
    assert fx.t["flagged"] == str(len(flags))
    assert int(fx.t["disagree"]) + int(fx.t["no_majority"]) == len(flags)
    assert fx.t["spend_total"] == f"{spent:.2f}"


def test_before_and_after_per_draft_model_come_from_before_after_json(fx):
    ba = json.loads((R / "agent" / "before_after.json").read_text())
    assert [x["name"] for x in fx.before_after] == sorted(ba)
    for i, name in enumerate(sorted(ba), 1):
        for side in ("before", "after"):
            s = ba[name][side]
            assert fx.t[f"ba{i}_{side}"] == f"{s['faithful_drafts'] / s['n'] * 100:.0f}"
        assert fx.t[f"ba{i}_judge"] == ba[name]["judge"]


def test_the_faithful_slide_post_and_case_page_show_every_model_before_and_after(fx):
    ba = json.loads((R / "agent" / "before_after.json").read_text())
    for lang in copy.LANGS:
        slide = next(h for h in pages.deck_slides(fx, lang) if "agent_v2" in h)
        case = pages.case_page(fx, lang)
        post = posts.render_all(fx)[posts.DIR / "judge.md"]
        for name, c in ba.items():
            b, a = c["before"]["faithful_drafts"], c["after"]["faithful_drafts"]
            for html in (slide, case):
                v = Visible()
                v.feed(html)
                seen = " ".join(v.text)
                assert name in seen and f"{b}" in seen and f"{a}" in seen, (lang, name)
            assert f"from {b} to {a} for {name}" in post
            assert f"de {b} a {a} con {name}" in post


def test_pages_name_a_bundled_font_and_load_nothing_from_the_network(fx):
    html = build.pages.shell("en", "t", "".join(pages.deck_slides(fx, "en")), "fonts/", "light")
    for family, f in (
        ("Sans", "LiberationSans-Regular.ttf"),
        ("Sans", "LiberationSans-Bold.ttf"),
        ("Mono", "LiberationMono-Regular.ttf"),
    ):
        assert f"@font-face{{font-family:'Liberation {family}';src:url('fonts/{f}')" in html
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in html
    for f in (
        "LiberationSans-Regular.ttf",
        "LiberationSans-Bold.ttf",
        "LiberationMono-Regular.ttf",
    ):
        assert (build.FONTS / f).is_file()
    assert (build.FONTS / "OFL.txt").is_file()


def test_every_figure_has_alt_text_in_each_language(fx):
    for lang in copy.LANGS:
        names = {s["fig"] for s in copy.DECK[lang]} - {None, "stat"}
        for name in names:
            svg = pages.figure(name, fx, lang)
            assert 'role="img"' in svg
            label = svg.split('aria-label="', 1)[1].split('"', 1)[0]
            assert len(label) > 30
    en = pages.figure("eval", fx, "en").split('aria-label="')[1]
    es = pages.figure("eval", fx, "es").split('aria-label="')[1]
    assert en != es


def test_deck_has_about_thirteen_slides_in_both_languages(fx):
    assert len(pages.deck_slides(fx, "en")) == len(pages.deck_slides(fx, "es")) == 13


def test_post_drafts_in_the_repo_match_the_results(fx):
    for path, text in posts.render_all(fx).items():
        assert path.read_text(encoding="utf-8") == text, path.name


@pytest.mark.skipif(
    not (shutil.which("google-chrome") or shutil.which("chromium")), reason="no Chrome"
)
def test_slide_png_and_deck_pdf_have_the_promised_size(fx, tmp_path):
    html = tmp_path / "s.html"
    body = pages.deck_slides(fx, "es")[4]
    html.write_text(
        pages.shell("es", "t", body, build.FONTS.as_uri() + "/", "dark"), encoding="utf-8"
    )
    png = tmp_path / "s.png"
    build.shot(html, png, 1920, 1080)
    w, h = struct.unpack(">II", png.read_bytes()[16:24])
    assert (w, h) == (1920, 1080)
    out = tmp_path / "d.pdf"
    build.pdf(html, out)
    assert out.read_bytes().startswith(b"%PDF")


def _copy_results(tmp_path):
    for rel in (
        "data/MANIFEST.json",
        "data/labels.json",
        "results/pii_masking.json",
        "results/summary.json",
        "results/cascade_test.json",
        "results/cascade_sweep.json",
        "results/gold_flags.jsonl",
        "results/spend.csv",
        "results/agent/before_after.json",
        "results/agent/summary_v2.json",
        "results/agent/drafts.jsonl",
        "results/agent/spend.csv",
        "config/case.yaml",
        "config/prices.yaml",
    ):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(C.ROOT / rel, tmp_path / rel)
    shutil.copytree(C.ROOT / "docs" / "decisions", tmp_path / "docs" / "decisions")


def _edit_json(path, change):
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))


def _local_below(d):
    d["rows"]["local_only"]["accuracy"] = {"value": 0.30, "low": 0.28, "high": 0.32}


def _chosen_below(d):
    d["chosen"]["accuracy"] = d["llm_accuracy"]["value"] - 0.05


def _baseline_leads(d):
    top = max(d["sampled"]["bank"]["labels"], key=d["sampled"]["bank"]["labels"].get)
    d["sampled"]["bank"]["labels"][top] = 1990


def _other_llm(d):
    d["llm"] = "some-other-model"


def _cascade_pays_for_an_llm(d):
    d["rows"]["cascade"]["cost_per_1000_usd"] = 0.2


def _verifier_lost_luna_drafts(d):
    d["gpt-6-luna"]["after"]["faithful_drafts"] = 80
    d["gpt-6-luna"]["after"]["faithful_of_n_ci95"] = [0.71, 0.87]


def _verifier_made_luna_cheaper(d):
    d["gpt-6-luna"]["after"]["cost_per_1000_usd"] = 1.0


@pytest.mark.parametrize(
    "file, change, sentence",
    [
        ("results/cascade_test.json", _local_below, "scored above every language model"),
        ("results/cascade_sweep.json", _chosen_below, "at or above the language-model-only"),
        ("data/MANIFEST.json", _baseline_leads, "baseline is last"),
        ("results/cascade_test.json", _other_llm, "priced in the ROI is the cascade's own route"),
        ("results/cascade_test.json", _cascade_pays_for_an_llm, "model cost equals the local"),
        ("results/agent/before_after.json", _verifier_lost_luna_drafts, "lifted faithful drafts"),
        ("results/agent/before_after.json", _verifier_made_luna_cheaper, "costs more per draft"),
    ],
)
def test_a_comparison_that_stops_being_true_fails_the_build_naming_the_sentence(
    tmp_path, file, change, sentence
):
    _copy_results(tmp_path)
    facts.load(tmp_path)
    _edit_json(tmp_path / file, change)
    with pytest.raises(facts.ClaimError, match=sentence):
        facts.load(tmp_path)


@pytest.mark.skipif(
    not (shutil.which("google-chrome") or shutil.which("chromium")), reason="no Chrome"
)
# 500 px is the narrowest window headless Chrome opens, the nearest it gets to a phone.
@pytest.mark.parametrize("width", [500, 1280, 2400])
def test_viewable_deck_fits_the_window_without_growing_past_full_size(fx, tmp_path, width):
    page = tmp_path / "index.html"
    html = pages.shell(
        "en", "t", "".join(pages.deck_slides(fx, "en")), build.FONTS.as_uri() + "/", "auto"
    )
    # Measured after the page's own fit script has run, so it sees the rendered size.
    probe = (
        "<script>var p=document.createElement('pre');p.id='probe';"
        "p.textContent='w='+document.querySelector('.slide').getBoundingClientRect().width"
        "+';sw='+document.documentElement.scrollWidth;document.body.appendChild(p)</script>"
    )
    page.write_text(html.replace("</body>", probe + "</body>"), encoding="utf-8")
    dom = subprocess.run(
        [
            build.chrome_path(),
            "--headless",
            "--no-sandbox",
            "--disable-gpu",
            "--hide-scrollbars",
            f"--user-data-dir={tmp_path / 'p'}",
            f"--window-size={width},800",
            "--dump-dom",
            page.as_uri(),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout
    fit = float(dom.split("--fit: ", 1)[1].split(";", 1)[0])
    assert fit == pytest.approx(min(1.0, width / 1920), abs=0.01)
    probe_text = dom.split('<pre id="probe">', 1)[1].split("</pre>", 1)[0]
    shown, scroll = (float(x.split("=")[1]) for x in probe_text.split(";"))
    assert shown == pytest.approx(min(width, 1920), abs=2)
    assert scroll <= width
