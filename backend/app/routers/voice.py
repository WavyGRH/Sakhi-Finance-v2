"""Voice endpoints for the 'Talk to Sakhi' flow: speech-to-text + spoken-answer classification."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from app.services import stt as stt_svc
from app.services.voice_flow import classify_answer

router = APIRouter()


@router.post("/stt")
async def stt(file: UploadFile = File(...), lang: str = Form("en")):
    if not stt_svc.available():
        raise HTTPException(503, "Speech-to-text needs GROQ_API_KEY in backend/.env.")
    data = await file.read()
    if not data:
        raise HTTPException(400, "Empty audio.")
    try:
        text = stt_svc.transcribe(data, file.filename or "audio.webm", lang)
    except Exception as e:
        raise HTTPException(502, f"Transcription failed: {e}")
    return {"text": (text or "").strip()}


class ClassifyRequest(BaseModel):
    prompt: str
    options: dict
    said: str
    lang: str = "en"


@router.post("/voice/classify")
def voice_classify(req: ClassifyRequest):
    return {"key": classify_answer(req.prompt, req.options, req.said, req.lang)}
