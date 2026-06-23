"""
PD scoring + SHAP explanations + counterfactuals.

Loaded once at app startup. The Scorer holds:
  - the trained LightGBM booster
  - the feature list (in canonical order)
  - a SHAP TreeExplainer
  - a DiCE explainer (built lazily — slow to construct)
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, asdict
from typing import Optional

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
import shap

from app.config import (
    FEATURE_LIST_PATH,
    LOAN_AMOUNT_BY_TIER,
    PD_CALIBRATOR_PATH,
    PD_MODEL_PATH,
    TIER_THRESHOLDS,
    TRAIN_DATA_PATH,
)
# Imported so joblib can resolve the class when unpickling the calibrator artifact.
from app.services.calibration import PlattCalibrator  # noqa: F401

# Direction in which an actionable feature must move to REDUCE risk (+1 = increase,
# -1 = decrease). Mirrors the model's monotonic constraints, so counterfactual advice is
# always coherent with how the model actually behaves.
RISK_REDUCING_SIGN = {
    "savings_ratio": +1,
    "income_regularity": +1,
    "bill_on_time_ratio": +1,
    "psychometric_score": +1,
    "discretionary_spend_ratio": -1,
    "atm_withdrawal_ratio": -1,
    "emi_count": -1,
}


@dataclass
class ScoreResult:
    pd_score: float
    tier: str
    loan_amount: int
    top_drivers: list[dict]
    feature_values: dict


def assign_tier(pd_score: float) -> str:
    for t, threshold in TIER_THRESHOLDS.items():
        if pd_score < threshold:
            return t
    return "D"


HUMAN_LABELS = {
    "avg_monthly_inflow": "Average monthly income",
    "income_regularity": "Income regularity",
    "savings_ratio": "Savings ratio",
    "bill_on_time_ratio": "On-time bill payments",
    "discretionary_spend_ratio": "Discretionary spending share",
    "emi_count": "Existing EMIs",
    "atm_withdrawal_ratio": "Cash-withdrawal share",
    "psychometric_score": "Behavioral score",
    "dependents": "Dependents",
}


class Scorer:
    def __init__(self) -> None:
        self.booster = lgb.Booster(model_file=str(PD_MODEL_PATH))
        self.features: list[str] = json.loads(FEATURE_LIST_PATH.read_text())
        # SHAP explainer is built lazily on first score(): it is only needed for the
        # explanation drivers, so the what-if / quick_score path never pays for it.
        self._shap_explainer = None
        # Isotonic calibrator maps the raw booster score to an honest probability. It is a
        # monotonic post-transform, so SHAP (computed on the raw booster) keeps the same
        # signs; only the reported PD and the tier boundary use the calibrated value.
        self.calibrator = joblib.load(PD_CALIBRATOR_PATH) if PD_CALIBRATOR_PATH.exists() else None
        self._dice_explainer = None
        self._dice_lock = threading.Lock()

    def _vec(self, payload: dict) -> pd.DataFrame:
        row = {f: float(payload.get(f, 0.0)) for f in self.features}
        return pd.DataFrame([row], columns=self.features)

    def _get_shap(self):
        if self._shap_explainer is None:
            self._shap_explainer = shap.TreeExplainer(self.booster)
        return self._shap_explainer

    def score(self, payload: dict) -> ScoreResult:
        X = self._vec(payload)
        pd_raw = float(self.booster.predict(X)[0])
        pd_score = float(self.calibrator.predict([pd_raw])[0]) if self.calibrator else pd_raw
        tier = assign_tier(pd_score)

        shap_values = self._get_shap().shap_values(X)
        if isinstance(shap_values, list):
            sv = shap_values[1][0]
        else:
            sv = shap_values[0]
        contribs = sorted(
            [(f, float(v), float(X.iloc[0][f])) for f, v in zip(self.features, sv)],
            key=lambda x: abs(x[1]),
            reverse=True,
        )
        top = [
            {
                "feature": f,
                "label": HUMAN_LABELS.get(f, f),
                "shap_value": v,
                "feature_value": fv,
                "direction": "increases_risk" if v > 0 else "decreases_risk",
            }
            for f, v, fv in contribs[:6]
        ]

        return ScoreResult(
            pd_score=round(pd_score, 4),
            tier=tier,
            loan_amount=LOAN_AMOUNT_BY_TIER[tier],
            top_drivers=top,
            feature_values={f: float(X.iloc[0][f]) for f in self.features},
        )

    def quick_score(self, payload: dict) -> dict:
        """Lightweight re-score (PD + tier + loan) WITHOUT SHAP or DiCE. Used by the what-if
        simulator and the loan officer's simulate_score tool, where only the outcome matters.
        Avoids recomputing explanations on every slider move."""
        X = self._vec(payload)
        pd_raw = float(self.booster.predict(X)[0])
        pd_score = float(self.calibrator.predict([pd_raw])[0]) if self.calibrator else pd_raw
        tier = assign_tier(pd_score)
        return {"pd_score": round(pd_score, 4), "tier": tier, "loan_amount": LOAN_AMOUNT_BY_TIER[tier]}

    def _ensure_dice(self):
        import dice_ml
        if self._dice_explainer is not None:
            return self._dice_explainer
        with self._dice_lock:
            if self._dice_explainer is not None:
                return self._dice_explainer
            df = pd.read_csv(TRAIN_DATA_PATH)

            class _Wrapper:
                def __init__(self, booster, features):
                    self.booster = booster
                    self.features = features
                def predict_proba(self, X):
                    if isinstance(X, np.ndarray):
                        X = pd.DataFrame(X, columns=self.features)
                    p = self.booster.predict(X[self.features])
                    return np.column_stack([1 - p, p])
                def predict(self, X):
                    if isinstance(X, np.ndarray):
                        X = pd.DataFrame(X, columns=self.features)
                    return (self.booster.predict(X[self.features]) > 0.5).astype(int)

            wrapper = _Wrapper(self.booster, self.features)
            d = dice_ml.Data(dataframe=df, continuous_features=self.features, outcome_name="default")
            m = dice_ml.Model(model=wrapper, backend="sklearn", model_type="classifier")
            self._dice_explainer = dice_ml.Dice(d, m, method="random")
            return self._dice_explainer

    def counterfactuals(self, payload: dict, n: int = 3) -> list[dict]:
        """Return up to n actionable improvement paths to flip default=1 -> 0."""
        explainer = self._ensure_dice()
        X = self._vec(payload)
        actionable = [
            "savings_ratio",
            "discretionary_spend_ratio",
            "atm_withdrawal_ratio",
            "income_regularity",
            "bill_on_time_ratio",
            "psychometric_score",
            "emi_count",
        ]
        try:
            exp = explainer.generate_counterfactuals(
                X, total_CFs=n, desired_class=0, features_to_vary=actionable
            )
        except Exception as e:
            return [{"error": f"DiCE failed: {e}"}]

        cfs = exp.cf_examples_list[0].final_cfs_df
        if cfs is None or cfs.empty:
            return []

        out = []
        for _, row in cfs.iterrows():
            actions = []
            for f in actionable:
                cur = float(X.iloc[0][f])
                tgt = float(row[f])
                delta = tgt - cur
                if abs(delta) < 1e-3:
                    continue
                # Only surface moves in the risk-reducing direction. DiCE's random search
                # can bundle a counterproductive change with a dominant helpful one; the
                # model is monotonic, so a wrong-direction move never actually helps.
                if RISK_REDUCING_SIGN.get(f, 0) * delta <= 0:
                    continue
                actions.append({
                    "feature": f,
                    "label": HUMAN_LABELS.get(f, f),
                    "current": round(cur, 3),
                    "target": round(tgt, 3),
                    "delta": round(delta, 3),
                })
            actions.sort(key=lambda a: abs(a["delta"]), reverse=True)
            if actions:
                out.append({"actions": actions[:4]})
        return out


_scorer: Optional[Scorer] = None


def get_scorer() -> Scorer:
    global _scorer
    if _scorer is None:
        _scorer = Scorer()
    return _scorer
