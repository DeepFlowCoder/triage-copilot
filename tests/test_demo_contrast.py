"""Intent: the captain's ask (TRC-68 part una-interfaz) that text and buttons, orange ones included,
reach WCAG AA contrast of 4.5:1 in the one stylesheet the live demo, the Pages copy and the
Bandeja share, in both the light and the dark scheme."""

import re
from pathlib import Path

import pytest

from triage_copilot.demo import pages as P

CSS = (P.ASSETS / "site.css").read_text(encoding="utf-8")
BANDEJA_CSS = (Path(P.__file__).parent / "static" / "bandeja" / "bandeja.css").read_text()
AA = 4.5


def scheme(block: str) -> dict[str, str]:
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})", block))


def schemes() -> dict[str, dict[str, str]]:
    dark = re.search(r"prefers-color-scheme: dark\)\s*\{\s*:root\s*\{(.*?)\}", CSS, re.S).group(1)
    light = re.search(r":root\s*\{(.*?)\}", CSS, re.S).group(1)
    return {"light": scheme(light), "dark": scheme(dark)}


def luminance(hex_color: str) -> float:
    r, g, b = (int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# The text-on-background pairs the stylesheets draw.
PAIRS = [
    *[(fg, bg) for fg in ("fg", "fg-2", "fg-3") for bg in ("bg", "bg-2", "bg-3")],
    ("fg", "warn-dim"),
    *[("accent", bg) for bg in ("bg", "bg-2", "bg-3", "accent-dim")],
    ("accent-fg", "accent"),
    ("ok", "ok-dim"),
    ("bad", "bad-dim"),
    ("ok", "bg"),
    ("bad", "bg"),
    ("chart-1", "bg"),
    ("chart-2", "bg"),
]


@pytest.mark.parametrize("name", ["light", "dark"])
@pytest.mark.parametrize(("fg", "bg"), PAIRS)
def test_every_text_and_background_pair_reaches_aa(name, fg, bg):
    colors = schemes()[name]
    assert ratio(colors[fg], colors[bg]) >= AA, (colors[fg], colors[bg])


def test_the_orange_button_is_the_darker_orange_not_the_one_that_gave_2_80_to_1():
    light = schemes()["light"]
    assert light["accent"] == "#c2410c"
    assert round(ratio(light["accent-fg"], light["accent"]), 2) == 5.18
    assert round(ratio("#ffffff", "#f97316"), 2) == 2.80
    assert "#f97316" not in CSS.lower() and "#f97316" not in BANDEJA_CSS.lower()


def test_the_bandeja_defines_no_colors_of_its_own():
    assert not re.search(r"--[a-z0-9-]+:\s*#", BANDEJA_CSS)
