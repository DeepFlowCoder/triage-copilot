"""`triage-cascade`: sample validation, answer it with the small LLM, train, sweep, report."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from triage_copilot.cascade import experiments as E
from triage_copilot.cascade import llm, render, reports, tracking, validation
from triage_copilot.cascade import model as M
from triage_copilot.cascade.router import SWEEP_JSON
from triage_copilot.data.build import read_jsonl
from triage_copilot.evals import config as C
from triage_copilot.evals import metrics, neighbors
from triage_copilot.evals import prompt as P
from triage_copilot.evals.budget import Budget, BudgetExceeded, write_spend_csv
from triage_copilot.evals.cache import Cache, CacheMiss
from triage_copilot.evals.cli import _neighbors, _paced, _redact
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
        neighbors=_neighbors() if neighbors.NEIGHBORS_JSON.exists() else None,
    )


def cmd_sample(args) -> int:
    digest = validation.write_sample()
    n = len(validation.load_sample())
    print(f"wrote {n} validation complaints, sha256 {digest[:16]}")
    return 0


def cmd_neighbors(args) -> int:
    from triage_copilot.cascade import neighbors_build

    print(f"wrote neighbours of {neighbors_build.build():,} complaints")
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
    best = _read(E.BEST_JSON)
    spec = M.Spec.from_json(best["chosen"]) if best and not args.baseline else M.Spec()
    model = M.fit(train, calibration, spec)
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
        **{f"spec_{k}": v for k, v in spec.to_json().items()},
        "experiment_run": best["run"] if best and not args.baseline else "none",
        "calibration": M.CALIBRATION,
        "train_n": len(train),
        "calibration_n": len(calibration),
        "classes": len(model.classes),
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


def cmd_experiment(args) -> int:
    """The keep-or-revert loop on validation; fits on train, never opens the test split."""
    import time

    train = read_jsonl(PROCESSED / "train.jsonl")
    pool = validation.split_calibration(
        read_jsonl(PROCESSED / "validation.jsonl"), validation.load_sample()
    )
    tuning, confirm = E.split_folds(pool)
    run = time.strftime("exp-%Y%m%dT%H%M%S")
    print(f"{run}: train {len(train):,}, tuning {len(tuning):,}, confirm {len(confirm):,}")

    def on_attempt(a: E.Attempt) -> None:
        row = E.attempt_record(run, a)
        E.append(E.EXPERIMENTS_JSONL, [row])
        tracking.log_attempt(row)
        print(
            f"{a.iteration:>2} {'KEEP' if a.kept else 'drop'} {a.change:<32} "
            f"F1 {a.score.macro_f1:.4f} (best {a.best_before:.4f}) acc {a.score.accuracy:.4f} "
            f"{a.seconds:.0f}s",
            flush=True,
        )

    start = M.Spec()
    best, tuned, _ = E.run_loop(
        start, E.CHANGES, E.evaluate_on(train, tuning), args.max_iterations, on_attempt
    )
    on_confirm = E.evaluate_on(train, confirm)
    before, after = on_confirm(start), on_confirm(best)
    # The confirm fold decides only whether the loop's result is kept at all.
    final = best if after.macro_f1 >= before.macro_f1 else start
    summary = {
        "run": run,
        "start": start.to_json(),
        "chosen": final.to_json(),
        "tuning_macro_f1": round(tuned.macro_f1, 5),
        "confirm_macro_f1_start": round(before.macro_f1, 5),
        "confirm_macro_f1_loop_best": round(after.macro_f1, 5),
        "confirm_accuracy_start": round(before.accuracy, 5),
        "confirm_accuracy_loop_best": round(after.accuracy, 5),
        "reverted_to_start": final == start and best != start,
        "tuning_n": len(tuning),
        "confirm_n": len(confirm),
    }
    E.append(E.EXPERIMENTS_JSONL, [{"run": run, "final": True, **summary}])
    _dump(E.BEST_JSON, summary)
    print(json.dumps(summary, indent=1))
    return 0


def cmd_finetune(args) -> int:
    """One CPU fine-tune of a small encoder, judged by the loop's rule; train split only."""
    import time

    from sklearn.metrics import accuracy_score, f1_score

    from triage_copilot.cascade import finetune

    started = time.perf_counter()
    train = read_jsonl(PROCESSED / "train.jsonl")
    pool = validation.split_calibration(
        read_jsonl(PROCESSED / "validation.jsonl"), validation.load_sample()
    )
    tuning, confirm = E.split_folds(pool)
    best = _read(E.BEST_JSON)
    if not best:
        sys.exit("run `triage-cascade experiment` first: the encoder is judged against its result")
    spec = M.Spec.from_json(best["chosen"])
    base = M.pipeline(spec).fit([r["narrative"] for r in train], [r["label"] for r in train])
    classes = list(base.classes_)
    import torch

    torch.set_num_threads(args.threads)
    model, tok = finetune.train(train, classes, args.hours)
    out = {}
    for name, records in (("tuning", tuning), ("confirm", confirm)):
        texts, truth = [r["narrative"] for r in records], [r["label"] for r in records]
        enc = finetune.predict_proba(model, tok, texts)
        lin = base.predict_proba(texts)
        row = {}
        for label, proba in (("encoder", enc), ("linear", lin), ("average", (enc + lin) / 2)):
            pred = np.array(classes)[proba.argmax(axis=1)]
            row[label] = {
                "macro_f1": round(float(f1_score(truth, pred, average="macro")), 5),
                "accuracy": round(float(accuracy_score(truth, pred)), 5),
            }
        out[name] = row
    kept = out["tuning"]["average"]["macro_f1"] > out["tuning"]["linear"]["macro_f1"] + E.MIN_GAIN
    record = {
        "run": best["run"],
        "iteration": "encoder",
        "change": f"fine-tune {finetune.BASE} on CPU, averaged with the linear model",
        "tuning": out["tuning"],
        "confirm": out["confirm"],
        "kept": kept,
        "seconds": round(time.perf_counter() - started),
        "hours_cap": args.hours,
    }
    E.append(E.EXPERIMENTS_JSONL, [record])
    tracking.log_encoder(record)
    print(json.dumps(record, indent=1))
    return 0


def _offline_runner():
    registry = C.load_registry()
    summary = json.loads(C.SUMMARY_JSON.read_text(encoding="utf-8"))
    return llm.best_route(summary, registry), _runner(registry, Cache(C.CACHE_DIR), True, 0.0, 1)


def _compute() -> tuple[dict, dict]:
    triage, (best, runner) = M.load(), _offline_runner()
    s = reports.validation_sweep(triage, best, runner)
    return s, reports.test_report(
        triage, best, runner, s["chosen"]["threshold"], s["accuracy_first"]["threshold"]
    )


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
        s["accuracy_first"]["threshold"],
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
    n = sub.add_parser(
        "neighbors", help="nearest train complaints for triage_v2 (local embeddings)"
    )
    n.set_defaults(fn=cmd_neighbors)
    a = sub.add_parser("answer", help="the best small LLM answers the validation sample")
    a.add_argument("--offline", action="store_true")
    a.add_argument("--workers", type=int, default=1)
    a.add_argument("--min-interval", type=float, default=4.5, help="seconds between calls")
    a.set_defaults(fn=cmd_answer)
    tr = sub.add_parser("train", help="fit, calibrate, save and register the TF-IDF model")
    tr.add_argument(
        "--baseline", action="store_true", help="the starting spec, not the loop's chosen one"
    )
    tr.set_defaults(fn=cmd_train)
    r = sub.add_parser("report", help="threshold sweep on validation and report on the test bank")
    r.add_argument("--check", action="store_true", help="fail if committed results differ")
    r.set_defaults(fn=cmd_report)
    e = sub.add_parser("experiment", help="keep-or-revert loop over local model changes")
    e.add_argument("--max-iterations", type=int, default=E.DEFAULT_CAP)
    e.set_defaults(fn=cmd_experiment)
    f = sub.add_parser("finetune", help="CPU fine-tune of a small multilingual encoder")
    f.add_argument("--hours", type=float, default=3.0, help="wall-clock cap, scoring included")
    f.add_argument("--threads", type=int, default=3, help="CPU threads; match the load line")
    f.set_defaults(fn=cmd_finetune)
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
