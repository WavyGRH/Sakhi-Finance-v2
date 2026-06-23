"""
Synthetic data generator for Sakhi.

Produces:
  1. A labeled training table (CSV) of borrowers with engineered UPI features,
     psychometric scores, and a binary `default` label. Used to train LightGBM.
  2. A small set of synthetic UPI statement PDFs the parser can ingest end-to-end.

The default-generation process is structural, not random: PD is a logistic
function of the same features the model later learns from, plus noise. This
ensures the trained model has real signal to find without us hand-crafting
weights.

There is exactly one feature-extraction path. Every applicant is turned into
transaction rows, those rows are parsed by the same upi_parser.aggregate() used
at inference, and the default label is computed from the parsed feature vector.
A latent profile is still sampled per applicant, but it only drives transaction
generation and supplies the non-UPI features (psychometric scores, age,
dependents) that do not come from a UPI statement. The model never sees a
sampled UPI feature value, only a parsed one, so there is no train/serve skew.
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import MODELS_DIR, PDF_DIR, TRAIN_DATA_PATH, FEATURE_LIST_PATH
from app.services.upi_parser import (
    BILLER_MERCHANTS,
    DISCRETIONARY_MERCHANTS,
    DUE_DAY,
    EMI_LENDERS,
    GROCERY_MERCHANTS,
    P2P_NAMES,
    Transaction,
    aggregate,
)
from app.services.psychometric import composite_score

fake = Faker("en_IN")
random.seed(42)
np.random.seed(42)
Faker.seed(42)

FEATURES = [
    "avg_monthly_inflow",
    "income_regularity",
    "savings_ratio",
    "bill_on_time_ratio",
    "discretionary_spend_ratio",
    "emi_count",
    "atm_withdrawal_ratio",
    "psychometric_score",
    "dependents",
]

# Irreducible noise in the generative label. Larger = harder problem = lower Bayes-optimal
# AUC. Tuned (noise sweep + data-size sweep) to land test AUC ~0.68-0.70; lower values
# don't help because the Bernoulli draw from the logistic caps separability.
LABEL_NOISE_SD = 0.16


def _sample_applicant() -> dict:
    income = float(np.clip(np.random.lognormal(mean=10.1, sigma=0.55), 6000, 200000))
    regularity = float(np.clip(np.random.beta(5, 2), 0.1, 0.99))
    savings = float(np.clip(np.random.normal(0.18, 0.12), -0.1, 0.6))
    discretionary = float(np.clip(np.random.beta(2, 5), 0.0, 0.7))
    emi_count = int(np.clip(np.random.poisson(0.6), 0, 5))
    atm_ratio = float(np.clip(np.random.beta(2, 6), 0.0, 0.7))
    p2p_ratio = float(np.clip(np.random.beta(3, 5), 0.0, 0.8))
    bill_on_time = float(np.clip(np.random.beta(5, 2), 0.1, 1.0))

    psy_td = float(np.clip(np.random.beta(4, 3), 0.05, 0.99))
    psy_risk = float(np.clip(np.random.beta(3, 3), 0.05, 0.99))
    psy_coop = float(np.clip(np.random.beta(5, 2), 0.05, 0.99))
    psy_num = float(np.clip(np.random.beta(4, 2), 0.05, 0.99))
    psy_stress = float(np.clip(np.random.beta(4, 3), 0.05, 0.99))

    dependents = int(np.clip(np.random.poisson(1.6), 0, 6))

    # Protected attributes (NOT model features), drawn last so the feature draws above keep
    # their order. Women and rural applicants have lower DOCUMENTED income (a real-world gap:
    # rural per-capita income is roughly half of urban per NSO/PLFS, and women's recorded
    # labour income runs below men's), but their cash-flow discipline is drawn independent of
    # group. This is what lets an income gate disadvantage them while Sakhi, which scores
    # discipline, does not. The multiplier applies to income only.
    gender = "F" if np.random.random() < 0.5 else "M"
    region = "rural" if np.random.random() < 0.5 else "urban"
    income_mult = (0.78 if gender == "F" else 1.0) * (0.55 if region == "rural" else 1.0)
    income = float(np.clip(income * income_mult, 6000, 200000))

    return {
        "avg_monthly_inflow": income,
        "income_regularity": regularity,
        "savings_ratio": savings,
        "discretionary_spend_ratio": discretionary,
        "emi_count": emi_count,
        "atm_withdrawal_ratio": atm_ratio,
        "p2p_transfer_ratio": p2p_ratio,
        "bill_on_time_ratio": bill_on_time,
        "psy_time_discount": psy_td,
        "psy_risk_tolerance": psy_risk,
        "psy_cooperation": psy_coop,
        "psy_numeracy": psy_num,
        "psy_stress_response": psy_stress,
        "dependents": dependents,
        "gender": gender,
        "region": region,
    }


def _label(row: dict) -> int:
    """Generative truth: PD is a logit of the model features. Model then learns it back.

    Every feature in FEATURES carries a term here with a coherent direction, so there are
    no dead features. bill_on_time_ratio (repayment discipline) and psychometric_score
    (the four-construct composite) both push risk down.
    """
    z = (
        4.5
        + -2.5 * row["income_regularity"]
        + -3.0 * row["savings_ratio"]
        + -2.0 * row["bill_on_time_ratio"]
        + -3.0 * row["psychometric_score"]
        + 1.5 * row["discretionary_spend_ratio"]
        + 0.8 * row["atm_withdrawal_ratio"]
        + 0.45 * row["emi_count"]
        + -0.000004 * row["avg_monthly_inflow"]
        + 0.12 * row["dependents"]
        + np.random.normal(0, LABEL_NOISE_SD)
    )
    pd_true = 1.0 / (1.0 + np.exp(-z))
    return int(np.random.random() < pd_true)


def _row_from_profile(profile: dict) -> dict:
    """Turn a latent profile into the parsed feature vector the model trains on.

    The UPI features come from aggregate(), the exact parser used at inference, so a
    training row is literally a parsed feature vector. The non-UPI features
    (psychometric_score, dependents) are taken straight from the profile because a UPI
    statement cannot produce them; at inference psychometric_score is the same
    four-construct composite computed from the 10-question test, and dependents comes from
    the applicant form. age is still collected for KYC/display but is not a credit signal.
    """
    tx_dicts = _generate_transactions(profile, months=6)
    txs = [
        Transaction(date=t["date"], narration=t["narration"], debit=t["debit"], credit=t["credit"])
        for t in tx_dicts
    ]
    feats = aggregate(txs)
    return {
        "avg_monthly_inflow": feats.avg_monthly_inflow,
        "income_regularity": feats.income_regularity,
        "savings_ratio": feats.savings_ratio,
        "bill_on_time_ratio": feats.bill_on_time_ratio,
        "discretionary_spend_ratio": feats.discretionary_spend_ratio,
        "emi_count": feats.emi_count,
        "atm_withdrawal_ratio": feats.atm_withdrawal_ratio,
        "psychometric_score": composite_score(profile),
        "dependents": profile["dependents"],
        # Protected attributes carried through for the fairness audit; NOT in FEATURES.
        "gender": profile["gender"],
        "region": profile["region"],
    }


def build_training_table(n: int = 6000) -> pd.DataFrame:
    rows = []
    for _ in range(n):
        profile = _sample_applicant()
        row = _row_from_profile(profile)
        row["default"] = _label(row)
        rows.append(row)
    df = pd.DataFrame(rows, columns=FEATURES + ["gender", "region", "default"])
    return df


def _generate_transactions(profile: dict, months: int = 6) -> list[dict]:
    """Build transaction list consistent with the applicant's feature profile."""
    txs = []
    today = datetime(2026, 5, 1)
    start = today - timedelta(days=months * 30)

    monthly_inflow = profile["avg_monthly_inflow"]
    salary_day_jitter = 1.0 - profile["income_regularity"]
    savings = profile["savings_ratio"]

    # Each obligation is a distinct lender, chosen once per applicant so the same set
    # recurs every month. The parser counts distinct recurring lenders as emi_count.
    emi_lenders = random.sample(list(EMI_LENDERS), k=min(profile["emi_count"], len(EMI_LENDERS)))

    # Three recurring billers per applicant (e.g. electricity, mobile, gas), each paid
    # monthly. Each payment lands on-time (by the due day) with probability
    # bill_on_time_ratio; the parser recovers that share as bill_on_time_ratio.
    billers = random.sample(list(BILLER_MERCHANTS), k=3)

    for m in range(months):
        month_start = start + timedelta(days=30 * m)
        month_debits: list[dict] = []

        salary_offset = int(np.random.normal(2, salary_day_jitter * 8))
        salary_date = month_start + timedelta(days=max(1, min(28, 2 + salary_offset)))
        txs.append({
            "date": salary_date,
            "narration": "UPI/CR/SALARY/HRMS",
            "credit": round(monthly_inflow, 2),
            "debit": 0.0,
        })

        n_disc = max(1, int(8 + profile["discretionary_spend_ratio"] * 20))
        for _ in range(n_disc):
            d = month_start + timedelta(days=random.randint(0, 29))
            amt = round(np.random.uniform(80, 1500) * (0.3 + profile["discretionary_spend_ratio"]), 2)
            month_debits.append({
                "date": d,
                "narration": f"UPI/DR/{random.choice(DISCRETIONARY_MERCHANTS)}",
                "credit": 0.0,
                "debit": amt,
            })

        # Recurring billers (essential): one payment each per month, timed on-time or late
        # per the applicant's bill_on_time_ratio. Day-of-month is pinned so the parser's
        # due-window check (day <= DUE_DAY) is meaningful.
        for biller in billers:
            on_time = random.random() < profile["bill_on_time_ratio"]
            day = random.randint(1, DUE_DAY) if on_time else random.randint(DUE_DAY + 1, 28)
            month_debits.append({
                "date": month_start.replace(day=day),
                "narration": f"UPI/DR/{biller}",
                "credit": 0.0,
                "debit": round(np.random.uniform(300, 2500), 2),
            })

        # Groceries (essential): add to total outflow but not counted as discretionary.
        for _ in range(2):
            d = month_start + timedelta(days=random.randint(0, 29))
            month_debits.append({
                "date": d,
                "narration": f"UPI/DR/{random.choice(GROCERY_MERCHANTS)}",
                "credit": 0.0,
                "debit": round(np.random.uniform(500, 4000), 2),
            })

        n_p2p = int(profile["p2p_transfer_ratio"] * 12)
        for _ in range(n_p2p):
            d = month_start + timedelta(days=random.randint(0, 29))
            month_debits.append({
                "date": d,
                "narration": f"UPI/DR/{random.choice(P2P_NAMES)}",
                "credit": 0.0,
                "debit": round(np.random.uniform(100, 3000), 2),
            })

        n_atm = int(profile["atm_withdrawal_ratio"] * 8)
        for _ in range(n_atm):
            d = month_start + timedelta(days=random.randint(0, 29))
            month_debits.append({
                "date": d,
                "narration": "ATM/CASH WITHDRAWAL",
                "credit": 0.0,
                "debit": round(float(np.random.choice([500, 1000, 2000, 5000])), 2),
            })

        for lender in emi_lenders:
            d = month_start + timedelta(days=random.randint(3, 7))
            month_debits.append({
                "date": d,
                "narration": f"ACH/EMI/{lender}",
                "credit": 0.0,
                "debit": round(np.random.uniform(2000, 12000), 2),
            })

        # Scale this month's debits uniformly so total outflow equals the target implied
        # by the savings ratio. Uniform scaling pins parsed savings_ratio to the intended
        # value while preserving every share-based feature (discretionary and ATM shares,
        # EMI count, bill timing are all invariant). This removes the old overspend tail
        # that let savings dominate and inflate AUC, and makes spend track income.
        target_outflow = monthly_inflow * (1 - savings)
        current_outflow = sum(t["debit"] for t in month_debits)
        if current_outflow > 0:
            scale = target_outflow / current_outflow
            for t in month_debits:
                t["debit"] = round(t["debit"] * scale, 2)
        txs.extend(month_debits)

    txs.sort(key=lambda x: x["date"])
    return txs


def render_pdf(path: Path, holder_name: str, vpa: str, txs: list[dict]) -> None:
    doc = SimpleDocTemplate(str(path), pagesize=A4, title="UPI Statement")
    styles = getSampleStyleSheet()
    story = []
    story.append(Paragraph(f"<b>UPI Account Statement</b>", styles["Title"]))
    story.append(Paragraph(f"Account Holder: {holder_name}", styles["Normal"]))
    story.append(Paragraph(f"VPA: {vpa}", styles["Normal"]))
    story.append(Paragraph(
        f"Period: {txs[0]['date'].strftime('%d-%b-%Y')} to {txs[-1]['date'].strftime('%d-%b-%Y')}",
        styles["Normal"],
    ))
    story.append(Spacer(1, 12))

    data = [["Date", "Narration", "Debit (INR)", "Credit (INR)"]]
    for t in txs:
        data.append([
            t["date"].strftime("%d-%m-%Y"),
            t["narration"][:48],
            f"{t['debit']:.2f}" if t["debit"] else "",
            f"{t['credit']:.2f}" if t["credit"] else "",
        ])

    tbl = Table(data, colWidths=[70, 260, 80, 80], repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#222244")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("ALIGN", (2, 0), (3, -1), "RIGHT"),
    ]))
    story.append(tbl)
    doc.build(story)


def generate_sample_pdfs(n: int = 4) -> list[Path]:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    paths = []
    # Tuned so that, with a typical psychometric profile, the four samples land in
    # distinct tiers under the calibrated model: excellent A, good A, borderline C,
    # risky D. (Tier also depends on the applicant's psychometric answers in the demo.)
    archetypes = [
        ("good", {"income_regularity": 0.90, "savings_ratio": 0.26, "discretionary_spend_ratio": 0.20,
                  "atm_withdrawal_ratio": 0.07, "p2p_transfer_ratio": 0.2, "emi_count": 0,
                  "avg_monthly_inflow": 42000, "bill_on_time_ratio": 0.88}),
        ("borderline", {"income_regularity": 0.80, "savings_ratio": 0.16, "discretionary_spend_ratio": 0.30,
                        "atm_withdrawal_ratio": 0.12, "p2p_transfer_ratio": 0.35, "emi_count": 1,
                        "avg_monthly_inflow": 30000, "bill_on_time_ratio": 0.75}),
        ("risky", {"income_regularity": 0.35, "savings_ratio": -0.05, "discretionary_spend_ratio": 0.55,
                   "atm_withdrawal_ratio": 0.40, "p2p_transfer_ratio": 0.6, "emi_count": 3,
                   "avg_monthly_inflow": 15000, "bill_on_time_ratio": 0.35}),
        ("excellent", {"income_regularity": 0.98, "savings_ratio": 0.40, "discretionary_spend_ratio": 0.10,
                       "atm_withdrawal_ratio": 0.03, "p2p_transfer_ratio": 0.1, "emi_count": 0,
                       "avg_monthly_inflow": 65000, "bill_on_time_ratio": 0.98}),
    ]

    for label, profile in archetypes[:n]:
        txs = _generate_transactions(profile, months=6)
        name = fake.name()
        vpa = name.split()[0].lower() + "@oksbi"
        path = PDF_DIR / f"sample_{label}.pdf"
        render_pdf(path, name, vpa, txs)
        paths.append(path)
    return paths


def main():
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    print("Generating training table...")
    df = build_training_table(n=25000)
    df.to_csv(TRAIN_DATA_PATH, index=False)
    print(f"  wrote {TRAIN_DATA_PATH} ({len(df)} rows, default rate = {df['default'].mean():.3f})")

    with open(FEATURE_LIST_PATH, "w") as f:
        json.dump(FEATURES, f, indent=2)
    print(f"  wrote {FEATURE_LIST_PATH}")

    print("Generating sample UPI PDFs...")
    paths = generate_sample_pdfs(n=4)
    for p in paths:
        print(f"  wrote {p.name}")


if __name__ == "__main__":
    main()
