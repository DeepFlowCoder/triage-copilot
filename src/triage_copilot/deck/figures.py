"""Data-driven SVG figures. Colours come from CSS classes so one drawing serves both themes.

Grey carries context and the accent marks the one thing a figure argues; each chart is labelled
directly rather than through a legend. Axis ticks are drawn from the data's own range.
"""

from __future__ import annotations

from html import escape

from triage_copilot.deck.facts import Facts


def svg(w: int, h: int, alt: str, body: str) -> str:
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="{escape(alt, True)}" '
        f'xmlns="http://www.w3.org/2000/svg"><title>{escape(alt)}</title>{body}</svg>'
    )


def text(x, y, s, cls="lbl", anchor="start", size=None) -> str:
    fs = f' font-size="{size}"' if size else ""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" text-anchor="{anchor}"{fs}>{escape(s)}</text>'
    )


def _ticks(lo: float, top: float) -> list[float]:
    step = 10 if top - lo <= 60 else 20
    first = int(lo // step) * step
    return [first + i * step for i in range(int((top - first) // step) + 1)]


def interval_chart(
    fx: Facts,
    rows: list[dict],
    alt: str,
    w: int = 1000,
    fs: int = 24,
    unit: str = "%",
    lo_axis: float = 0.0,
    label_w: int = 330,
    right_w: int = 150,
    zero_line: bool = False,
) -> str:
    """Horizontal dots with their 95% intervals. Row keys: label, v, lo, hi, hot, note."""
    row_h = fs * 2.3
    top = 20 + fs
    plot_l, plot_r = label_w, w - right_w
    hi_all = max(r["hi"] for r in rows)
    top_v = hi_all * 1.05
    ticks = [t for t in _ticks(lo_axis, top_v) if lo_axis <= t <= top_v]
    if lo_axis < 0:
        step = 2 if top_v - lo_axis <= 14 else 5
        t0 = int(lo_axis // step) * step
        ticks = [t0 + i * step for i in range(int((top_v - t0) // step) + 1)]
    lo_v = min(lo_axis, ticks[0])
    sx = lambda v: plot_l + (v - lo_v) / (top_v - lo_v) * (plot_r - plot_l)  # noqa: E731
    h = int(top + row_h * len(rows) + fs * 2)
    out = []
    for t in ticks:
        x = sx(t)
        cls = "zero" if (zero_line and t == 0) else "grid"
        out.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - fs * 0.6:.1f}" y2="{h - fs * 1.6:.1f}" class="{cls}"/>'
        )
        out.append(
            text(
                x,
                h - fs * 0.6,
                fx.num(t) + (unit if t == ticks[-1] else ""),
                "tick",
                "middle",
                fs * 0.8,
            )
        )
    for i, r in enumerate(rows):
        y = top + row_h * i + row_h / 2
        hot = r.get("hot")
        out.append(
            text(plot_l - 18, y + fs * 0.35, r["label"], "lbl hot" if hot else "lbl", "end", fs)
        )
        out.append(
            f'<line x1="{sx(r["lo"]):.1f}" x2="{sx(r["hi"]):.1f}" y1="{y:.1f}" y2="{y:.1f}" class="ci{" hot" if hot else ""}"/>'
        )
        out.append(
            f'<circle cx="{sx(r["v"]):.1f}" cy="{y:.1f}" r="{fs * 0.42:.1f}" class="dot{" hot" if hot else ""}"/>'
        )
        out.append(
            text(plot_r + 18, y + fs * 0.35, r["val"], "lbl hot" if hot else "lbl", "start", fs)
        )
        if r.get("note"):
            out.append(text(plot_l - 18, y + fs * 1.15, r["note"], "tick", "end", fs * 0.75))
    return svg(w, h, alt, "".join(out))


def curve_chart(
    fx: Facts, alt: str, labels: dict, w: int = 1000, h: int = 620, fs: int = 24
) -> str:
    """Validation accuracy against model cost per 1,000 complaints along the threshold sweep."""
    pts = [(p["cost_per_1000_usd"], p["accuracy"] * 100, p["threshold"]) for p in fx.sweep]
    xmax = max(p[0] for p in pts) or 1.0
    ys = [p[1] for p in pts]
    y0, y1 = int(min(ys) // 2 * 2) - 2, int(max(ys) // 2 * 2) + 4
    x0, r, t, b = 90, w - 40, 60, h - 80
    sx = lambda v: x0 + v / xmax * (r - x0)  # noqa: E731
    sy = lambda v: b - (v - y0) / (y1 - y0) * (b - t)  # noqa: E731
    out = []
    for yv in range(y0, y1 + 1, 2):
        out.append(f'<line x1="{x0}" x2="{r}" y1="{sy(yv):.1f}" y2="{sy(yv):.1f}" class="grid"/>')
        out.append(text(x0 - 12, sy(yv) + fs * 0.3, fx.num(yv), "tick", "end", fs * 0.8))
    for xv in (0, xmax / 2, xmax):
        out.append(text(sx(xv), b + fs * 1.5, fx.num(xv, 2), "tick", "middle", fs * 0.8))
    path = " ".join(
        f"{'M' if i == 0 else 'L'}{sx(c):.1f},{sy(a):.1f}" for i, (c, a, _) in enumerate(pts)
    )
    out.append(f'<path d="{path}" class="line"/>')
    ch = fx.sweep_chosen
    cx, cy = sx(ch["cost_per_1000_usd"]), sy(ch["accuracy"] * 100)
    out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{fs * 0.5:.1f}" class="dot hot"/>')
    out.append(text(cx + 24, cy + fs * 1.9, labels["chosen"], "lbl hot", "start", fs))
    ex, ey = sx(pts[-1][0]), sy(pts[-1][1])
    out.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="{fs * 0.4:.1f}" class="dot"/>')
    out.append(text(ex, ey + fs * 1.9, labels["llm"], "lbl", "end", fs))
    out.append(text(x0, h - 14, labels["x"], "tick", "start", fs * 0.8))
    out.append(text(x0 - 80, t - 34, labels["y"], "tick", "start", fs * 0.8))
    return svg(w, h, alt, "".join(out))


def savings_chart(fx: Facts, alt: str, labels: dict, w: int = 1000, fs: int = 24) -> str:
    """Monthly cost by hand against with the cascade, one pair of bars per ROI scenario."""
    rows = fx.roi
    row_h = fs * 3.4
    top = fs * 2.2
    h = int(top + row_h * len(rows) + 10)
    x0, r = 190, w - 170
    vmax = max(x["manual"] for x in rows)
    sx = lambda v: x0 + v / vmax * (r - x0)  # noqa: E731
    out = [
        f'<rect x="{x0}" y="{fs * 0.1:.0f}" width="{fs * 0.9:.0f}" height="{fs * 0.9:.0f}" class="bar"/>',
        text(x0 + fs * 1.3, fs * 0.95, labels["hand"], "tick", "start", fs * 0.8),
        f'<rect x="{x0 + 330}" y="{fs * 0.1:.0f}" width="{fs * 0.9:.0f}" height="{fs * 0.9:.0f}" class="bar hot"/>',
        text(x0 + 330 + fs * 1.3, fs * 0.95, labels["auto"], "tick", "start", fs * 0.8),
    ]
    for i, x in enumerate(rows):
        y = top + row_h * i
        out.append(
            text(
                x0 - 16,
                y + fs * 1.2,
                labels["scenario"].get(x["name"], x["name"]),
                "lbl",
                "end",
                fs,
            )
        )
        out.append(
            f'<rect x="{x0}" y="{y:.1f}" width="{sx(x["manual"]) - x0:.1f}" height="{fs * 1.1:.1f}" class="bar"/>'
        )
        out.append(
            text(
                sx(x["manual"]) + 12,
                y + fs * 0.9,
                "US$" + fx.num(x["manual"]),
                "tick",
                "start",
                fs * 0.85,
            )
        )
        y2 = y + fs * 1.4
        out.append(
            f'<rect x="{x0}" y="{y2:.1f}" width="{sx(x["auto"]) - x0:.1f}" height="{fs * 1.1:.1f}" class="bar hot"/>'
        )
        out.append(
            text(
                sx(x["auto"]) + 12,
                y2 + fs * 0.9,
                "US$" + fx.num(x["auto"]),
                "lbl hot",
                "start",
                fs * 0.85,
            )
        )
    return svg(w, h, alt, "".join(out))


def split_bar(
    fx: Facts, alt: str, parts: list[tuple[str, int, bool]], w: int = 1000, fs: int = 24
) -> str:
    """One bar split into counted parts, each labelled underneath; the hot part carries the point."""
    total = sum(n for _, n, _ in parts)
    out, x, bar_h = [], 0.0, fs * 3
    for i, (label, n, hot) in enumerate(parts):
        wd = n / total * w
        out.append(
            f'<rect x="{x:.1f}" y="10" width="{max(wd - 4, 1):.1f}" height="{bar_h:.0f}" class="bar{" hot" if hot else ""}"/>'
        )
        out.append(
            text(x + 12, 10 + bar_h / 2 + fs * 0.35, fx.num(n), "lbl onbar", "start", fs * 1.3)
        )
        last = i == len(parts) - 1
        out.append(
            text(
                w if last else x + 2,
                10 + bar_h + fs * 1.4 + i * fs * 1.25,
                label,
                "lbl hot" if hot else "lbl",
                "end" if last else "start",
                fs * 0.9,
            )
        )
        x += wd
    return svg(w, int(10 + bar_h + fs * 1.4 + len(parts) * fs * 1.25 + 6), alt, "".join(out))


def meter(
    fx: Facts, alt: str, spent: float, cap: float, labels: dict, w: int = 1000, fs: int = 24
) -> str:
    """Spend so far against the hard cap."""
    bar_h = fs * 1.8
    out = [
        f'<rect x="0" y="30" width="{w}" height="{bar_h:.0f}" class="track"/>',
        f'<rect x="0" y="30" width="{spent / cap * w:.1f}" height="{bar_h:.0f}" class="bar hot"/>',
        text(
            0,
            30 + bar_h + fs * 1.5,
            "US$" + fx.num(spent, 2) + " " + labels["spent"],
            "lbl hot",
            "start",
            fs,
        ),
        text(w, 30 + bar_h + fs * 1.5, labels["cap"] + " US$" + fx.num(cap), "lbl", "end", fs),
    ]
    return svg(w, int(30 + bar_h + fs * 2.2), alt, "".join(out))


def before_after_chart(
    fx: Facts,
    alt: str,
    labels: dict,
    w: int = 1000,
    fs: int = 24,
    label_w: int = 330,
    right_w: int = 170,
) -> str:
    """A dumbbell per drafting model: agent_v1 in grey above, agent_v2 in the accent below.

    Each side is a dot at the share of faithful drafts with its 95% interval; a thin rule joins
    the two dots. A key at the top names the sides, the rows are labelled directly, and the
    right column gives the change as "before → after".
    """
    rows = fx.before_after
    key_h = fs * 2.2
    row_h = fs * 3.4
    top = key_h + fs * 0.8
    plot_l, plot_r = label_w, w - right_w
    sx = lambda v: plot_l + v / 100 * (plot_r - plot_l)  # noqa: E731
    h = int(top + row_h * len(rows) + fs * 1.8)
    gap = fs * 0.55
    out = []
    # Key: the two sides, in the order they appear in each row.
    sides = (("", labels["before"]), (" hot", labels["after"]))
    key_w = sum(fs * 2.6 + len(name) * fs * 0.5 for _, name in sides) - fs * 1.4
    kx = min(plot_l, w - key_w)
    for cls, name in sides:
        out.append(
            f'<circle cx="{kx + fs * 0.4:.1f}" cy="{fs * 0.9:.1f}" r="{fs * 0.4:.1f}" class="dot{cls}"/>'
        )
        out.append(text(kx + fs * 1.2, fs * 1.2, name, "tick", "start", fs * 0.8))
        kx += fs * 1.2 + len(name) * fs * 0.5 + fs * 1.4
    for t in range(0, 101, 20):
        x = sx(t)
        out.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - fs * 0.4:.1f}" y2="{h - fs * 1.5:.1f}" class="grid"/>'
        )
        out.append(
            text(x, h - fs * 0.5, fx.num(t) + ("%" if t == 100 else ""), "tick", "middle", fs * 0.8)
        )
    for i, r in enumerate(rows):
        y = top + row_h * i + row_h / 2
        b, a = r["before"], r["after"]
        yb, ya = y - gap, y + gap
        out.append(text(plot_l - 18, y - fs * 0.15, r["name"], "lbl", "end", fs))
        out.append(text(plot_l - 18, y + fs * 0.85, r["judge"], "tick", "end", fs * 0.75))
        out.append(
            f'<line x1="{sx(b["share"]):.1f}" x2="{sx(a["share"]):.1f}" y1="{yb:.1f}" y2="{ya:.1f}" class="link"/>'
        )
        for side, yy, cls in ((b, yb, ""), (a, ya, " hot")):
            out.append(
                f'<line x1="{sx(side["lo"]):.1f}" x2="{sx(side["hi"]):.1f}" y1="{yy:.1f}" y2="{yy:.1f}" class="ci{cls}"/>'
            )
            out.append(
                f'<circle cx="{sx(side["share"]):.1f}" cy="{yy:.1f}" r="{fs * 0.38:.1f}" class="dot ring{cls}"/>'
            )
        out.append(
            f'<text x="{plot_r + 18:.1f}" y="{y + fs * 0.35:.1f}" class="lbl" font-size="{fs}">'
            f"{escape(fx.num(b['share']))} → "
            f'<tspan class="lbl hot">{escape(fx.num(a["share"]))}</tspan></text>'
        )
    return svg(w, h, alt, "".join(out))
