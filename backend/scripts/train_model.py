
"""Train the Sakhi LightGBM PD model on synthetic data.

Phase 3 trustworthiness build:
- monotonic constraints encode domain priors (savings down -> risk down, etc.), which
  kill noise-driven non-monotonicities and make SHAP/DiCE coherent;
- regularisation (fewer leaves, larger leaves, L2) closes the train/test overfit gap;
- isotonic calibration maps raw scores to honest probabilities, because tiers are
  thresholds on PD so calibration matters more than AUC for correct tier boundaries.

Split is 60/20/20: booster trains on 60%, the calibrator is fit on 20% (also used for
early stopping), and all reported metrics are on the untouched 20% test set.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import (
    FEATURE_LIST_PATH,
    MODELS_DIR,
    PD_CALIBRATOR_PATH,
    PD_MODEL_PATH,
    TIER_THRESHOLDS,
    TRAIN_DATA_PATH,
)
from app.services.calibration import PlattCalibrator

# Monotonic direction per feature: +1 = higher value raises PD, -1 = lowers PD.
# These are the domain priors a risk officer would expect, and they match the signs of
# the generative label, so the model cannot learn a spurious reversed relationship.
MONOTONE = {
    "avg_monthly_inflow": -1,
    "income_regularity": -1,
    "savings_ratio": -1,
    "bill_on_time_ratio": -1,
    "discretionary_spend_ratio": 1,
    "emi_count": 1,
    "atm_withdrawal_ratio": 1,
    "psychometric_score": -1,
    "dependents": 1,
}


def expected_calibration_error(y_true: np.ndarray, prob: np.ndarray, n_bins: int = 10) -> float:
    """Mean gap between predicted confidence and observed frequency across equal-width bins."""
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    idx = np.clip(np.digitize(prob, edges) - 1, 0, n_bins - 1)
    ece, n = 0.0, len(prob)
    for b in range(n_bins):
        mask = idx == b
        if not mask.any():
            continue
        ece += (mask.sum() / n) * abs(prob[mask].mean() - y_true[mask].mean())
    return float(ece)


def disparate_impact(group_rates: dict) -> float:
    """80%-rule ratio: lowest group approval rate / highest. 1.0 = perfect parity."""
    vals = [v for v in group_rates.values() if v is not None]
    hi = max(vals) if vals else 0.0
    return round(min(vals) / hi, 3) if hi > 0 else 1.0


def compute_fairness(df_te, y_te, p_cal, thr_pd: float) -> dict:
    """Compare an income-gate Baseline vs Sakhi on the test set, per gender and region.

    Sakhi approves when calibrated PD < thr_pd (tier A/B/C). The Baseline is a transparent
    income gate whose threshold is set so its OVERALL approval rate matches Sakhi's, isolating
    how each model distributes approvals across groups. Reports approval rate per group, the
    disparate-impact ratio (80% rule), equal-opportunity TPR (approval among non-defaulters),
    and Sakhi's calibration per group.
    """
    y = y_te.to_numpy()
    sakhi_appr = (p_cal < thr_pd).astype(int)
    inc = df_te["avg_monthly_inflow"].to_numpy()
    target = float(sakhi_appr.mean())
    thr_inc = float(np.quantile(inc, max(0.0, 1.0 - target)))
    base_appr = (inc >= thr_inc).astype(int)
    nd = y == 0

    def _rate(mask, appr):
        return round(float(appr[mask].mean()), 3) if mask.any() else None

    def _axis(col, appr):
        g = {grp: _rate(col == grp, appr) for grp in sorted(set(col))}
        di = disparate_impact(g)
        return {"groups": g, "disparate_impact": di, "pass": di >= 0.8}

    axes, calib = {}, {}
    for axis in ("gender", "region"):
        col = df_te[axis].to_numpy()
        groups = sorted(set(col))
        axes[axis] = {
            "baseline": _axis(col, base_appr),
            "sakhi": _axis(col, sakhi_appr),
            "sakhi_tpr": {grp: _rate((col == grp) & nd, sakhi_appr) for grp in groups},
        }
        calib[axis] = {
            grp: {"pred": round(float(p_cal[col == grp].mean()), 3),
                  "obs": round(float(y[col == grp].mean()), 3)}
            for grp in groups
        }
    return {
        "approval_threshold_pd": thr_pd,
        "overall_approval": {"sakhi": round(target, 3), "baseline": round(float(base_appr.mean()), 3)},
        "axes": axes,
        "sakhi_calibration_by_group": calib,
        "n_test": int(len(y)),
        "baseline_rule": f"avg_monthly_inflow >= {round(thr_inc)}",
    }


def main() -> None:
    if not TRAIN_DATA_PATH.exists():
        print(f"Training data not found at {TRAIN_DATA_PATH}. Run generate_synthetic_data.py first.")
        sys.exit(1)

    df = pd.read_csv(TRAIN_DATA_PATH)
    features = json.loads(FEATURE_LIST_PATH.read_text())
    X = df[features]
    y = df["default"]

    # 60 / 20 / 20 split: booster train / calibration (+ early stop) / held-out test.
    X_tr, X_tmp, y_tr, y_tmp = train_test_split(X, y, test_size=0.4, random_state=42, stratify=y)
    X_cal, X_te, y_cal, y_te = train_test_split(X_tmp, y_tmp, test_size=0.5, random_state=42, stratify=y_tmp)

    params = {
        "objective": "binary",
        "metric": "auc",
        "learning_rate": 0.05,
        "num_leaves": 31,
        "min_data_in_leaf": 50,
        "lambda_l2": 2.0,
        "feature_fraction": 0.9,
        "bagging_fraction": 0.9,
        "bagging_freq": 5,
        "monotone_constraints": [MONOTONE[f] for f in features],
        "verbose": -1,
    }
    dtrain = lgb.Dataset(X_tr, y_tr)
    dvalid = lgb.Dataset(X_cal, y_cal, reference=dtrain)
    model = lgb.train(
        params,
        dtrain,
        num_boost_round=600,
        valid_sets=[dtrain, dvalid],
        valid_names=["train", "valid"],
        callbacks=[lgb.early_stopping(30), lgb.log_evaluation(50)],
    )

    # Platt calibration on the calibration split (smooth + strictly monotonic, so it
    # preserves score resolution and tier boundaries).
    p_cal_raw = model.predict(X_cal)
    calibrator = PlattCalibrator().fit(p_cal_raw, y_cal)

    # Evaluate on the untouched test split. AUC is invariant under monotonic calibration,
    # so it is the same for raw and calibrated scores; calibration shows up in ECE.
    p_te_raw = model.predict(X_te)
    p_te_cal = np.asarray(calibrator.predict(p_te_raw))
    auc = roc_auc_score(y_te, p_te_raw)
    train_auc = roc_auc_score(y_tr, model.predict(X_tr))
    ece_raw = expected_calibration_error(y_te.to_numpy(), p_te_raw)
    ece_cal = expected_calibration_error(y_te.to_numpy(), p_te_cal)

    print(f"\nTest AUC: {auc:.4f}  (train {train_auc:.4f}, gap {train_auc - auc:.4f})")
    print(f"ECE raw: {ece_raw:.4f} -> calibrated: {ece_cal:.4f}")

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    model.save_model(str(PD_MODEL_PATH))
    joblib.dump(calibrator, PD_CALIBRATOR_PATH)
    print(f"Model written to {PD_MODEL_PATH}")
    print(f"Calibrator written to {PD_CALIBRATOR_PATH}")

    metrics = {
        "auc": float(auc),
        "train_auc": float(train_auc),
        "overfit_gap": float(train_auc - auc),
        "ece_raw": ece_raw,
        "ece_calibrated": ece_cal,
        "n_train": int(len(X_tr)),
        "n_calibration": int(len(X_cal)),
        "n_test": int(len(X_te)),
        "default_rate_train": float(y_tr.mean()),
        "default_rate_test": float(y_te.mean()),
        "monotone_constraints": {f: MONOTONE[f] for f in features},
        "feature_importance": {
            f: float(v) for f, v in zip(features, model.feature_importance(importance_type="gain"))
        },
    }
    (MODELS_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(f"Metrics written to {MODELS_DIR / 'metrics.json'}")

    # Fairness audit (needs the protected columns, which live on df, not X). Test rows map
    # back by index. Skipped gracefully if the data predates the gender/region columns.
    if {"gender", "region"}.issubset(df.columns):
        df_te = df.loc[X_te.index]
        fairness = compute_fairness(df_te, y_te, p_te_cal, float(TIER_THRESHOLDS["C"]))
        (MODELS_DIR / "fairness.json").write_text(json.dumps(fairness, indent=2))
        g, r = fairness["axes"]["gender"], fairness["axes"]["region"]
        print(f"Fairness written. disparate impact  baseline g/r: "
              f"{g['baseline']['disparate_impact']}/{r['baseline']['disparate_impact']}  "
              f"sakhi g/r: {g['sakhi']['disparate_impact']}/{r['sakhi']['disparate_impact']}")
    else:
        print("No gender/region columns in train.csv; skipping fairness audit.")


if __name__ == "__main__":
    main()
