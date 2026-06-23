"""Checks for the fairness feature (run: python test_fairness.py from backend/).

Task 1: generator emits protected attributes with a documented-income gap but group-
independent discipline, and keeps them out of the model feature set.
Task 3: disparate-impact ratio helper.
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND))                 # for `app`
sys.path.insert(0, str(BACKEND / "scripts"))     # for the generator/trainer modules

import generate_synthetic_data as gen


def test_protected_attrs_present_and_income_gap():
    df = gen.build_training_table(n=2500)
    assert {"gender", "region"}.issubset(df.columns), "gender/region columns missing"
    assert set(df["gender"]) <= {"M", "F"}
    assert set(df["region"]) <= {"urban", "rural"}
    # protected attrs are NOT model features (no disparate treatment by construction)
    assert "gender" not in gen.FEATURES and "region" not in gen.FEATURES
    # documented-income gap (means), the realistic part
    assert df[df.gender == "F"]["avg_monthly_inflow"].mean() < df[df.gender == "M"]["avg_monthly_inflow"].mean()
    assert df[df.region == "rural"]["avg_monthly_inflow"].mean() < df[df.region == "urban"]["avg_monthly_inflow"].mean()
    # discipline is group-independent (savings means close)
    g_gap = abs(df[df.gender == "F"]["savings_ratio"].mean() - df[df.gender == "M"]["savings_ratio"].mean())
    r_gap = abs(df[df.region == "rural"]["savings_ratio"].mean() - df[df.region == "urban"]["savings_ratio"].mean())
    assert g_gap < 0.03 and r_gap < 0.03, f"discipline should be group-independent (gaps {g_gap:.3f}, {r_gap:.3f})"
    print("Task1 ok | income F<M, rural<urban; savings gaps", round(g_gap, 3), round(r_gap, 3))


def test_disparate_impact_ratio():
    from train_model import disparate_impact
    assert disparate_impact({"A": 0.8, "B": 0.4}) == 0.5
    assert disparate_impact({"A": 0.5, "B": 0.5}) == 1.0
    print("Task3 disparate_impact ok")


if __name__ == "__main__":
    test_protected_attrs_present_and_income_gap()
    try:
        test_disparate_impact_ratio()
    except ImportError:
        print("Task3 disparate_impact not implemented yet (expected until Task 3)")
    print("test_fairness checks passed")
