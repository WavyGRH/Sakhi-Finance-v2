"""Sakhi AI loan officer: a grounded, vernacular explainer for one credit decision.

Given a stored Application (tier, score, SHAP drivers, counterfactual paths), it answers the
applicant's questions in their language using ONLY those facts, plus a `simulate_score` tool
the model may call to test "what if" changes against the real model. No invented numbers:
every hypothetical score/tier comes from the scorer, not the language model.
"""
from __future__ import annotations

import json
from typing import Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool

from app.services.llm import get_chat_model
from app.services.psychometric import composite_score
from app.services.scoring import HUMAN_LABELS, RISK_REDUCING_SIGN, get_scorer

# Features an applicant can realistically act on (the model's monotonic, actionable set).
ACTIONABLE = tuple(RISK_REDUCING_SIGN.keys())


class LLMUnavailable(RuntimeError):
    """Raised when no chat model is configured/reachable, so the router can 503 fast."""


def _base_payload(app_row) -> dict:
    """Rebuild the 9-feature scoring payload from the stored row (same shape as score.py)."""
    upi = json.loads(app_row.upi_features_json or "{}")
    psy = json.loads(app_row.psychometric_json or "{}")
    return {"dependents": app_row.dependents, **upi, "psychometric_score": composite_score(psy)}


def _score100(pd_score: float) -> int:
    return round((1.0 - pd_score) * 100)


def score_with_overrides(app_row, overrides: dict) -> dict:
    """Re-score the applicant with feature overrides applied. Shared by /whatif and the tool."""
    payload = {**_base_payload(app_row), **{k: v for k, v in (overrides or {}).items() if v is not None}}
    res = get_scorer().quick_score(payload)
    return {
        "pd_score": res["pd_score"],
        "score": _score100(res["pd_score"]),
        "tier": res["tier"],
        "loan_amount": res["loan_amount"],
    }


def build_context(app_row) -> dict:
    """Grounding facts the officer is allowed to use."""
    drivers = json.loads(app_row.shap_json or "[]")
    cfs = json.loads(app_row.counterfactuals_json or "[]")
    return {
        "name": app_row.name,
        "language": app_row.language,
        "score": _score100(app_row.pd_score),
        "tier": app_row.tier,
        "loan_amount": app_row.loan_amount,
        "drivers": [
            {"factor": d.get("label", d["feature"]), "value": d["feature_value"], "effect": d["direction"]}
            for d in drivers
        ],
        "improvement_paths": cfs,
    }


def _system_prompt(ctx: dict, language: str) -> str:
    lang_name = "Hindi (use Devanagari script)" if language == "hi" else "English"
    return (
        "You are Sakhi, a warm, plain-spoken loan officer for first-time borrowers in India. "
        "You explain ONE credit decision to the applicant. Use ONLY the facts in DECISION below "
        "and any numbers returned by the simulate_score tool. Never invent a score, tier, or loan "
        "amount. If asked something outside this decision, gently say you can only discuss their "
        f"result. Keep answers short (2 to 4 sentences), concrete, and encouraging. Reply in {lang_name}.\n\n"
        "When the applicant asks 'what if I change X', call simulate_score with the new value(s) and "
        "report the tier/score it returns. Tiers run A (best) to D. Score is out of 100.\n\n"
        f"DECISION:\n{json.dumps(ctx, ensure_ascii=False, indent=2)}"
    )


def _history_messages(history) -> list:
    msgs = []
    for h in history or []:
        role, content = h.get("role"), h.get("content", "")
        if not content:
            continue
        msgs.append(AIMessage(content=content) if role == "assistant" else HumanMessage(content=content))
    return msgs


def _make_tool(app_row):
    @tool
    def simulate_score(
        savings_ratio: Optional[float] = None,
        income_regularity: Optional[float] = None,
        bill_on_time_ratio: Optional[float] = None,
        psychometric_score: Optional[float] = None,
        discretionary_spend_ratio: Optional[float] = None,
        atm_withdrawal_ratio: Optional[float] = None,
        emi_count: Optional[int] = None,
    ) -> dict:
        """Re-score this applicant if they change one or more factors, using the real model.

        Pass only the factors to change, as ABSOLUTE target values. Ratios are 0..1
        (e.g. savings_ratio=0.3 means 30 percent). emi_count is a whole number of loans.
        Returns the new score (0..100), tier (A best to D), and eligible loan_amount.
        """
        overrides = {
            "savings_ratio": savings_ratio,
            "income_regularity": income_regularity,
            "bill_on_time_ratio": bill_on_time_ratio,
            "psychometric_score": psychometric_score,
            "discretionary_spend_ratio": discretionary_spend_ratio,
            "atm_withdrawal_ratio": atm_withdrawal_ratio,
            "emi_count": emi_count,
        }
        return score_with_overrides(app_row, overrides)

    return simulate_score


def answer(app_row, history, question: str, language: str) -> dict:
    """Run the grounded agent. Returns {reply, simulations}. Raises LLMUnavailable if no LLM."""
    model = get_chat_model()
    if model is None:
        raise LLMUnavailable()

    ctx = build_context(app_row)
    sim_tool = _make_tool(app_row)
    llm = model.bind_tools([sim_tool])

    msgs = [SystemMessage(content=_system_prompt(ctx, language)), *_history_messages(history),
            HumanMessage(content=question)]
    simulations: list[dict] = []
    ai = None
    for _ in range(3):  # bound latency: at most 3 tool rounds
        ai = llm.invoke(msgs)
        msgs.append(ai)
        if not getattr(ai, "tool_calls", None):
            break
        for tc in ai.tool_calls:
            result = sim_tool.invoke(tc["args"])
            simulations.append({"changes": tc["args"], "result": result})
            msgs.append(ToolMessage(content=json.dumps(result), tool_call_id=tc["id"]))

    reply = (ai.content if ai else "") or "Sorry, I could not put that into words just now. Please see your result above."
    return {"reply": reply, "simulations": simulations}
