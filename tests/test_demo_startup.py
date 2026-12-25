"""TRC-68 arranque-rapido: the public demo must start without importing the model SDKs.

On one core google.adk and litellm took 7.5 s of an 11.5 s import, and a visitor's first request
timed out. They load on the first live request instead.
"""

import subprocess
import sys

HEAVY = ("google.adk", "litellm")


def _loaded_after(code: str) -> list[str]:
    probe = f"{code}\nimport sys\nprint([m for m in {HEAVY!r} if m in sys.modules])"
    out = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True
    ).stdout
    return eval(out.strip().splitlines()[-1])  # noqa: S307 - a list of our own constant strings


def test_importing_the_demo_app_leaves_the_model_sdks_out():
    assert _loaded_after("import triage_copilot.demo.app") == []


def test_building_the_app_and_the_bandeja_leaves_the_model_sdks_out():
    code = (
        "from triage_copilot.demo import app, bandeja, bandeja_routes, examples\n"
        "from fastapi.testclient import TestClient\n"
        "c = TestClient(app.create_app(app.Settings()))\n"
        "assert c.get('/api/health').status_code == 200\n"
    )
    assert _loaded_after(code) == []
