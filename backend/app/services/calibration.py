"""Probability calibration for the PD model.

Platt scaling: sigmoid(a * logit(p_raw) + b), fit by logistic regression on a held-out
calibration split. Chosen over isotonic regression because it is smooth and strictly
monotonic, so it preserves score resolution (isotonic's step function collapsed distinct
applicants onto the same probability and merged tier boundaries). The class is defined in
its own module so the persisted joblib artifact can be unpickled by the scoring service.
"""
from __future__ import annotations

import numpy as np
from sklearn.linear_model import LogisticRegression


class PlattCalibrator:
    def __init__(self) -> None:
        self.lr = LogisticRegression(C=1e6, solver="lbfgs")

    @staticmethod
    def _logit(p) -> np.ndarray:
        p = np.clip(np.asarray(p, dtype=float), 1e-6, 1.0 - 1e-6)
        return np.log(p / (1.0 - p)).reshape(-1, 1)

    def fit(self, p_raw, y) -> "PlattCalibrator":
        self.lr.fit(self._logit(p_raw), np.asarray(y))
        return self

    def predict(self, p_raw) -> np.ndarray:
        """Map raw booster probabilities to calibrated probabilities."""
        return self.lr.predict_proba(self._logit(p_raw))[:, 1]
