"""Markdown tables, the README block and the cost-accuracy curve."""

from __future__ import annotations

from pathlib import Path

START, END = "<!-- cascade:start -->", "<!-- cascade:end -->"


def with_block(readme: str, body: str) -> str:
    head, rest = readme.split(START, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{START}\n{body}{END}{tail}"


def _pct(i: dict) -> str:
    return f"{i['value'] * 100:.1f} [{i['low'] * 100:.1f}, {i['high'] * 100:.1f}]"


def _first_up(text: str) -> str:
    return text[:1].upper() + text[1:]


def sweep_text(s: dict) -> str:
    c, a = s["chosen"], s["accuracy_first"]
    return (
        f"Two thresholds were chosen on {s['n']:,} validation complaints answered by "
        f"`{s['llm']}` (the LLM alone scores {s['llm_accuracy']['value'] * 100:.1f}% there and "
        f"the local model alone {s['local_accuracy']['value'] * 100:.1f}%):\n\n"
        f"- **Coverage rule, {c['threshold']:.2f}.** {_first_up(s['rule'])}. "
        f"The cascade answers {c['coverage'] * 100:.1f}% of them without an LLM and scores "
        f"{c['accuracy'] * 100:.1f}%.\n"
        f"- **Accuracy-first rule, {a['threshold']:.2f}.** "
        f"{_first_up(s['accuracy_first_rule'])}. "
        f"The cascade answers {a['coverage'] * 100:.1f}% without an LLM and scores "
        f"{a['accuracy'] * 100:.1f}%.\n"
    )


def test_table(t: dict) -> str:
    rows = t["rows"]
    names = {
        "local_only": "Local model alone",
        "cascade": f"Cascade, coverage rule ({rows['cascade']['threshold']:.2f})",
        "cascade_accuracy_first": (
            f"Cascade, accuracy-first rule ({rows['cascade_accuracy_first']['threshold']:.2f})"
        ),
        "llm_only": f"{t['llm']} alone",
    }
    lines = [
        f"| Route (test bank, n={t['n']:,}) | Answered without an LLM % (95% CI) "
        "| Accuracy % (95% CI) | US$ per 1,000 |",
        "|---|---|---|---:|",
    ]
    for key in ("llm_only", "cascade", "cascade_accuracy_first", "local_only"):
        r = t["rows"][key]
        lines.append(
            f"| {names[key]} | {_pct(r['coverage'])} | {_pct(r['accuracy'])} "
            f"| {r['cost_per_1000_usd']:.4f} |"
        )
    return "\n".join(lines) + "\n"


def drift_table(d: dict) -> str:
    lines = [
        f"| Period | n | Mean confidence | Answered locally % at {d['threshold']:.2f} "
        "| Accuracy of local answers % | Model accuracy % | Label PSI vs train |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in [d["baseline"], *d["months"]]:
        local = "n/a" if r["local_accuracy"] is None else f"{r['local_accuracy'] * 100:.1f}"
        lines.append(
            f"| {r['period']} | {r['n']:,} | {r['mean_confidence']:.3f} "
            f"| {r['coverage'] * 100:.1f} "
            f"| {local} | {r['model_accuracy'] * 100:.1f} | {r['label_psi']:.3f} |"
        )
    return "\n".join(lines) + "\n"


def block(sweep: dict, test: dict, drift: dict | None) -> str:
    parts = [
        sweep_text(sweep),
        "\n",
        test_table(test),
        "\n",
        "![Cost per 1,000 complaints against accuracy](../results/cost_curve.png)\n",
    ]
    if drift:
        parts += ["\n", drift_table(drift)]
    return "".join(parts)


def plot_curve(sweep: dict, test: dict, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7.5, 5.6), dpi=130)
    pts = [p for p in sweep["points"] if p["threshold"] <= 1.0]
    ax.plot(
        [p["cost_per_1000_usd"] for p in pts],
        [p["accuracy"] * 100 for p in pts],
        color="#4c78a8",
        lw=1.6,
        label="Cascade over thresholds 0 to 1 (validation sample)",
    )
    c = sweep["chosen"]
    ax.scatter(
        [c["cost_per_1000_usd"]],
        [c["accuracy"] * 100],
        color="#e45756",
        zorder=5,
        label=f"Coverage rule, threshold {c['threshold']:.2f} (validation)",
    )
    a = sweep["accuracy_first"]
    ax.scatter(
        [a["cost_per_1000_usd"]],
        [a["accuracy"] * 100],
        color="#54a24b",
        marker="D",
        zorder=5,
        label=f"Accuracy-first rule, threshold {a['threshold']:.2f} (validation)",
    )
    for key, label, marker in (
        ("llm_only", f"{test['llm']} alone (test bank)", "s"),
        ("local_only", "Local model alone (test bank)", "^"),
        ("cascade", "Cascade, coverage rule (test bank)", "o"),
        ("cascade_accuracy_first", "Cascade, accuracy-first rule (test bank)", "D"),
    ):
        r = test["rows"][key]
        ax.scatter(
            [r["cost_per_1000_usd"]],
            [r["accuracy"]["value"] * 100],
            marker=marker,
            color="#222",
            facecolors="none",
            s=70,
            zorder=6,
            label=label,
        )
    ax.set_xlabel("US$ per 1,000 complaints")
    ax.set_ylabel("Accuracy %")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=2)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
