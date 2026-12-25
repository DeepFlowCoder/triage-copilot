"""The always-on GitHub Pages copy of the demo: the 14 precomputed examples, the evals and agent
tables and the ROI calculator, built from committed files."""

import html
import json
import re
import shutil
import subprocess
from dataclasses import asdict

import pytest

from triage_copilot.demo import app as A
from triage_copilot.demo import examples as EX
from triage_copilot.demo import pages as P
from triage_copilot.demo import roi as R
from triage_copilot.demo import site
from triage_copilot.demo import texts as T
from triage_copilot.evals import config as EC

NODE = shutil.which("node")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    site.build(out)
    return out


PAGES = {"index.html": "Probar", "evals/index.html": "Evals", "roi/index.html": "ROI"}


def read(built, name):
    return (built / name).read_text(encoding="utf-8")


def test_the_static_copy_links_its_own_pages_and_kit_not_the_served_routes(built):
    """Intent: the Pages copy has no server, so its links must stay inside the copy (relative)."""
    for name in (*PAGES, "bandeja/index.html", "kit/bandeja.html"):
        page = read(built, name)
        local = [r for r in re.findall(r'href="([^"]+)"', page) if "://" not in r]
        assert local and not [r for r in local if r.startswith("/")], name
    assert 'href="kit/bandeja.html"' in read(built, "index.html")
    assert 'href="../evals/"' in read(built, "roi/index.html")


def test_every_page_of_the_copy_has_the_same_navigation_as_the_live_app(built):
    """Intent: the same navigation in the live demo, the Pages copy and the Bandeja."""
    labels = [("Probar"), ("Evals"), ("ROI"), ("Bandeja")]
    for name, current in {**PAGES, "bandeja/index.html": "Bandeja"}.items():
        nav = re.search(r"<nav[^>]*>(.*?)</nav>", read(built, name), re.S).group(1)
        links = re.findall(r'<a href="([^"]+)"( aria-current="page")?>([^<]+)</a>', nav)
        assert [label for _, _, label in links] == labels
        assert [label for _, c, label in links if c] == [current]


def test_probar_shows_each_precomputed_example_from_the_same_result_the_live_app_gives(built):
    rows = EX.load()
    assert len(rows) == 14
    page = read(built, "index.html")
    assert '<html lang="es">' in page and page.count("<option value=") == 14
    assert 'data-results="triage.json"' in page
    results = json.loads(read(built, "triage.json"))
    demo = A.Demo(A.Settings())
    assert results == [demo.precomputed(ex).as_json() for ex in rows]
    block = re.search(r'id="examples-data">(.*?)</script>', page, re.S).group(1)
    shown = json.loads(block)
    assert [e["complaint"] for e in shown] == [ex["complaint"] for ex in rows]
    assert all(r["reply"] and r["verdict"].startswith("Cascada:") for r in results)


def test_every_cell_of_the_evals_and_agent_tables_is_on_the_page_in_its_row(built):
    page = read(built, "evals/index.html") + read(built, "roi/index.html")
    shown = [
        [html.unescape(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row)]
        for row in re.findall(r"<tr>(.*?)</tr>", page)
    ]
    expected = []
    for path in (EC.RESULTS / "table.md", EC.RESULTS / "agent" / "table.md"):
        for ln in path.read_text(encoding="utf-8").splitlines():
            if ln.startswith("|") and not set(ln) <= set("|-: "):
                expected.append([c.strip() for c in ln.strip().strip("|").split("|")])
    roi_header = ["", "US$ al mes"]
    assert shown == expected + [roi_header]
    assert (built / "cost_curve.png").stat().st_size > 0


def run_js(expr: str) -> dict:
    out = subprocess.run(
        [NODE, "-e", f"const r=require({json.dumps(str(P.ASSETS / 'roi.js'))});{expr}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout)


@pytest.mark.skipif(NODE is None, reason="node is needed to run the page's JavaScript")
@pytest.mark.parametrize(
    "a",
    [
        R.Assumptions(),
        R.Assumptions(1000, 6, 30, 1, 0.6, 0.5),
        R.Assumptions(0, 4, 20, 1, 0.7, 0.2323),
        R.Assumptions(250000, 0.5, 80, 2.5, 0, 1.25),
        R.Assumptions(5000, 4, 20, 1, 1, 0.2323),
    ],
)
def test_the_calculator_in_the_browser_matches_the_python_one(a):
    expected = asdict(R.compute(a))
    got = run_js(f"console.log(JSON.stringify(r.compute({json.dumps(asdict(a))})))")
    assert got == pytest.approx(expected, rel=1e-12, abs=1e-12)


@pytest.mark.skipif(NODE is None, reason="node is needed to run the page's JavaScript")
def test_the_calculator_text_is_the_demo_text():
    a = R.Assumptions()
    rows = run_js(f"console.log(JSON.stringify(r.text(r.compute({json.dumps(asdict(a))}))))")
    lines = T.roi_text(R.compute(a)).replace("**", "").splitlines()[2:6]
    expected = [[c.strip() for c in ln.strip("|").split("|")] for ln in lines]
    assert rows == expected


@pytest.mark.skipif(NODE is None, reason="node is needed to run the page's JavaScript")
@pytest.mark.parametrize(
    "bad",
    [
        {"complaints_per_month": -1},
        {"local_share": 1.5},
        {"hourly_cost_usd": float("nan")},
    ],
)
def test_impossible_assumptions_are_rejected_in_the_browser_too(bad):
    a = asdict(R.Assumptions()) | bad
    literal = json.dumps(a)  # Python writes NaN, which JavaScript reads as the number
    with pytest.raises(subprocess.CalledProcessError):
        subprocess.run(
            [NODE, "-e", f"require({json.dumps(str(P.ASSETS / 'roi.js'))}).compute({literal})"],
            capture_output=True,
            check=True,
        )
    with pytest.raises(ValueError):
        R.compute(R.Assumptions(**a))


def test_the_page_defaults_are_the_python_defaults(built):
    page = read(built, "roi/index.html")
    for name, value in asdict(R.Assumptions()).items():
        assert re.search(rf'id="roi-{name}"[^>]*value="{value:g}"', page), name


def test_the_sweep_chart_draws_both_lines_with_colors_the_stylesheet_defines(built):
    page = read(built, "evals/index.html")
    css = read(built, "site.css")
    used = re.findall(r'<polyline class="(chart-\d)"', page)
    assert len(used) == 2 and len(set(used)) == 2
    for klass in used:
        assert re.search(rf"\.{klass}\s*\{{\s*stroke:\s*var\(--{klass}\)", css), klass
        # one definition for light and one for dark
        assert len(re.findall(rf"--{klass}:\s*#[0-9a-f]{{6}}", css)) == 2
