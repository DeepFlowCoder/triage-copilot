"""TF-IDF + logistic regression, calibrated on validation, saved as one file."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

from triage_copilot.evals.config import ROOT

MODEL_PATH = ROOT / "models" / "cascade.joblib"
# alpha = 1/C; on validation log loss 1.557 (alpha 1) beat 1.567 (0.25) and 1.704 (0.0625).
ALPHA = 1.0
TFIDF = {"sublinear_tf": True, "ngram_range": (1, 2), "min_df": 3, "max_features": 100_000}
# Sigmoid beat isotonic on log loss for the same fit (1.450 against 1.467 on held-out validation).
CALIBRATION = "sigmoid"


@dataclass(frozen=True)
class Prediction:
    labels: list[str]
    confidence: np.ndarray  # calibrated probability of the predicted label


class TriageModel:
    def __init__(self, calibrated: CalibratedClassifierCV):
        self.calibrated = calibrated

    @property
    def classes(self) -> list[str]:
        return list(self.calibrated.classes_)

    def predict(self, texts: list[str]) -> Prediction:
        proba = self.calibrated.predict_proba(texts)
        top = proba.argmax(axis=1)
        return Prediction([self.classes[i] for i in top], proba[np.arange(len(top)), top])

    def probabilities(self, texts: list[str]) -> np.ndarray:
        return self.calibrated.predict_proba(texts)


def pipeline(alpha: float = ALPHA):
    # lbfgs with the default multinomial loss; no class weights, so confidence tracks frequency.
    return make_pipeline(
        TfidfVectorizer(**TFIDF), LogisticRegression(alpha=alpha, max_iter=300, random_state=0)
    )


def fit(train: list[dict], calibration: list[dict], alpha: float = ALPHA) -> TriageModel:
    """Fit on `train`; calibrate on `calibration`, which must not overlap the threshold sample."""
    base = pipeline(alpha).fit([r["narrative"] for r in train], [r["label"] for r in train])
    calibrated = CalibratedClassifierCV(FrozenEstimator(base), method=CALIBRATION)
    calibrated.fit([r["narrative"] for r in calibration], [r["label"] for r in calibration])
    return TriageModel(calibrated)


def save(model: TriageModel, path: Path = MODEL_PATH) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model.calibrated, path, compress=3)
    return file_sha256(path)


def load(path: Path = MODEL_PATH) -> TriageModel:
    return TriageModel(joblib.load(path))


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
