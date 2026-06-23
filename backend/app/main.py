"""Sakhi FastAPI entrypoint."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import AUDIO_DIR
from app.db import init_db
from app.routers import admin, auth, officer, score, voice
from app.services.psychometric import for_language
from app.services import tts as tts_service

app = FastAPI(title="Sakhi", version="0.1.0",
              description="AI-powered alternative credit scoring for Bharat.")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup():
    init_db()
    try:
        from app import auth_db
        auth_db.init_auth_db()  # creates the users table if DATABASE_URL is set
    except Exception:
        pass  # DB unreachable at boot: auth endpoints will surface a clear error on use


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "sakhi", "version": "0.1.0"}


@app.get("/api/psychometric/questions")
def psychometric_questions(lang: str = "en"):
    return for_language(lang)


@app.get("/api/tts")
def tts(text: str = Query(..., min_length=1), lang: str = "en"):
    """Offline eSpeak TTS so Hindi is always spoken in Hindi, not the browser default voice."""
    if not tts_service.available():
        raise HTTPException(503, "No TTS engine available (need network for gTTS, or eSpeak NG installed).")
    try:
        audio, mime = tts_service.synthesize(text, lang)
    except Exception as e:
        raise HTTPException(500, f"TTS failed: {e}")
    return Response(content=audio, media_type=mime, headers={"Cache-Control": "public, max-age=86400"})


AUDIO_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/api/audio", StaticFiles(directory=str(AUDIO_DIR)), name="audio")

app.include_router(score.router, prefix="/api")
app.include_router(officer.router, prefix="/api")
app.include_router(voice.router, prefix="/api")
app.include_router(auth.router, prefix="/api/auth")
app.include_router(admin.router, prefix="/api/admin")
