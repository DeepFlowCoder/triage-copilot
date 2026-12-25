"""The public app: Probar and POST /api/triage, live-mode limits with fallback, and the HTTP smoke
test."""

import html
import http.server
import re
import socket
import threading
import urllib.request
from types import SimpleNamespace

import pytest
import uvicorn
from fastapi.testclient import TestClient

from triage_copilot.demo import app as A
from triage_copilot.demo import smoke
from triage_copilot.demo.limits import Limiter, MemoryUsage, visitor_id
from triage_copilot.demo.live import LiveResult
from triage_copilot.privacy.mask import Masked

PASTE = (
    "The company froze my wallet after I verified my identity and nobody answers my messages "
    "about when I can withdraw my balance."
)


class FakeLive:
    def __init__(self, fail=False):
        self.calls, self.fail, self.texts = 0, fail, []

    def run(self, text):
        self.calls += 1
        self.texts.append(text)
        if self.fail:
            raise RuntimeError("quota")
        return LiveResult(
            "Other service problem",
            "local",
            0.5,
            "Hello [complaint]",
            [],
            {},
            [],
            3,
            300,
            60,
            0.0002,
            1.5,
        )


def make(live_key=True, fail=False, per_visitor=10, total=200):
    live = FakeLive(fail)
    settings = A.Settings(
        live_key=live_key,
        limiter=Limiter(MemoryUsage(), per_visitor, total),
        salt="s",
        live_factory=lambda: live,
    )
    return A.Demo(settings), live


def visitor(ip="203.0.113.7"):
    """The address the app takes from Cloud Run's X-Forwarded-For, which appends the real one."""
    return A.client_ip(SimpleNamespace(headers={"x-forwarded-for": f"10.0.0.1, {ip}"}, client=None))


def test_a_precomputed_example_shows_the_cascade_answer_the_reply_and_its_sources():
    demo, live = make()
    out = demo.run(0, "", A.PRECOMPUTED)
    ex = demo.examples[0]
    assert ex["cascade"]["label"] in out.verdict and ex["true_label"] in out.cfpb
    assert out.reply.startswith(ex["reply"]["greeting"]) and "[policy:" in out.reply
    assert set(out.sources) == set(ex["sources"]) and "no hizo llamadas" in out.meter
    assert live.calls == 0


def test_the_cascade_answer_names_the_category_in_spanish_with_the_cfpbs_name_beside_it():
    """Intent: category names in Spanish on screen with the CFPB name beside, data unchanged."""
    demo, _ = make()
    ex = next(e for e in demo.examples if e["true_label"] == "Fraud or scam")
    out = demo.precomputed(ex)
    assert out.cfpb == "Fraude o estafa (Fraud or scam)"
    assert out.verdict.startswith("Cascada: Fraude o estafa (Fraud or scam) · confianza")


def test_pasted_text_in_precomputed_mode_gets_only_the_local_cascade():
    demo, live = make()
    out = demo.run(0, PASTE, A.PRECOMPUTED)
    assert out.verdict.startswith("Cascada:") and "modo en vivo" in out.reply and live.calls == 0
    assert "ningún modelo externo" in out.notice


@pytest.mark.parametrize("bad", ["short", "x" * 3001])
def test_a_paste_outside_the_length_limits_is_refused_before_any_model(bad):
    demo, live = make()
    with pytest.raises(A.Refused, match="entre 30 y 3000"):
        demo.run(0, bad, A.LIVE, visitor())
    assert live.calls == 0


def test_nothing_chosen_and_nothing_pasted_is_refused():
    demo, _ = make()
    for example in (None, -1, len(demo.examples)):
        with pytest.raises(A.Refused, match="Elige una queja"):
            demo.run(example, "  ", A.PRECOMPUTED)


def test_a_paste_with_personal_data_reaches_the_model_only_masked_and_the_page_says_so():
    """Intent: mask instead of refuse; the model sees only masked text and the page shows it."""
    demo, live = make()
    originals = [
        "ana.perez@example.com",
        "4111 1111 1111 1111",
        "(415) 555-0132",
        "123-45-6789",
        "Ana Perez",
        "98765432101",
    ]
    paste = (
        PASTE
        + " My email is ana.perez@example.com and my card is 4111 1111 1111 1111."
        + " Call (415) 555-0132. SSN 123-45-6789. My name is Ana Perez."
        + " The account number is 98765432101. My other email is b.perez@example.com."
    )
    out = demo.run(0, paste, A.LIVE, visitor())
    assert live.calls == 1 and out.reply == "Hello [complaint]"
    sent = live.texts[0]
    shown = out.masking + out.masked_text + out.verdict
    assert all(o not in sent and o not in shown for o in originals + ["b.perez"])
    assert out.masked_text == sent
    for placeholder in ["[EMAIL]", "[CARD]", "[PHONE]", "[SSN]", "[PERSON]", "[ACCOUNT]"]:
        assert placeholder in sent
    for noted in [
        "1 tarjeta",
        "2 correos",
        "1 teléfono",
        "1 SSN",
        "1 nombre",
        "1 número de cuenta",
    ]:
        assert noted in out.masking


def test_a_paste_with_nothing_to_mask_shows_no_masked_copy():
    demo, _ = make()
    out = demo.run(0, PASTE, A.PRECOMPUTED)
    assert out.masking == "" and out.masked_text is None


def test_text_the_old_check_still_finds_after_masking_is_refused_as_before():
    """Intent: never weaker than today's refusal."""
    leaky = Masked(PASTE + " card 4111 1111 1111 1111", {"PERSON": 1}, "en")
    demo, live = make()
    demo.settings.masker = lambda text: leaky
    with pytest.raises(A.Refused, match="datos personales"):
        demo.run(0, PASTE + " Ana Pérez", A.LIVE, visitor())
    assert live.calls == 0


def test_masking_also_protects_the_local_only_path():
    """Intent: the default Precalculado mode classifies the masked text, and the page shows it."""
    demo, live = make()
    seen = []

    class SpyCascade:
        def predict(self, texts):
            seen.extend(texts)
            return SimpleNamespace(labels=["Other service problem"], confidence=[0.5])

    demo._cascade = SpyCascade()
    out = demo.run(0, PASTE + " Call me at (415) 555-0132.", A.PRECOMPUTED)
    assert seen == [PASTE + " Call me at [PHONE]."]
    assert "Enmascaré 1 teléfono" in out.masking and "555-0132" not in out.masked_text
    assert live.calls == 0


def test_probar_says_google_may_read_and_use_what_a_free_key_sends():
    """Intent: approved privacy plan, answer "decir"; the Gemini API terms, Unpaid Services."""
    page = TestClient(A.create_app(A.Settings(live_key=False))).get("/").text
    text = html.unescape(page)
    assert "clave gratuita" in text
    assert "Google puede leerlo" in text and "usarlo para mejorar sus productos" in text
    assert "sus términos piden no enviarle datos personales" in text
    assert 'href="https://ai.google.dev/gemini-api/terms"' in page


def test_live_mode_returns_the_agents_reply_with_tokens_cost_and_latency():
    demo, live = make()
    out = demo.run(0, PASTE, A.LIVE, visitor())
    assert out.reply == "Hello [complaint]" and live.calls == 1
    meter = out.meter
    assert "3 llamadas" in meter and "300" in meter and "US$0.00020" in meter and "1.5 s" in meter


def test_the_eleventh_live_request_of_a_visitor_falls_back_to_the_local_cascade():
    demo, live = make()
    for _ in range(10):
        demo.run(0, PASTE, A.LIVE, visitor())
    out = demo.run(0, PASTE, A.LIVE, visitor())
    assert "límite de 10" in out.notice and out.verdict.startswith("Cascada:")
    assert "modo en vivo" in out.reply and live.calls == 10
    assert demo.run(0, PASTE, A.LIVE, visitor("198.51.100.9")).reply == "Hello [complaint]"


def test_the_visitor_is_the_last_forwarded_address_so_a_client_cannot_pick_its_own():
    demo, live = make(per_visitor=1)
    spoof = SimpleNamespace(headers={"x-forwarded-for": "1.1.1.1, 203.0.113.7"}, client=None)
    spoof2 = SimpleNamespace(headers={"x-forwarded-for": "2.2.2.2, 203.0.113.7"}, client=None)
    demo.run(0, PASTE, A.LIVE, A.client_ip(spoof))
    assert "límite" in demo.run(0, PASTE, A.LIVE, A.client_ip(spoof2)).notice


def test_without_a_key_or_when_the_model_fails_the_visitor_gets_the_local_cascade():
    for demo in (make(live_key=False)[0], make(fail=True)[0]):
        out = demo.run(0, PASTE, A.LIVE, visitor())
        assert out.verdict.startswith("Cascada:") and "modo en vivo" in out.reply
        assert "solo el resultado del modelo local" in out.notice


@pytest.fixture(scope="module")
def client():
    return TestClient(A.create_app(A.Settings(live_key=False)))


def test_post_api_triage_answers_an_example_and_a_pasted_complaint(client):
    example = client.post("/api/triage", json={"example": 3}).json()
    assert example["verdict"].startswith("Cascada:") and "Fraud or scam" in example["cfpb"]
    assert example["sources"] and example["reply"]
    pasted = client.post("/api/triage", json={"text": PASTE, "mode": "live"}).json()
    assert "El modo en vivo no está activo" in pasted["notice"]
    assert pasted["verdict"].startswith("Cascada:")


def test_post_api_triage_refuses_a_bad_request_with_its_reason(client):
    short = client.post("/api/triage", json={"text": "short"})
    assert short.status_code == 422 and "entre 30 y 3000" in short.json()["detail"]
    assert client.post("/api/triage", json={}).status_code == 422
    assert client.post("/api/triage", json={"example": 0, "mode": "other"}).status_code == 422
    assert client.post("/api/triage", json={"text": "x" * 12_001}).status_code == 422


def test_every_page_carries_the_same_navigation_with_its_own_page_marked(client):
    nav = re.compile(r"<nav[^>]*>(.*?)</nav>", re.S)
    seen = {}
    for path, name in {
        "/": "Probar",
        "/evals": "Evals",
        "/roi": "ROI",
        "/bandeja": "Bandeja",
    }.items():
        page = client.get(path)
        assert page.status_code == 200
        links = re.findall(
            r'<a href="([^"]+)"( aria-current="page")?>([^<]+)</a>', nav.search(page.text).group(1)
        )
        seen[path] = [(href, label) for href, _, label in links]
        assert [label for _, current, label in links if current] == [name]
    assert len(set(map(tuple, seen.values()))) == 1
    assert [label for _, label in seen["/"]] == ["Probar", "Evals", "ROI", "Bandeja"]


@pytest.fixture(scope="module")
def server():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = A.create_app(A.Settings(live_key=False))
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    while not srv.started:
        thread.join(0.05)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(10)


def test_the_smoke_test_passes_against_a_healthy_app(server):
    assert smoke.run(server) == []


def test_the_smoke_test_passes_behind_a_front_end_that_keeps_paths_ending_in_z(server):
    # Cloud Run's front end answers some paths ending in z, such as /healthz, with its own 404.
    class CloudRunFront(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.split("?")[0].endswith("z"):
                self.send_response(404)
                self.end_headers()
                return
            self.relay(None)

        def do_POST(self):
            self.relay(self.rfile.read(int(self.headers["content-length"])))

        def relay(self, data):
            req = urllib.request.Request(
                server + self.path, data=data, headers={"content-type": "application/json"}
            )
            with urllib.request.urlopen(req) as resp:
                status, body = resp.status, resp.read()
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), CloudRunFront)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        problems = smoke.run(f"http://127.0.0.1:{httpd.server_port}")
    finally:
        httpd.shutdown()
    assert problems == []


def test_the_smoke_test_fails_against_an_app_that_answers_500():
    class Broken(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(500)
            self.end_headers()

        do_POST = do_GET

        def log_message(self, *a):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Broken)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        problems = smoke.run(f"http://127.0.0.1:{httpd.server_port}")
    finally:
        httpd.shutdown()
    assert len(problems) >= 6 and all("500" in p for p in problems)


def test_two_instances_started_from_the_same_environment_count_one_visitor_together(monkeypatch):
    from bq_fake import FakeBigQuery

    shared = FakeBigQuery()
    monkeypatch.setattr("google.cloud.bigquery.Client", lambda project=None: shared)
    monkeypatch.setenv("TRIAGE_BQ_PROJECT", "proj")
    monkeypatch.setenv("TRIAGE_BQ_DATASET", "triage")
    monkeypatch.setenv("VISITOR_SALT", "stable")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    first, second = A.Settings.from_environment(), A.Settings.from_environment()
    ip = "203.0.113.7"
    for _ in range(10):
        assert first.limiter.take(visitor_id(ip, first.salt)).allowed
    assert not second.limiter.take(visitor_id(ip, second.salt)).allowed


def test_a_cloud_start_without_a_visitor_salt_is_refused(monkeypatch):
    monkeypatch.setenv("TRIAGE_BQ_PROJECT", "proj")
    monkeypatch.setenv("TRIAGE_BQ_DATASET", "triage")
    monkeypatch.delenv("VISITOR_SALT", raising=False)
    with pytest.raises(RuntimeError, match="VISITOR_SALT"):
        A.Settings.from_environment()
