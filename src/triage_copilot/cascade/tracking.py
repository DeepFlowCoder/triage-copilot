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
