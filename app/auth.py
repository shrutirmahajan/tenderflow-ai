"""Email + password auth with HttpOnly session cookies. Stdlib crypto only (scrypt)."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time
from typing import Optional

from . import db

COOKIE = "hs_session"
SESSION_DAYS = 14
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# --- password hashing -------------------------------------------------------
_N, _R, _P = 2 ** 14, 8, 1


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${h.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        calc = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc.hex(), h)
    except Exception:
        return False


# --- validation -------------------------------------------------------------
class AuthError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


def validate(email: str, password: str, name: Optional[str] = None) -> tuple[str, str]:
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 254:
        raise AuthError("Enter a valid email address.")
    if len(password or "") < 8:
        raise AuthError("Password must be at least 8 characters.")
    if len(password) > 256:
        raise AuthError("Password is too long.")
    if name is not None:
        name = " ".join(name.split())
        if len(name) < 2 or len(name) > 80:
            raise AuthError("Please enter your name.")
    return email, name or ""


# --- users & sessions -------------------------------------------------------
def register(email: str, password: str, name: str) -> dict:
    email, name = validate(email, password, name)
    if db.one("SELECT 1 FROM users WHERE email=?", (email,)):
        raise AuthError("An account with this email already exists. Try signing in.", 409)
    cur = db.execute("INSERT INTO users (email,name,pw_hash,created) VALUES (?,?,?,?)",
                     (email, name, hash_password(password), time.time()))
    return {"id": cur.lastrowid, "email": email, "name": name}


# Constant-ish time: always run one scrypt even for unknown emails.
_DUMMY = hash_password("not-a-real-password")


def login(email: str, password: str) -> dict:
    email = (email or "").strip().lower()
    row = db.one("SELECT * FROM users WHERE email=?", (email,))
    ok = verify_password(password or "", row["pw_hash"] if row else _DUMMY)
    if not row or not ok:
        raise AuthError("Incorrect email or password.", 401)
    return {"id": row["id"], "email": row["email"], "name": row["name"]}


def _th(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions (token_hash,user_id,expires) VALUES (?,?,?)",
               (_th(token), user_id, time.time() + SESSION_DAYS * 86400))
    db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
    return token


def user_for_token(token: Optional[str]) -> Optional[dict]:
    if not token:
        return None
    r = db.one("SELECT u.id,u.email,u.name FROM sessions s JOIN users u ON u.id=s.user_id "
               "WHERE s.token_hash=? AND s.expires>?", (_th(token), time.time()))
    return dict(r) if r else None


def end_session(token: Optional[str]) -> None:
    if token:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (_th(token),))
