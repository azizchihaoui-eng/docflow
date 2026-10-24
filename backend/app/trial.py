"""Per-user limits for test accounts (e.g. a login sent to a company that wants to try DocFlow).

An admin can give any user a maximum number of documents (uploads, re-runs and type changes –
everything that makes the AI process a document) and of questions. Empty = unlimited.
The counters are checked BEFORE the AI work starts, so a refused request costs nothing.
The monthly cost cap (usage.py) applies on top, for everyone.

DEMO_EMAIL / DEMO_PASSWORD (.env) can still create one shared demo login with the limits
DEMO_DOCUMENT_LIMIT / DEMO_QUESTION_LIMIT – it is just a user with limits set.
"""

import logging

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import hash_password
from .config import settings
from .models import TrialUsage, User

log = logging.getLogger("docflow.trial")

LABELS = {"documents": "Dokumenten", "questions": "Fragen"}


def limit_of(user: User, kind: str) -> int | None:
    return user.document_limit if kind == "documents" else user.question_limit


def is_limited(user: User) -> bool:
    """A test account: it has at least one limit. Its password is managed by an admin."""
    return user.document_limit is not None or user.question_limit is not None


def usage(db: Session, user: User) -> TrialUsage:
    row = db.get(TrialUsage, user.id)
    if row is None:
        row = TrialUsage(user_id=user.id, documents=0, questions=0)
        db.add(row)
        db.flush()
    return row


def consume(db: Session, user: User, kind: str, count: int = 1) -> None:
    """Count one AI action, or refuse with 403 when the user's limit is reached."""
    limit = limit_of(user, kind)
    if limit is None:
        return
    row = usage(db, user)
    used = getattr(row, kind)
    if used + count > limit:
        raise HTTPException(403, f"Limit erreicht: {used} von {limit} {LABELS[kind]} genutzt. "
                                 "Für mehr bitte beim Administrator melden.")
    setattr(row, kind, used + count)
    db.commit()


def status(db: Session, user: User) -> dict:
    if not is_limited(user):
        return {"active": False}
    row = usage(db, user)
    db.commit()
    return {"active": True,
            "documents_used": row.documents, "documents_limit": user.document_limit,
            "questions_used": row.questions, "questions_limit": user.question_limit}


def reset(db: Session, user: User) -> None:
    row = usage(db, user)
    row.documents = row.questions = 0
    db.commit()


def seed_demo_user(db: Session) -> None:
    """Create (or re-activate) the shared demo login from DEMO_EMAIL / DEMO_PASSWORD, if set."""
    if not (settings.demo_email and settings.demo_password):
        return
    if len(settings.demo_password) < 10:
        log.warning("DEMO_PASSWORD ist kürzer als 10 Zeichen – kein Demo-Zugang angelegt.")
        return
    email = settings.demo_email.lower().strip()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, name=settings.demo_name, role="reviewer")
        db.add(user)
    # The password always follows the environment, so it can be rotated by changing one variable
    user.password_hash = hash_password(settings.demo_password)
    user.role, user.active = "reviewer", True
    user.document_limit, user.question_limit = settings.demo_document_limit, settings.demo_question_limit
    db.commit()
