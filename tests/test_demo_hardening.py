"""Intent: the public app refuses oversized bodies, does not recompute Calidad for the same
registro, and sends browser security headers on every page and API answer (TRC-68 part
ci-dependencias, items 4 and 5; part una-interfaz drops Gradio, so no page needs inline
scripts)."""

import re

import pytest
from fastapi.testclient import TestClient

from triage_copilot.demo import app as A
from triage_copilot.demo.bandeja import Bandeja
from triage_copilot.demo.hardening import MAX_BODY_BYTES
from triage_copilot.demo.limits import Limiter, MemoryUsage

ENTRY = {
    "id": 18407102,
    "field": "final_label",
    "before": None,
    "after": "Fraud or scam",
    "reviewer": "Ana Soporte",
    "at": "2026-12-22T10:00:00+00:00",
}


@pytest.fixture(scope="module")
def client():
    settings = A.Settings(
        live_key=False,
        limiter=Limiter(MemoryUsage(), 10, 200),
        salt="s",
        live_factory=lambda: None,
        review_log=None,
    )
    return TestClient(A.create_app(settings))


@pytest.mark.parametrize("path", ["/api/quality", "/api/bandeja/export"])
def test_a_body_over_one_megabyte_gets_413_before_it_is_parsed(client, path):
    padding = "x" * (MAX_BODY_BYTES + 1)
    r = client.post(path, content=b'{"log": [], "pad": "' + padding.encode() + b'"}')
    assert r.status_code == 413


def test_a_chunked_body_over_one_megabyte_gets_413_without_a_content_length(client):
    def chunks():
        for _ in range(MAX_BODY_BYTES // 100_000 + 2):
            yield b" " * 100_000

    r = client.post("/api/quality", content=chunks())
    assert r.status_code == 413


def test_a_body_under_the_limit_still_works(client):
    assert client.post("/api/quality", json={"log": [ENTRY]}).status_code == 200


def test_quality_for_the_same_log_is_computed_once(client, monkeypatch):
    calls = []
    real = Bandeja._quality

    def counting(self, log):
        calls.append(1)
        return real(self, log)

    monkeypatch.setattr(Bandeja, "_quality", counting)
    log = [{**ENTRY, "after": "Money was not available when promised"}]
    first = client.post("/api/quality", json={"log": log}).json()
    second = client.post("/api/quality", json={"log": log}).json()
    other = client.post("/api/quality", json={"log": [{**ENTRY, "reviewer": "Luis"}]}).json()
    assert first == second and len(calls) == 2
    assert other["decisions"] == 1


@pytest.mark.parametrize(
    "path", ["/", "/evals", "/roi", "/bandeja", "/assets/site.css", "/bandeja/assets/bandeja.js"]
)
def test_every_page_and_its_files_carry_a_csp_and_the_other_headers(client, path):
    h = client.get(path).headers
    assert "script-src 'self'" in h["content-security-policy"]
    assert "unsafe-inline" not in h["content-security-policy"]
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"


@pytest.mark.parametrize("path", ["/", "/evals", "/roi", "/bandeja"])
def test_no_page_needs_an_inline_script_or_style_attribute_the_csp_would_block(client, path):
    page = client.get(path).text
    scripts = re.findall(r"<script([^>]*)>", page)
    assert all("src=" in a or 'type="application/json"' in a for a in scripts)
    assert " style=" not in page and "<style" not in page
