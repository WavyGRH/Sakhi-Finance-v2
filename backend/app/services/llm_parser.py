"""
Provider-agnostic LLM parser for UPI / bank statement PDFs.

The brittle part of statement ingestion is turning a PDF into clean transaction rows:
banks differ in column order, date format, Dr/Cr conventions, and table styling, so a
fixed pdfplumber table reader breaks on anything but our synthetic format. Here the raw
statement TEXT (pdfplumber's reliable text layer) is handed to an LLM that returns
structured transactions, so any layout parses without per-bank rules.

The provider is swappable via LangChain's init_chat_model (LLM_PROVIDER / LLM_MODEL in
config), so the project is not tied to one vendor: Claude, OpenAI, a local Ollama model,
etc. The extracted rows flow through the same aggregate() used everywhere else, so there
is still exactly one feature-extraction path (the LLM only replaces the Date/Narration/
Debit/Credit extraction step).

This path is LLM-only by design (no pdfplumber fallback): if the LLM is unavailable or
returns nothing, extraction raises so the caller surfaces a clear error. The provider key
lives in backend/.env.
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

import pdfplumber
from pydantic import BaseModel, Field

from app.config import LLM_PARSER_MAX_CHARS
from app.services.llm import get_chat_model
from app.services.upi_parser import Transaction, UPIFeatures, aggregate

logger = logging.getLogger("sakhi.llm_parser")


class _LLMTxn(BaseModel):
    date: str = Field(description="Transaction date normalized to ISO format YYYY-MM-DD")
    narration: str = Field(description="Description / payee text, verbatim (keep merchant names and UPI/IMPS refs)")
    debit: float = Field(default=0.0, description="Money OUT (withdrawal/payment); 0 if this row is a credit")
    credit: float = Field(default=0.0, description="Money IN (deposit/salary); 0 if this row is a debit")


class _Statement(BaseModel):
    transactions: list[_LLMTxn] = Field(default_factory=list, description="Every real transaction row in the statement")


_PROMPT = (
    "You parse bank / UPI account statements. Extract EVERY transaction row from the "
    "statement text below into structured rows.\n"
    "- date: the transaction or value date, normalized to ISO YYYY-MM-DD.\n"
    "- narration: the description / payee text, verbatim (keep merchant names and UPI/IMPS/ACH refs).\n"
    "- debit: amount of money OUT (withdrawal, payment, EMI); 0 if the row is a credit.\n"
    "- credit: amount of money IN (deposit, salary); 0 if the row is a debit.\n"
    "- Each row is either a debit or a credit, not both. Strip currency symbols and thousands separators.\n"
    "- Skip opening/closing balance, subtotal, summary, and header rows. Only real transactions.\n\n"
    "Statement text:\n```\n{text}\n```"
)

_chain = None  # cached structured-output runnable (or None when no provider is available)
_chain_ready = False


def _extract_text(path: Path) -> str:
    """Pull the statement's text layer with pdfplumber (its reliable function, unlike
    table detection). Empty for scanned/image-only PDFs, which would need OCR or a
    vision-capable provider."""
    parts: list[str] = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            t = page.extract_text() or ""
            if t.strip():
                parts.append(t)
    return "\n".join(parts)


def _get_chain():
    """Build the structured-output runnable once from the shared chat model. Returns None
    when the LLM is unavailable, so callers degrade to the pdfplumber parser."""
    global _chain, _chain_ready
    if _chain_ready:
        return _chain
    _chain_ready = True
    model = get_chat_model()
    if model is None:
        logger.info("No LLM available; using pdfplumber table parser.")
        return None
    try:
        _chain = model.with_structured_output(_Statement)
        logger.info("LLM parser ready.")
    except Exception as e:
        logger.warning("LLM parser unavailable (%s); using pdfplumber table parser.", e)
        _chain = None
    return _chain


def _parse_date(s: str) -> Optional[datetime]:
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%b-%Y", "%d %b %Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _to_transaction(row: _LLMTxn) -> Optional[Transaction]:
    d = _parse_date(row.date)
    if d is None:
        return None
    debit = max(0.0, float(row.debit or 0.0))
    credit = max(0.0, float(row.credit or 0.0))
    if debit == 0.0 and credit == 0.0:
        return None
    return Transaction(date=d, narration=(row.narration or "").strip(), debit=round(debit, 2), credit=round(credit, 2))


def extract_transactions(path: Path) -> tuple[list[Transaction], str]:
    """Extract transactions from a statement PDF via the LLM. Returns (transactions, 'llm').

    LLM-only by design: there is no pdfplumber fallback. If the LLM is not configured,
    the PDF has no text layer, or extraction yields nothing, this raises so the caller
    surfaces a clear error instead of silently using a weaker parser.
    """
    chain = _get_chain()
    if chain is None:
        raise RuntimeError(
            "LLM parser is not configured. Set LLM_PROVIDER, LLM_MODEL, and the API key in backend/.env."
        )
    text = _extract_text(path)
    if not text.strip():
        raise RuntimeError("No text layer found in this PDF (scanned image?). Cannot parse without OCR.")
    result: _Statement = chain.invoke(_PROMPT.format(text=text[:LLM_PARSER_MAX_CHARS]))
    txs = [t for t in (_to_transaction(r) for r in result.transactions) if t is not None]
    if not txs:
        raise RuntimeError("The LLM found no transactions in this statement. Is it a UPI/bank statement?")
    return txs, "llm"


def parse_and_aggregate(path: Path) -> UPIFeatures:
    """Convenience: extract then aggregate into the model's feature vector."""
    txs, _ = extract_transactions(path)
    return aggregate(txs)
