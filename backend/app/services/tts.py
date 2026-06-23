"""Text-to-speech for Sakhi.

Primary engine: gTTS (Google Translate TTS), free and key-less, with natural Hindi and English
voices, needs network. Fallback: eSpeak NG, fully offline but robotic. Returns (audio_bytes,
mime_type) so the endpoint can serve mp3 (gTTS) or wav (eSpeak). This keeps speech high quality
when online and still working offline.
"""
from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from pathlib import Path

from app import config as _config  # noqa: F401  (importing loads backend/.env)

# Windows winget installs eSpeak here and may not be on PATH for the server process.
_DEFAULT_WIN = r"C:\Program Files\eSpeak NG\espeak-ng.exe"


def _espeak_bin() -> str | None:
    return (
        shutil.which("espeak-ng")
        or shutil.which("espeak")
        or (_DEFAULT_WIN if Path(_DEFAULT_WIN).exists() else None)
    )


def available() -> bool:
    if _espeak_bin():
        return True
    try:
        import gtts  # noqa: F401
        return True
    except Exception:
        return False


def _gtts(text: str, lang: str) -> bytes:
    from gtts import gTTS

    buf = io.BytesIO()
    # tld co.in gives the Indian-accent English/Hindi voices.
    gTTS(text=text, lang=("hi" if lang == "hi" else "en"), tld="co.in").write_to_fp(buf)
    data = buf.getvalue()
    if not data:
        raise RuntimeError("gTTS returned no audio")
    return data


def _espeak(text: str, lang: str) -> bytes:
    espeak = _espeak_bin()
    if not espeak:
        raise RuntimeError("eSpeak NG not installed")
    voice = "hi" if lang == "hi" else "en"
    # Pass the text via a UTF-8 file (-f), NOT argv: on Windows argv mangles Devanagari.
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as wf:
        out = Path(wf.name)
    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False, mode="w", encoding="utf-8") as tf:
        tf.write(text)
        txt = Path(tf.name)
    try:
        subprocess.run(
            [espeak, "-v", voice, "-s", "140", "-w", str(out), "-f", str(txt)],
            check=True, capture_output=True, timeout=20,
        )
        return out.read_bytes()
    finally:
        out.unlink(missing_ok=True)
        txt.unlink(missing_ok=True)


def synthesize(text: str, lang: str) -> tuple[bytes, str]:
    """Render text to (audio_bytes, mime). gTTS (natural) first, eSpeak (offline) as fallback."""
    text = (text or "").strip()[:1000]
    if not text:
        raise ValueError("empty text")
    try:
        return _gtts(text, lang), "audio/mpeg"
    except Exception:
        return _espeak(text, lang), "audio/wav"
