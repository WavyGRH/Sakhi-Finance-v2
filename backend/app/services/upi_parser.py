"""
UPI bank statement PDF parser.

Reads a PDF, extracts the transaction table (Date / Narration / Debit / Credit),
and aggregates it into the same feature vector the LightGBM model expects.

Aggregation logic mirrors the synthetic generator's signal definitions:
- avg_monthly_inflow:   mean of monthly credit totals
- income_regularity:    1 - (std of salary-credit gap days / 15), clipped to [0,1]
- savings_ratio:        (inflow - outflow) / inflow
- bill_on_time_ratio:   share of recurring-biller payments made by the due window
- discretionary_spend_ratio: spend on food/entertainment merchants / total debit
- emi_count:            distinct recurring EMI lenders (obligations seen in >=2 months)
- atm_withdrawal_ratio: ATM debit / total debit
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import mean, pstdev
from typing import Optional

import pdfplumber

DATE_RX = re.compile(r"^\d{2}-\d{2}-\d{4}$")

# Shared merchant vocabulary. The synthetic generator emits transactions from these
# exact lists and the parser recognizes the same names, so the two paths cannot drift.
# Discretionary = food delivery, shopping, entertainment (counts toward
# discretionary_spend_ratio). Groceries and billers are essential spend and are
# deliberately excluded from DISCRETIONARY_KW.
DISCRETIONARY_MERCHANTS = ("Zomato", "Swiggy", "BookMyShow", "Amazon", "Flipkart", "Myntra")
GROCERY_MERCHANTS = ("More Supermarket", "Reliance Fresh")
# Recurring billers: electricity, mobile/postpaid, gas, broadband, DTH. Paid monthly with
# a due date, so they carry the bill_on_time_ratio signal (the closest UPI proxy for
# repayment discipline).
BILLER_MERCHANTS = ("BSES Delhi", "Tata Power", "Airtel Postpaid", "Mahanagar Gas", "ACT Broadband")
P2P_NAMES = ("Ramesh Kumar", "Sita Devi", "Anand S", "Priya P")
EMI_LENDERS = ("HDFC LOAN", "BAJAJ FINSERV", "TATA CAPITAL", "MUTHOOT FINANCE", "HDB FINANCIAL")

DISCRETIONARY_KW = tuple(m.lower() for m in DISCRETIONARY_MERCHANTS)
BILLER_KW = tuple(m.lower() for m in BILLER_MERCHANTS)
EMI_KW = ("emi", "loan", "ach/")
ATM_KW = ("atm",)
SALARY_KW = ("salary", "hrms", "payroll")
DUE_DAY = 10  # bills assumed due by this day-of-month; paid later = late


@dataclass
class Transaction:
    date: datetime
    narration: str
    debit: float
    credit: float


@dataclass
class UPIFeatures:
    avg_monthly_inflow: float
    income_regularity: float
    savings_ratio: float
    bill_on_time_ratio: float
    discretionary_spend_ratio: float
    emi_count: int
    atm_withdrawal_ratio: float
    raw_tx_count: int
    months_observed: int


def _to_float(v: Optional[str]) -> float:
    if not v:
        return 0.0
    v = v.replace(",", "").strip()
    if not v:
        return 0.0
    try:
        return float(v)
    except ValueError:
        return 0.0


def parse_pdf(path: Path) -> list[Transaction]:
    txs: list[Transaction] = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables() or []:
                for row in table:
                    if not row or not row[0]:
                        continue
                    cell0 = row[0].strip()
                    if not DATE_RX.match(cell0):
                        continue
                    date = datetime.strptime(cell0, "%d-%m-%Y")
                    narration = (row[1] or "").strip()
                    debit = _to_float(row[2] if len(row) > 2 else None)
                    credit = _to_float(row[3] if len(row) > 3 else None)
                    txs.append(Transaction(date, narration, debit, credit))
    return txs


def _kw(narration: str, keywords: tuple[str, ...]) -> bool:
    n = narration.lower()
    return any(k in n for k in keywords)


def aggregate(txs: list[Transaction]) -> UPIFeatures:
    if not txs:
        return UPIFeatures(0, 0, 0, 0.5, 0, 0, 0, 0, 0)

    monthly_in: dict[tuple[int, int], float] = defaultdict(float)
    monthly_out: dict[tuple[int, int], float] = defaultdict(float)
    emi_lender_months: dict[str, set[tuple[int, int]]] = defaultdict(set)
    biller_months: dict[str, set[tuple[int, int]]] = defaultdict(set)
    biller_ontime: dict[str, int] = defaultdict(int)
    biller_total: dict[str, int] = defaultdict(int)
    observed_months: set[tuple[int, int]] = set()
    salary_dates: list[int] = []

    total_debit = 0.0
    disc_debit = 0.0
    atm_debit = 0.0

    for t in txs:
        ym = (t.date.year, t.date.month)
        observed_months.add(ym)
        if t.credit > 0:
            monthly_in[ym] += t.credit
            if _kw(t.narration, SALARY_KW):
                salary_dates.append(t.date.day)
        if t.debit > 0:
            monthly_out[ym] += t.debit
            total_debit += t.debit
            if _kw(t.narration, DISCRETIONARY_KW):
                disc_debit += t.debit
            if _kw(t.narration, ATM_KW):
                atm_debit += t.debit
            if _kw(t.narration, EMI_KW):
                lender = t.narration.split("/")[-1].strip().lower()
                emi_lender_months[lender].add(ym)
            elif _kw(t.narration, BILLER_KW):
                biller = t.narration.split("/")[-1].strip().lower()
                biller_months[biller].add(ym)
                biller_total[biller] += 1
                if t.date.day <= DUE_DAY:
                    biller_ontime[biller] += 1

    months = sorted(set(monthly_in) | set(monthly_out))
    n_months = max(1, len(months))

    inflows = [monthly_in.get(m, 0) for m in months]
    outflows = [monthly_out.get(m, 0) for m in months]
    avg_inflow = mean(inflows) if inflows else 0
    total_in = sum(inflows)
    total_out = sum(outflows)
    savings_ratio = (total_in - total_out) / total_in if total_in > 0 else 0

    if len(salary_dates) >= 2:
        regularity = max(0.0, 1.0 - pstdev(salary_dates) / 15.0)
    elif len(salary_dates) == 1:
        regularity = 0.5
    else:
        regularity = 0.0
    regularity = min(1.0, regularity)

    # emi_count = number of distinct recurring EMI obligations (lenders). An obligation
    # must recur in >=2 observed months to count. If the statement spans fewer than 2
    # months recurrence cannot be assessed, so fall back to distinct lenders present.
    # Capped at 5 to match the model's trained feature range.
    multi_month = len(observed_months) >= 2
    if multi_month:
        emi_count = sum(1 for ms in emi_lender_months.values() if len(ms) >= 2)
    else:
        emi_count = len(emi_lender_months)
    emi_count = min(5, emi_count)

    # bill_on_time_ratio = share of recurring-biller payments made by the due window.
    # A recurring biller is one seen in >=2 months; if the statement is too short to
    # assess recurrence, count all billers present. No billers -> 0.5 (neutral).
    recurring = [b for b in biller_total if (len(biller_months[b]) >= 2 or not multi_month)]
    bill_total = sum(biller_total[b] for b in recurring)
    bill_ontime = sum(biller_ontime[b] for b in recurring)
    bill_on_time_ratio = (bill_ontime / bill_total) if bill_total else 0.5

    return UPIFeatures(
        avg_monthly_inflow=round(avg_inflow, 2),
        income_regularity=round(regularity, 3),
        savings_ratio=round(savings_ratio, 3),
        bill_on_time_ratio=round(bill_on_time_ratio, 3),
        discretionary_spend_ratio=round(disc_debit / total_debit, 3) if total_debit else 0,
        emi_count=emi_count,
        atm_withdrawal_ratio=round(atm_debit / total_debit, 3) if total_debit else 0,
        raw_tx_count=len(txs),
        months_observed=n_months,
    )


def parse_and_aggregate(path: Path) -> UPIFeatures:
    return aggregate(parse_pdf(path))
