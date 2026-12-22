"""MLflow: one run per training, the model logged and registered in a local registry."""

from __future__ import annotations

from pathlib import Path

import mlflow
from mlflow import MlflowClient

from triage_copilot.cascade.model import TriageModel
from triage_copilot.evals.config import ROOT

TRACKING_URI = f"sqlite:///{ROOT / 'mlflow' / 'mlflow.db'}"
EXPERIMENT = "triage-cascade"
REGISTERED_MODEL = "triage-cascade-tfidf-logreg"


def register(
    model: TriageModel,
    params: dict,
    metrics: dict[str, float],
    tracking_uri: str = TRACKING_URI,
    artifact_root: Path | None = None,
) -> dict:
    """Log params, metrics and the model, register a new version; return where it lives."""
    if tracking_uri.startswith("sqlite:///"):
        Path(tracking_uri.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient(tracking_uri, tracking_uri)
    if client.get_experiment_by_name(EXPERIMENT) is None:
        client.create_experiment(
            EXPERIMENT, artifact_location=(artifact_root or ROOT / "mlflow" / "artifacts").as_uri()
        )
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run() as run:
        mlflow.log_params(params)
        mlflow.log_metrics(metrics)
        info = mlflow.sklearn.log_model(
            model.calibrated,
            name="model",
            registered_model_name=REGISTERED_MODEL,
            # skops refuses the calibrator classes as untrusted; this file is our own output.
            serialization_format="cloudpickle",
        )
    versions = client.search_model_versions(f"name='{REGISTERED_MODEL}'")
    version = max(int(v.version) for v in versions)
    return {
        "tracking_uri": tracking_uri,
        "experiment": EXPERIMENT,
        "run_id": run.info.run_id,
        "registered_model": REGISTERED_MODEL,
        "version": version,
        "model_uri": info.model_uri,
    }


EXPERIMENTS = "triage-cascade-experiments"


def log_encoder(record: dict, tracking_uri: str | None = None) -> str:
    """The encoder fine-tune is one attempt of the same loop; its fold scores are flattened."""
    tracking_uri = tracking_uri or TRACKING_URI
    if tracking_uri.startswith("sqlite:///"):
        Path(tracking_uri.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(EXPERIMENTS)
    with mlflow.start_run(run_name=f"{record['run']}-{record['iteration']}") as run:
        mlflow.log_params(
            {"change": record["change"], "kept": record["kept"], "hours_cap": record["hours_cap"]}
        )
        mlflow.log_metrics(
            {
                f"{fold}_{who}_{metric}": value
                for fold in ("tuning", "confirm")
                for who, scores in record[fold].items()
                for metric, value in scores.items()
            }
        )
    return run.info.run_id


def log_attempt(record: dict, tracking_uri: str | None = None) -> str:
    """One MLflow run per loop attempt, so kept and reverted changes sit side by side."""
    tracking_uri = tracking_uri or TRACKING_URI
    if tracking_uri.startswith("sqlite:///"):
        Path(tracking_uri.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(EXPERIMENTS)
    with mlflow.start_run(run_name=f"{record['run']}-{record['iteration']:02d}") as run:
        mlflow.log_params(
            {
                "change": record["change"],
                "kept": record["kept"],
                **{f"spec_{k}": v for k, v in record["spec"].items()},
            }
        )
        mlflow.log_metrics(
            {k: v for k, v in record.items() if k.startswith("tuning_") or k == "best_before"}
        )
    return run.info.run_id
