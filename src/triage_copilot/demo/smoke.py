"""Checks a running app over HTTP; CI runs it against the public URL after each deploy."""

from __future__ import annotations

import json
import urllib.request

MIN_EXAMPLES = 12
TABS = ("Probar", "Evals", "ROI")


def _get(url: str, timeout: float) -> tuple[int, str]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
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

    health = check("/healthz")
    if health is not None and json.loads(health).get("status") != "ok":
        problems.append("/healthz: status is not ok")
    listing = check("/api/examples")
    if listing is not None and len(json.loads(listing)) < MIN_EXAMPLES:
        problems.append(f"/api/examples: fewer than {MIN_EXAMPLES} examples")
    first = check("/api/examples/0")
    if first is not None:
        example = json.loads(first)
        if not example["reply"]["claims"] or not example["cascade"]["label"]:
            problems.append("/api/examples/0: no cascade label or reply claims")
    config = check("/config")
    if config is not None:
        missing = [t for t in TABS if f'"{t}"' not in config]
        if missing:
            problems.append(f"/config: tabs missing {missing}")
    if check("/") is None:
        pass
    return problems
