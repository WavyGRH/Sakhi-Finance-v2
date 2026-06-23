"""Auth endpoints: register + login (username unique, bcrypt-hashed password) + token check."""
from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, constr
from sqlalchemy.exc import IntegrityError

from app import auth_db
from app.services.auth import create_token, decode_token, hash_password, verify_password

router = APIRouter()


class Creds(BaseModel):
    username: constr(strip_whitespace=True, min_length=3, max_length=64)
    password: constr(min_length=6, max_length=128)


def _require_db():
    if not auth_db.configured():
        raise HTTPException(503, "User database not configured. Set DATABASE_URL in backend/.env.")


@router.post("/register")
def register(c: Creds):
    _require_db()
    auth_db.init_auth_db()
    s = auth_db.auth_session()
    try:
        if s.query(auth_db.User).filter(auth_db.User.username == c.username).first():
            raise HTTPException(409, "Username already taken.")
        s.add(auth_db.User(username=c.username, password_hash=hash_password(c.password)))
        s.commit()
        return {"token": create_token(c.username), "username": c.username}
    except IntegrityError:
        s.rollback()
        raise HTTPException(409, "Username already taken.")
    finally:
        s.close()


@router.post("/login")
def login(c: Creds):
    _require_db()
    auth_db.init_auth_db()
    s = auth_db.auth_session()
    try:
        u = s.query(auth_db.User).filter(auth_db.User.username == c.username).first()
        if not u or not verify_password(c.password, u.password_hash):
            raise HTTPException(401, "Invalid username or password.")
        return {"token": create_token(c.username), "username": c.username}
    finally:
        s.close()


@router.get("/me")
def me(authorization: str = Header(default="")):
    token = authorization[7:] if authorization.lower().startswith("bearer ") else authorization
    username = decode_token(token)
    if not username:
        raise HTTPException(401, "Invalid or expired token.")
    return {"username": username}
