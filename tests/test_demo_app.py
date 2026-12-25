"""The public app: Probar, live-mode limits with fallback, and the HTTP smoke test."""

import http.server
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


def request(ip="203.0.113.7"):
    return SimpleNamespace(headers={"x-forwarded-for": f"10.0.0.1, {ip}"}, client=None)


def first(demo):
    return demo.example_names()[0]


def test_a_precomputed_example_shows_the_cascade_answer_the_reply_and_its_sources():
    demo, live = make()
    verdict, reply, sources, meter = demo.run(first(demo), "", A.PRECOMPUTED)
    ex = demo.examples[0]
    assert ex["cascade"]["label"] in verdict and ex["true_label"] in verdict
    assert reply.startswith(ex["reply"]["greeting"]) and "[policy:" in reply
    assert all(i in sources for i in ex["sources"]) and "no hizo llamadas" in meter
    assert live.calls == 0


def test_pasted_text_in_precomputed_mode_gets_only_the_local_cascade():
    demo, live = make()
    verdict, reply, _, _ = demo.run(first(demo), PASTE, A.PRECOMPUTED)
    assert "Cascada:" in verdict and "modo en vivo" in reply and live.calls == 0


@pytest.mark.parametrize("bad", ["short", "x" * 3001])
def test_a_paste_outside_the_length_limits_is_refused_before_any_model(bad):
    demo, live = make()
    assert "entre 30 y 3000" in demo.run(first(demo), bad, A.LIVE, request())[0]
    assert live.calls == 0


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
    verdict, reply, _, _ = demo.run(first(demo), paste, A.LIVE, request())
    assert live.calls == 1 and reply == "Hello [complaint]"
    sent = live.texts[0]
    assert all(o not in sent and o not in verdict for o in originals + ["b.perez"])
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
        assert noted in verdict


def test_text_the_old_check_still_finds_after_masking_is_refused_as_before():
    """Intent: never weaker than today's refusal."""
    leaky = Masked(PASTE + " card 4111 1111 1111 1111", {"PERSON": 1}, "en")
    demo, live = make()
    demo.settings.masker = lambda text: leaky
    out = demo.run(first(demo), PASTE + " Ana Pérez", A.LIVE, request())
    assert "datos personales" in out[0] and live.calls == 0


def test_masking_also_protects_the_local_only_path():
    """Intent: the default Precalculado mode classifies the masked text, and the page shows it."""
    demo, live = make()
    seen = []

    class SpyCascade:
        def predict(self, texts):
            seen.extend(texts)
            return SimpleNamespace(labels=["Other service problem"], confidence=[0.5])

    demo._cascade = SpyCascade()
    verdict = demo.run(first(demo), PASTE + " Call me at (415) 555-0132.", A.PRECOMPUTED)[0]
    assert seen == [PASTE + " Call me at [PHONE]."]
    assert "Enmascaré 1 teléfono" in verdict and "555-0132" not in verdict and live.calls == 0


def test_the_probar_notice_says_google_may_read_and_use_what_a_free_key_sends():
    """Intent: approved privacy plan, answer "decir"; the Gemini API terms, Unpaid Services."""
    page = TestClient(A.create_app(A.Settings(live_key=False))).get("/config").json()
    shown = [str(c["props"].get("value")) for c in page["components"] if c["type"] == "markdown"]
    notice = next(text for text in shown if "Evita pegar datos personales" in text)
    assert "clave gratuita" in notice
    assert "Google puede leerlo" in notice and "usarlo para mejorar sus productos" in notice
    assert "[sus términos](https://ai.google.dev/gemini-api/terms) piden no enviarle" in notice


def test_live_mode_returns_the_agents_reply_with_tokens_cost_and_latency():
    demo, live = make()
    verdict, reply, _, meter = demo.run(first(demo), PASTE, A.LIVE, request())
    assert reply == "Hello [complaint]" and live.calls == 1
    assert "3 llamadas" in meter and "300" in meter and "US$0.00020" in meter and "1.5 s" in meter


def test_the_eleventh_live_request_of_a_visitor_falls_back_to_the_local_cascade():
    demo, live = make()
    for _ in range(10):
        demo.run(first(demo), PASTE, A.LIVE, request())
    verdict, reply, _, meter = demo.run(first(demo), PASTE, A.LIVE, request())
    assert "límite de 10" in verdict and "Cascada:" in verdict and "modo en vivo" in reply
    assert live.calls == 10
    assert demo.run(first(demo), PASTE, A.LIVE, request("198.51.100.9"))[1] == "Hello [complaint]"


def test_the_visitor_is_the_last_forwarded_address_so_a_client_cannot_pick_its_own():
    demo, live = make(per_visitor=1)
    spoof = SimpleNamespace(headers={"x-forwarded-for": "1.1.1.1, 203.0.113.7"}, client=None)
    spoof2 = SimpleNamespace(headers={"x-forwarded-for": "2.2.2.2, 203.0.113.7"}, client=None)
    demo.run(first(demo), PASTE, A.LIVE, spoof)
    assert "límite" in demo.run(first(demo), PASTE, A.LIVE, spoof2)[0]


def test_without_a_key_or_when_the_model_fails_the_visitor_gets_the_local_cascade():
    for demo in (make(live_key=False)[0], make(fail=True)[0]):
        verdict, reply, _, _ = demo.run(first(demo), PASTE, A.LIVE, request())
        assert (
            "Cascada:" in verdict
            and "modo en vivo" in reply
            and "solo el resultado del modelo local" in verdict
        )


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
            with urllib.request.urlopen(server + self.path) as resp:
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

        def log_message(self, *a):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Broken)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        problems = smoke.run(f"http://127.0.0.1:{httpd.server_port}")
    finally:
        httpd.shutdown()
    assert len(problems) >= 4 and all("500" in p for p in problems)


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
