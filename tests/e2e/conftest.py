"""A real browser against the real app, started without any model key.

Intent: the captain's ask that companies correct the model in the Bandeja (TRC-43) and that
text is masked before any model (TRC-39), checked as a person meets them, before the interface
changes. Journeys here run only with `pytest -m e2e`; ci.yml's `browser` job does that with the
runner's Chrome.
"""

import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest
from playwright.sync_api import sync_playwright

START_TIMEOUT_S = 180
# What a keyless instance must run on: no Gemini key, no BigQuery, no tracing backend.
SCRUBBED = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "TRIAGE_BQ_PROJECT", "TRIAGE_BQ_DATASET")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def app_url(tmp_path_factory):
    port = free_port()
    env = {k: v for k, v in os.environ.items() if k not in SCRUBBED}
    env |= {"PORT": str(port), "TRIAGE_TRACE": "none"}
    log = tmp_path_factory.mktemp("app") / "server.log"
    code = "from triage_copilot.demo.cli import main; raise SystemExit(main(['serve']))"
    with log.open("w") as out:
        proc = subprocess.Popen([sys.executable, "-c", code], env=env, stdout=out, stderr=out)
        url = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + START_TIMEOUT_S
            while True:
                if proc.poll() is not None:
                    raise RuntimeError(f"the app exited at start:\n{log.read_text()}")
                try:
                    with urllib.request.urlopen(f"{url}/api/health", timeout=2) as r:
                        if r.status == 200:
                            break
                except OSError:
                    pass
                if time.monotonic() > deadline:
                    raise RuntimeError(f"the app did not answer in time:\n{log.read_text()}")
                time.sleep(0.5)
            yield url
        finally:
            proc.terminate()
            proc.wait(timeout=30)


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        yield b
        b.close()


@pytest.fixture
def page(browser, app_url):
    """A new browser profile per journey, so no journey inherits another's saved corrections."""
    context = browser.new_context(base_url=app_url, accept_downloads=True)
    context.set_default_timeout(30_000)
    page = context.new_page()
    yield page
    context.close()
