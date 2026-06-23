"""Speech-to-text via Groq Whisper.

The browser records the applicant's voice and posts it here; the server transcribes it with
Groq's whisper-large-v3-turbo (good Hindi + English). This is what makes Sakhi usable by someone
who cannot read or type. Raises on failure so the caller surfaces a clear message (no hang).
"""
from __future__ import annotations

import os

from app import config as _config  # noqa: F401  (importing loads backend/.env so GROQ_API_KEY is set)

STT_MODEL = "whisper-large-v3-turbo"

_client = None


def available() -> bool:
    return bool(os.getenv("GROQ_API_KEY"))


def _groq():
    global _client
    if _client is None:
        import groq

        _client = groq.Groq()  # reads GROQ_API_KEY from the environment
    return _client


def transcribe(audio_bytes: bytes, filename: str, lang: str) -> str:
    """Transcribe audio bytes to text. lang is the app language ("hi" or "en")."""
    if not available():
        raise RuntimeError("Speech-to-text needs GROQ_API_KEY in backend/.env.")
    language = "hi" if lang == "hi" else "en"
    resp = _groq().audio.transcriptions.create(
        file=(filename or "audio.webm", audio_bytes),
        model=STT_MODEL,
        language=language,
        response_format="text",
    )
    return resp if isinstance(resp, str) else getattr(resp, "text", str(resp))
