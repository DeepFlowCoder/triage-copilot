"""Intent: the always-on Pages copy holds the Bandeja, with corrections kept in the browser and the
same review files exported (the captain's ask and the approved plan's part "pages-y-presentacion"),
and its numbers come from the committed files."""

import functools
import json
import re
import shutil
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from triage_copilot.deck import facts as deck_facts
from triage_copilot.demo import bandeja as B
from triage_copilot.demo import site
from triage_copilot.evals import config as EC

NODE = shutil.which("node")
CHROME = shutil.which("google-chrome") or shutil.which("chromium")
WHO, WHEN = "Ana Soporte", "2026-12-22T10:00:00+00:00"
# Complaint 18407102 has three drafts, claude-haiku-5-5 has six claims, and its CFPB label is
# "Trouble accessing funds in your mobile or digital wallet" (tests/test_bandeja.py).
CID, MODEL, CLAIMS = 18407102, "claude-haiku-5-5", 6


@pytest.fixture(scope="module")
def bandeja():
    return B.Bandeja()


@pytest.fixture(scope="module")
def built(tmp_path_factory, bandeja):
    out = tmp_path_factory.mktemp("site")
    site.build(out, bandeja=bandeja)
    return out


@pytest.fixture(scope="module")
def bundle(built):
    return json.loads((built / "bandeja" / "bundle.json").read_text(encoding="utf-8"))


def line(cid, field, after):
    return {"id": cid, "field": field, "before": None, "after": after, "reviewer": WHO, "at": WHEN}


def a_review_log(bandeja):
    cfpb = bandeja.complaints()[CID]["cfpb_label"]
    other = next(label for label in bandeja.labels if label != cfpb)
    drop = next(i for i in bandeja.complaints() if i != CID)
    keep = next(i for i in bandeja.complaints() if i not in (CID, drop))
    claims = [line(CID, f"claim:{MODEL}:{n}", n != 2) for n in range(1, CLAIMS + 1)]
    return (
        [
            line(CID, "final_label", cfpb),
            line(CID, "final_label", other),  # the last decision for a complaint wins
            line(drop, "final_label", B.NO_DECISION),
            line(keep, "final_label", bandeja.complaints()[keep]["cfpb_label"]),
            line(keep, "translation", "wrong"),
            line(CID, "draft:" + MODEL, "approved"),
            line("N-abc", "final_label", other),  # a new complaint is never exported
            *claims[:3],  # a draft with only some claims rated is not a judge rating
        ]
        + claims
    )


def test_the_bundle_holds_the_200_gold_candidates_with_drafts_and_predictions(bundle, bandeja):
    assert len(bundle["complaints"]) == len(bundle["details"]) == 200
    assert bundle["complaints"] == bandeja.listing()
    detail = bundle["details"][str(CID)]
    assert [d["model"] for d in detail["drafts"]] == [d["model"] for d in bandeja.drafts_of(CID)]
    assert len(detail["drafts"]) == 3
    assert detail["local_label"] == bandeja.complaints()[CID]["local_label"]
    assert bundle["config"]["storage"] == "browser" and bundle["config"]["live"] is False
    assert [e["id"] for e in bundle["examples"]] == [18459922, 18587231]


def test_the_page_points_at_files_beside_it_so_it_works_under_any_pages_path(built):
    page = (built / "bandeja" / "index.html").read_text(encoding="utf-8")
    refs = re.findall(r'(?:src|href)="([^"]+)"', page)
    assert refs and not [r for r in refs if r.startswith("/")]
    for ref in refs:
        if not ref.endswith("/") and "://" not in ref and not ref.startswith("data:"):
            assert (built / "bandeja" / ref).exists(), ref
    assert 'data-bundle="bundle.json"' in page


@pytest.mark.skipif(NODE is None, reason="node is needed to run the page's JavaScript")
def test_the_browser_writes_the_same_review_files_as_the_python_exporter(bandeja):
    log = a_review_log(bandeja)
    cfpb = {i: c["cfpb_label"] for i, c in bandeja.complaints().items()}
    drafts = [
        {"id": r["id"], "model": r["model"], "claims": len(r["draft"]["claims"])}
        for r in bandeja.draft_rows()
        if r.get("draft")
    ]
    script = (
        f"const f = require({json.dumps(str(B.STATIC / 'review_files.js'))});"
        f"console.log(JSON.stringify(f.files({json.dumps(log)}, {json.dumps(cfpb)},"
        f" {json.dumps(drafts)})))"
    )
    got = json.loads(
        subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True).stdout
    )
    expected = bandeja.export(log)
    assert got == expected
    assert expected["judge_ratings.jsonl"].count("\n") == 1  # only the fully rated draft
    assert '"decision": "relabel"' in expected["gold_review.jsonl"]
    assert "N-abc" not in "".join(expected.values())


def test_the_kit_page_counts_come_from_the_bundle_and_its_picture_is_optional(built, bundle):
    page = (built / "kit" / "bandeja.html").read_text(encoding="utf-8")
    n = len(bundle["complaints"])
    flagged = sum(c["flagged"] for c in bundle["complaints"])
    drafts = sum(c["drafts"] for c in bundle["complaints"])
    assert f"{flagged} de {n} quejas" in page
    text = " ".join(page.split())
    assert f"{n} quejas públicas" in text and f"{drafts} borradores" in text
    assert "<img" not in page  # no Chrome in this build, so no picture is promised


def test_the_gold_numbers_the_kit_and_the_slide_state_are_the_results_files_numbers(bundle):
    gold = [json.loads(x) for x in (EC.DATA / "gold_candidates.jsonl").read_text().splitlines()]
    flags = (EC.RESULTS / "gold_flags.jsonl").read_text().splitlines()
    assert len(bundle["complaints"]) == len(gold)
    assert sum(c["flagged"] for c in bundle["complaints"]) == len(flags)
    fx = deck_facts.load()
    drafted = {c["id"] for c in bundle["complaints"] if c["drafts"]}
    assert fx.t["n_drafted"] == str(len(drafted))
    assert fx.t["gold_n"] == str(len(gold)) and fx.t["flagged"] == str(len(flags))


@pytest.mark.skipif(CHROME is None, reason="Chrome renders the page and its screenshot")
def test_the_static_page_loads_its_bundle_and_the_screenshot_shows_it(built, tmp_path, bundle):
    out = tmp_path / "site"
    shutil.copytree(built, out)
    png = site.screenshot(
        out, next(c["id"] for c in bundle["complaints"] if c["drafts"]), (900, 700)
    )
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and png.stat().st_size > 20_000

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(out)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        dom = subprocess.run(
            [
                CHROME,
                "--headless",
                "--no-sandbox",
                "--disable-gpu",
                "--virtual-time-budget=8000",
                "--dump-dom",
                f"http://127.0.0.1:{server.server_port}/bandeja/index.html",
            ],
            capture_output=True,
            text=True,
            timeout=90,
            check=True,
        ).stdout
    finally:
        server.shutdown()
        server.server_close()
    assert "Todas · 200" in dom and "Por revisar · 102" in dom
    assert 'id="new-btn"' in dom and re.search(r'id="new-btn"[^>]*hidden', dom)
