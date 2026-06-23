"""Deterministic checks for the AI loan officer money-path (run: python test_loan_officer.py).

No LLM needed: exercises score_with_overrides (the simulate_score tool + /whatif engine) and
the fast-fail path. The model's monotonic constraints guarantee the score directions below.
"""
import json
from types import SimpleNamespace

import app.services.loan_officer as lo

# A risky applicant (low savings, many EMIs, late bills). Hardcoded so the check is
# deterministic and needs no PDF parse or LLM call.
upi = {
    "avg_monthly_inflow": 15000.0,
    "income_regularity": 0.40,
    "savings_ratio": -0.05,
    "bill_on_time_ratio": 0.40,
    "discretionary_spend_ratio": 0.50,
    "emi_count": 3,
    "atm_withdrawal_ratio": 0.40,
}
psy = {c: 0.5 for c in ("psy_time_discount", "psy_cooperation", "psy_stress_response",
                        "psy_numeracy", "psy_risk_tolerance")}
row = SimpleNamespace(
    dependents=3, upi_features_json=json.dumps(upi), psychometric_json=json.dumps(psy),
    pd_score=0.8, tier="D", loan_amount=0, shap_json="[]", counterfactuals_json="[]",
    name="Test", language="en",
)

base = lo.score_with_overrides(row, {})
better = lo.score_with_overrides(row, {"savings_ratio": 0.5, "emi_count": 0, "bill_on_time_ratio": 1.0})
worse = lo.score_with_overrides(row, {"savings_ratio": -0.1, "emi_count": 5})

print("base  :", base)
print("better:", better)
print("worse :", worse)

assert better["pd_score"] < base["pd_score"], "risk-reducing overrides must lower PD"
assert worse["pd_score"] >= base["pd_score"] - 1e-9, "risk-increasing overrides must not lower PD"
assert base["score"] == round((1 - base["pd_score"]) * 100), "score is 100*(1-pd)"
assert better["tier"] <= base["tier"], "improving features should not worsen the tier letter"

# Fast-fail path: no LLM -> answer() raises LLMUnavailable (router turns this into a 503).
_orig = lo.get_chat_model
lo.get_chat_model = lambda: None
try:
    lo.answer(row, [], "why this tier?", "en")
    raise AssertionError("expected LLMUnavailable when no chat model")
except lo.LLMUnavailable:
    pass
finally:
    lo.get_chat_model = _orig

print("loan_officer money-path + fast-fail checks passed")
