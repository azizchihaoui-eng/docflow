"""Login, sessions and roles.

- Passwords are stored as scrypt hashes (Python standard library): deliberately slow and
  memory-hard, so a stolen database does not reveal passwords.
- Server-side sessions: the cookie only holds a random token (HttpOnly, SameSite=Lax), the
  database only its SHA-256 hash. Logout deletes the session – unlike a JWT it is gone at once.
- Brute force: after 5 failed logins an email/IP pair is locked for 15 minutes.
- Roles: "admin" (users, configuration, deleting) and "reviewer" (Sachbearbeiter: upload,
  review, correct, approve, ask). The UI hides what a role may not do; the API enforces it.
"""

import base64
import hashlib
import hmac
import logging
import secrets
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import User, UserSession

log = logging.getLogger("docflow.auth")

COOKIE = settings.session_cookie
ROLES = ("admin", "reviewer")
# Reachable without login. (FastAPI's /docs page is separate – it can be switched off via API_DOCS.)
PUBLIC_PATHS = {"/health", "/auth/login"}

# scrypt cost parameters: ~16 MB memory and a few ms per hash
_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)
    return f"scrypt${_N}${_R}${_P}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        candidate = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, base64.b64decode(digest))  # constant time


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.add(UserSession(token_hash=_token_hash(token), user_id=user.id, created_at=now,
                       expires_at=now + timedelta(hours=settings.session_hours)))
    user.last_login_at = now
    db.commit()
    return token


def delete_session(db: Session, token: str | None) -> None:
    if token:
        db.query(UserSession).filter(UserSession.token_hash == _token_hash(token)).delete()
        db.commit()


def delete_other_sessions(db: Session, user: User, keep_token: str | None) -> None:
    """After a password change every other device is logged out."""
    q = db.query(UserSession).filter(UserSession.user_id == user.id)
    if keep_token:
        q = q.filter(UserSession.token_hash != _token_hash(keep_token))
    q.delete()
    db.commit()


def user_from_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    s = db.scalar(select(UserSession).where(UserSession.token_hash == _token_hash(token)))
    if s is None:
        return None
    expires = s.expires_at if s.expires_at.tzinfo else s.expires_at.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        db.delete(s)
        db.commit()
        return None
    user = db.get(User, s.user_id)
    return user if user and user.active else None


# --- FastAPI dependencies ------------------------------------------------------------------

def require_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Applied to every route (see main.py). Public paths pass, everything else needs a session."""
    if request.url.path in PUBLIC_PATHS:
        return None
    user = user_from_token(db, request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(401, "Nicht angemeldet")
    request.state.user = user
    return user


def current_user(request: Request) -> User:
    return request.state.user


def require_admin(request: Request) -> User:
    user: User = request.state.user
    if user.role != "admin":
        raise HTTPException(403, "Nur für Administratoren")
    return user


# --- Brute-force protection ------------------------------------------------------------------

class LoginLimiter:
    """At most MAX_FAILURES failed logins per email+IP within WINDOW_S, then locked for WINDOW_S.
    In memory: fine for one server process; with several processes this would move to the DB/Redis."""

    MAX_FAILURES = 5
    WINDOW_S = 15 * 60

    def __init__(self) -> None:
        self._failures: dict[str, list[float]] = defaultdict(list)

    def _recent(self, key: str) -> list[float]:
        cutoff = time.monotonic() - self.WINDOW_S
        self._failures[key] = [t for t in self._failures[key] if t > cutoff]
        return self._failures[key]

    def locked(self, key: str) -> bool:
        return len(self._recent(key)) >= self.MAX_FAILURES

    def failed(self, key: str) -> None:
        self._recent(key).append(time.monotonic())

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


limiter = LoginLimiter()


def seed_admin(db: Session) -> None:
    """First start: create the admin from ADMIN_EMAIL / ADMIN_PASSWORD (.env) – no default password in code."""
    if db.scalar(select(func.count(User.id))):
        return
    # Without a user nobody can log in – say so loudly instead of failing silently
    if not (settings.admin_email and settings.admin_password):
        log.warning("Kein Benutzer vorhanden: ADMIN_EMAIL und ADMIN_PASSWORD in .env setzen und neu starten.")
        return
    if len(settings.admin_password) < 10:
        log.warning("ADMIN_PASSWORD ist kürzer als 10 Zeichen – kein Admin angelegt.")
        return
    db.add(User(email=settings.admin_email.lower(), name=settings.admin_name, role="admin",
                password_hash=hash_password(settings.admin_password)))
    db.commit()
