"""`triage-cascade`: sample validation, answer it with the small LLM, train, sweep, report."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from triage_copilot.cascade import llm, render, reports, tracking, validation
from triage_copilot.cascade import model as M
from triage_copilot.cascade.router import SWEEP_JSON
from triage_copilot.data.build import read_jsonl
from triage_copilot.evals import config as C
from triage_copilot.evals import metrics
from triage_copilot.evals import prompt as P
from triage_copilot.evals.budget import Budget, BudgetExceeded, write_spend_csv
from triage_copilot.evals.cache import Cache, CacheMiss
from triage_copilot.evals.cli import _paced, _redact
from triage_copilot.evals.providers import litellm_provider
from triage_copilot.evals.runner import Runner


def _runner(registry, cache, offline: bool, min_interval: float, workers: int) -> Runner:
    return Runner(
        cache,
        Budget(registry, cache),
        None if offline else _paced(litellm_provider, min_interval),
        C.labels(),
        P.products(),
        workers=workers,
    )


def cmd_sample(args) -> int:
    digest = validation.write_sample()
    n = len(validation.load_sample())
    print(f"wrote {n} validation complaints, sha256 {digest[:16]}")
    return 0


def cmd_answer(args) -> int:
    """The small LLM answers the validation sample; cached, budgeted, resumable."""
    registry = C.load_registry()
    summary = json.loads(C.SUMMARY_JSON.read_text(encoding="utf-8"))
    model = llm.best_small_llm(summary, registry)
    cache = Cache(C.CACHE_DIR)
    runner = _runner(registry, cache, args.offline, args.min_interval, args.workers)
    items = validation.items(validation.load_sample())
    try:
        rows = runner.run(model, items)
    except (BudgetExceeded, CacheMiss) as e:
        print(f"stopped: {e}", file=sys.stderr)
        write_spend_csv(registry, Cache(C.CACHE_DIR), C.SPEND_CSV)
        return 1
    write_spend_csv(registry, Cache(C.CACHE_DIR), C.SPEND_CSV)
    missing = sum(e is None for _, e in rows)
    print(f"{model.name}: {len(rows) - missing} of {len(rows)} answered, calls {runner.calls}")
    return 1 if missing else 0


MODEL_JSON = C.RESULTS / "cascade_model.json"
TEST_JSON = C.RESULTS / "cascade_test.json"
DRIFT_JSON = C.RESULTS / "drift.json"
CURVE_PNG = C.RESULTS / "cost_curve.png"
PROCESSED = C.ROOT / "data" / "processed"


def _dump(path: Path, obj: dict) -> None:
    path.write_text(json.dumps(obj, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _read(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def cmd_train(args) -> int:
    train = read_jsonl(PROCESSED / "train.jsonl")
    val = read_jsonl(PROCESSED / "validation.jsonl")
    sample = validation.load_sample()
    calibration = validation.split_calibration(val, sample)
    model = M.fit(train, calibration, alpha=args.alpha)
    sha = M.save(model)
    truth = [r["label"] for r in sample]
    pred = model.predict([r["narrative"] for r in sample])
    proba = model.probabilities([r["narrative"] for r in sample])
    correct = [t == p for t, p in zip(truth, pred.labels, strict=True)]
    held_out = {
        "accuracy": sum(correct) / len(correct),
        "log_loss": float(
            -np.mean(
                [np.log(max(proba[i, model.classes.index(t)], 1e-12)) for i, t in enumerate(truth)]
            )
        ),
        "ece": metrics.expected_calibration_error(list(map(float, pred.confidence)), correct),
        "mean_confidence": float(np.mean(pred.confidence)),
    }
    params = {
        "alpha": args.alpha,
        "calibration": M.CALIBRATION,
        "train_n": len(train),
        "calibration_n": len(calibration),
        "classes": len(model.classes),
        **{f"tfidf_{k}": v for k, v in M.TFIDF.items()},
    }
    registered = tracking.register(model, params, {f"sample_{k}": v for k, v in held_out.items()})
    _dump(
        MODEL_JSON,
        {
            "file": "models/cascade.joblib",
            "sha256": sha,
            "params": params,
            "held_out_validation_sample": {k: round(v, 4) for k, v in held_out.items()},
            "mlflow": {k: registered[k] for k in ("experiment", "registered_model", "version")},
        },
    )
    print(
        json.dumps(held_out, indent=1),
        f"\nregistered {registered['registered_model']} "
        f"v{registered['version']}, sha256 {sha[:16]}",
    )
    return 0


def _offline_runner():
    registry = C.load_registry()
    summary = json.loads(C.SUMMARY_JSON.read_text(encoding="utf-8"))
    model_llm = llm.best_small_llm(summary, registry)
    return model_llm, _runner(registry, Cache(C.CACHE_DIR), True, 0.0, 1)


def _compute() -> tuple[dict, dict]:
    triage, (best, runner) = M.load(), _offline_runner()
    s = reports.validation_sweep(triage, best, runner)
    return s, reports.test_report(triage, best, runner, s["chosen"]["threshold"])


def _readme_text(s: dict, t: dict, d: dict | None) -> str:
    readme = C.ROOT / "README.md"
    return render.with_block(readme.read_text(encoding="utf-8"), render.block(s, t, d))


def cmd_report(args) -> int:
    """Sweep on validation, report on the test bank; offline, from the committed cache."""
    s, t = _compute()
    d = _read(DRIFT_JSON)
    if args.check:
        stored = (_read(SWEEP_JSON), _read(TEST_JSON))
        readme = (C.ROOT / "README.md").read_text(encoding="utf-8")
        if stored != (s, t) or _readme_text(s, t, d) != readme:
            print("replay differs from results/cascade_*.json or the README", file=sys.stderr)
            return 1
        print("replay matches results/cascade_sweep.json and results/cascade_test.json")
        return 0
    _dump(SWEEP_JSON, s)
    _dump(TEST_JSON, t)
    render.plot_curve(s, t, CURVE_PNG)
    (C.ROOT / "README.md").write_text(_readme_text(s, t, d), encoding="utf-8")
    print(render.sweep_text(s) + render.test_table(t))
    return 0


def cmd_drift(args) -> int:
    """Monthly drift of the local model on the full test split; needs `make data`."""
    s, t = _read(SWEEP_JSON), _read(TEST_JSON)
    if not (s and t):
        sys.exit("run `triage-cascade report` first: it picks the threshold")
    d = reports.monthly_drift(
        M.load(),
        read_jsonl(PROCESSED / "test.jsonl"),
        read_jsonl(PROCESSED / "train.jsonl"),
        s["chosen"]["threshold"],
        validation.load_sample(),
    )
    _dump(DRIFT_JSON, d)
    (C.ROOT / "README.md").write_text(_readme_text(s, t, d), encoding="utf-8")
    print(render.drift_table(d))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="triage-cascade")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample", help="draw data/validation_sample.jsonl from validation")
    s.set_defaults(fn=cmd_sample)
    a = sub.add_parser("answer", help="the best small LLM answers the validation sample")
    a.add_argument("--offline", action="store_true")
    a.add_argument("--workers", type=int, default=1)
    a.add_argument("--min-interval", type=float, default=4.5, help="seconds between calls")
    a.set_defaults(fn=cmd_answer)
    tr = sub.add_parser("train", help="fit, calibrate, save and register the TF-IDF model")
    tr.add_argument("--alpha", type=float, default=M.ALPHA)
    tr.set_defaults(fn=cmd_train)
    r = sub.add_parser("report", help="threshold sweep on validation and report on the test bank")
    r.add_argument("--check", action="store_true", help="fail if committed results differ")
    r.set_defaults(fn=cmd_report)
    d = sub.add_parser("drift", help="monthly drift report for January to July 2026")
    d.set_defaults(fn=cmd_drift)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except Exception as e:  # noqa: BLE001 - report the cause without leaking a key
        print(f"failed: {type(e).__name__}: {_redact(str(e))[:600]}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
