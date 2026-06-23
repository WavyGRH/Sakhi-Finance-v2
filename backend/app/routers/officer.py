"""AI loan officer endpoints: grounded vernacular chat (/explain) + deterministic what-if (/whatif)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import Application, get_session
from app.services.loan_officer import LLMUnavailable, answer, score_with_overrides

router = APIRouter()


class ChatTurn(BaseModel):
    role: str
    content: str


class ExplainRequest(BaseModel):
    application_id: int
    question: str
    history: list[ChatTurn] = []
    language: Optional[str] = None


class WhatIfRequest(BaseModel):
    application_id: int
    overrides: dict = {}


def _row(db: Session, app_id: int) -> Application:
    r = db.query(Application).filter(Application.id == app_id).first()
    if not r:
        raise HTTPException(404, "Application not found")
    return r


@router.post("/explain")
def explain(req: ExplainRequest, db: Session = Depends(get_session)):
    row = _row(db, req.application_id)
    try:
        return answer(row, [t.dict() for t in req.history], req.question, req.language or row.language)
    except LLMUnavailable:
        raise HTTPException(
            503,
            "Sakhi's AI assistant needs an internet connection right now. Your decision and the tips above still apply.",
        )


@router.post("/whatif")
def whatif(req: WhatIfRequest, db: Session = Depends(get_session)):
    row = _row(db, req.application_id)
    return score_with_overrides(row, req.overrides)
