"""Turn answered items into the summary (JSON) and the public table (Markdown)."""

from __future__ import annotations

from triage_copilot.evals import metrics as M
from triage_copilot.evals.cache import Entry
from triage_copilot.evals.config import PROMPT_V1, PROTOCOL_LABEL, Model, split_row
from triage_copilot.evals.prompt import parse_answer
from triage_copilot.evals.sets import Item


def predict(entry: Entry, problems: list[str], prods: list[str]) -> str | None:
    answer = parse_answer(entry.raw, problems, prods)
    return answer.problem if answer else None


def _interval(i: M.Interval, digits: int = 4) -> dict:
    return {
        "value": round(i.value, digits),
        "low": round(i.low, digits),
        "high": round(i.high, digits),
    }


def summarize(
    model: Model, rows: list[tuple[Item, Entry | None]], problems: list[str], prods: list[str]
) -> dict:
    answered = [(item, e) for item, e in rows if e is not None]
    truth = [item.label for item, _ in answered]
    pred = [predict(e, problems, prods) for _, e in answered]
    scores = M.score(truth, pred)
    latencies = [e.latency_s for _, e in answered]
    tokens_in = sum(e.input_tokens for _, e in answered)
    tokens_out = sum(e.output_tokens for _, e in answered)
    return {
        "model": model.name,
        "n": len(answered),
        "unanswered": len(rows) - len(answered),
        "accuracy": _interval(scores["accuracy"]),
        "macro_f1": _interval(scores["macro_f1"]),
        "valid_json": round(sum(p is not None for p in pred) / len(pred), 4),
        "cost_per_1000_usd": round(model.cost(tokens_in, tokens_out) / len(answered) * 1000, 4),
        "latency_p50_s": round(M.percentile(latencies, 50), 3),
        "latency_p95_s": round(M.percentile(latencies, 95), 3),
        "price_as_of": model.as_of,
        "predictions": {str(item.id): p for (item, _), p in zip(answered, pred, strict=True)},
    }


def spanish_drop(gold: dict, gold_es: dict, truth: dict[int, str]) -> dict | None:
    ids = sorted(set(map(int, gold["predictions"])) & set(map(int, gold_es["predictions"])))
    if not ids:
        return None
    t = [truth[i] for i in ids]
    en = [gold["predictions"][str(i)] for i in ids]
    es = [gold_es["predictions"][str(i)] for i in ids]
    out = _interval(M.spanish_drop(t, en, es), 2)
    out["n"] = len(ids)
    return out


def _pct(i: dict) -> str:
    return f"{i['value'] * 100:.1f} [{i['low'] * 100:.1f}, {i['high'] * 100:.1f}]"


def output_label(key: str) -> str:
    """The Output column: the protocol, and the prompt when it is not triage_v1."""
    _, protocol, prompt = split_row(key)
    return PROTOCOL_LABEL[protocol] + ("" if prompt == PROMPT_V1 else f", {prompt}")


def table(summary: dict) -> str:
    lines = [
        "| Model | Output | Set | n | Accuracy % (95% CI) | Macro F1 % (95% CI) | Valid JSON % "
        "| US$ per 1,000 | p50 s | p95 s |",
        "|---|---|---|---:|---|---|---:|---:|---:|---:|",
    ]
    for set_name in ("bank", "validation", "gold", "gold_es"):
        for key, sets in summary["models"].items():
            r = sets.get(set_name)
            if not r:
                continue
            lines.append(
                f"| {split_row(key)[0]} | {output_label(key)} | {set_name} | {r['n']} "
                f"| {_pct(r['accuracy'])} | {_pct(r['macro_f1'])} "
                f"| {r['valid_json'] * 100:.1f} | {r['cost_per_1000_usd']:.4f} "
                f"| {r['latency_p50_s']:.2f} | {r['latency_p95_s']:.2f} |"
            )
    lines += ["", "| Model | Output | Spanish drop, points (95% CI) | n |", "|---|---|---|---:|"]
    for key, d in summary["spanish_drop"].items():
        lines.append(
            f"| {split_row(key)[0]} | {output_label(key)} "
            f"| {d['value']:.1f} [{d['low']:.1f}, {d['high']:.1f}] | {d['n']} |"
        )
    return "\n".join(lines) + "\n"


README_START, README_END = "<!-- evals:start -->", "<!-- evals:end -->"


def with_table(readme: str, table_md: str) -> str:
    """The README with the block between the evals markers replaced by `table_md`."""
    head, rest = readme.split(README_START, 1)
    _, tail = rest.split(README_END, 1)
    return f"{head}{README_START}\n{table_md}{README_END}{tail}"
