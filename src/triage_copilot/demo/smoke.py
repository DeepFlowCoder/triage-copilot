"""Checks a running app over HTTP; CI runs it against the public URL after each deploy."""

from __future__ import annotations

import json
import urllib.request

MIN_EXAMPLES = 12
# The navigation every page shows, as its links name them.
PAGES = {"/": "Probar", "/evals": "Evals", "/roi": "ROI", "/bandeja": "Bandeja"}


def _get(url: str, timeout: float) -> tuple[int, str]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8")


def _post(url: str, payload: dict, timeout: float) -> tuple[int, str]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"content-type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8")


def run(base: str, timeout: float = 30.0) -> list[str]:
    """Returns the problems found; an empty list means the app is healthy."""
    base = base.rstrip("/")
    problems: list[str] = []

    def check(path: str):
        try:
            status, body = _get(base + path, timeout)
        except Exception as e:
            problems.append(f"{path}: {type(e).__name__}: {e}")
            return None
        if status != 200:
            problems.append(f"{path}: HTTP {status}")
            return None
        return body

    health = check("/api/health")
    if health is not None and json.loads(health).get("status") != "ok":
        problems.append("/api/health: status is not ok")
    listing = check("/api/examples")
    if listing is not None and len(json.loads(listing)) < MIN_EXAMPLES:
        problems.append(f"/api/examples: fewer than {MIN_EXAMPLES} examples")
    first = check("/api/examples/0")
    if first is not None:
        example = json.loads(first)
        if not example["reply"]["claims"] or not example["cascade"]["label"]:
            problems.append("/api/examples/0: no cascade label or reply claims")
    try:
        # A precomputed example calls no model and takes nothing from the daily limits.
        status, body = _post(base + "/api/triage", {"example": 0}, timeout)
        answer = json.loads(body)
        if status != 200 or not answer["verdict"].startswith("Cascada:") or not answer["reply"]:
            problems.append("/api/triage: no cascade verdict or reply for example 0")
    except Exception as e:
        problems.append(f"/api/triage: {type(e).__name__}: {e}")
    for path, name in PAGES.items():
        page = check(path)
        if page is not None and f'aria-current="page">{name}</a>' not in page:
            problems.append(f"{path}: the page does not mark {name} as the current one")
    return problems
