"""Post-copy drafts for the author to publish. Nothing here posts anything."""

from __future__ import annotations

from pathlib import Path

from triage_copilot.deck import copy_social
from triage_copilot.deck.facts import Facts
from triage_copilot.evals import config as C

DIR = C.ROOT / "docs" / "social"
HEAD = {
    "en": "English draft",
    "es": "Borrador en español",
}
IMAGES = {
    "en": "Images: `social/en/{theme}/light/1.png` to `{n}.png` (carousel, 1080x1350), `link.png` (1200x627); dark variants beside them.",
    "es": "Imágenes: `social/es/{theme}/light/1.png` a `{n}.png` (carrusel, 1080x1350), `link.png` (1200x627); variantes oscuras al lado.",
}
PENDING = {
    "pii": "Today's text describes the refusal rule. Update it before posting if the masking work has merged and its recall is measured."
}


def render_all(fx: Facts) -> dict[Path, str]:
    out: dict[Path, str] = {}
    readme = (
        "# Social post drafts\n\n"
        "Drafts for the author to publish, one file per theme, in English and Spanish. They are "
        "generated from `results/` by `uv run triage-deck posts`, and CI fails if they differ. The "
        "images come from the presentation build (`uv run triage-deck build`; the presentation workflow "
        "keeps them as a build artifact). Nothing is posted automatically and no draft names an employer.\n\n"
        + "\n".join(f"- [{t}]({t}.md)" for t in copy_social.SOCIAL)
        + "\n"
    )
    out[DIR / "README.md"] = readme
    for theme, langs in copy_social.SOCIAL.items():
        parts = [f"# Theme: {theme}\n"]
        if theme in PENDING:
            parts.append(f"> {PENDING[theme]}\n")
        for lang, spec in langs.items():
            parts.append(f"## {HEAD[lang]}\n")
            parts.append(spec["post"].format_map(fx.t) + "\n")
            parts.append(IMAGES[lang].format(theme=theme, n=len(spec["slides"])) + "\n")
            parts.append("Carousel text:\n")
            parts += [
                f"{i}. **{t.format_map(fx.t)}** {b.format_map(fx.t)}"
                for i, (t, b, _) in enumerate(spec["slides"], 1)
            ]
            parts.append("")
        out[DIR / f"{theme}.md"] = "\n".join(parts)
    return out
