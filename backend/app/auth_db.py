"""Users database (Supabase Postgres) via SQLAlchemy + psycopg3.

Lazy by design: the engine is built on first use, so the app still starts when DATABASE_URL is
not set yet (the auth endpoints then return a clear "not configured" error instead of crashing).
Kept separate from the SQLite applications DB so the existing demo data is untouched.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import DATABASE_URL

AuthBase = declarative_base()


class User(AuthBase):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)  # usernames are unique
    password_hash = Column(String(255), nullable=False)                      # bcrypt hash, never plaintext
    created_at = Column(DateTime, default=datetime.utcnow)


_engine = None
_Session = None


def _normalize(url: str) -> str:
    # SQLAlchemy needs an explicit driver; use psycopg3. Supabase requires SSL.
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    elif url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    if "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


def configured() -> bool:
    return bool(DATABASE_URL)


def get_engine():
    global _engine, _Session
    if _engine is None:
        if not DATABASE_URL:
            raise RuntimeError("DATABASE_URL not set")
        _engine = create_engine(_normalize(DATABASE_URL), pool_pre_ping=True)
        _Session = sessionmaker(bind=_engine, autoflush=False, autocommit=False)
    return _engine


def init_auth_db() -> bool:
    """Create the users table if needed. Returns False if no DB is configured."""
    if not configured():
        return False
    AuthBase.metadata.create_all(bind=get_engine())
    return True


def auth_session():
    get_engine()
    return _Session()
