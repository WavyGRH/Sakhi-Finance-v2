"""Password hashing (bcrypt) and login tokens (signed JWT)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import AUTH_SECRET, AUTH_TOKEN_HOURS


def hash_password(password: str) -> str:
    # bcrypt has a 72-byte input limit; encode then truncate the bytes.
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("utf-8"))
    except Exception:
        return False


def create_token(username: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=AUTH_TOKEN_HOURS)
    return jwt.encode({"sub": username, "exp": exp}, AUTH_SECRET, algorithm="HS256")


def decode_token(token: str) -> str | None:
    try:
        return jwt.decode(token, AUTH_SECRET, algorithms=["HS256"]).get("sub")
    except Exception:
        return None
