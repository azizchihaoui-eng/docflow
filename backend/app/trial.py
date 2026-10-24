"""Public demo login with a hard limit.

When DEMO_EMAIL and DEMO_PASSWORD are set, a shared reviewer account is created on start.
That account may let the AI process at most DEMO_DOCUMENT_LIMIT documents (uploads,
re-runs and type changes) and ask DEMO_QUESTION_LIMIT questions. Every other user is
unlimited. The monthly cost cap (usage.py) still applies on top, for everyone.
"""

import logging

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import hash_password
from .config import settings
from .models import TrialUsage, User

log = logging.getLogger("docflow.trial")

LIMITS = {"documents": lambda: settings.demo_document_limit, "questions": lambda: settings.demo_question_limit}
LABELS = {"documents": "Dokumente", "questions": "Fragen"}


def is_demo(user: User) -> bool:
    return bool(settings.demo_email) and user.email == settings.demo_email.lower().strip()


def _usage(db: Session, user: User) -> TrialUsage:
    row = db.get(TrialUsage, user.id)
    if row is None:
        row = TrialUsage(user_id=user.id, documents=0, questions=0)
        db.add(row)
        db.flush()
    return row


def consume(db: Session, user: User, kind: str, count: int = 1) -> None:
    """Count one AI action for the demo user, or refuse with 403 when the limit is reached.
    Called BEFORE the work starts, so a refused request costs nothing."""
    if not is_demo(user):
        return
    row = _usage(db, user)
    used, limit = getattr(row, kind), LIMITS[kind]()
    if used + count > limit:
        raise HTTPException(403, f"Demo-Limit erreicht: {used} von {limit} {LABELS[kind]} genutzt. "
                                 "Für mehr Zugang bitte melden.")
    setattr(row, kind, used + count)
    db.commit()


def status(db: Session, user: User) -> dict:
    if not is_demo(user):
        return {"active": False}
    row = _usage(db, user)
    db.commit()
    return {"active": True,
            "documents_used": row.documents, "documents_limit": settings.demo_document_limit,
            "questions_used": row.questions, "questions_limit": settings.demo_question_limit}


def seed_demo_user(db: Session) -> None:
    """Create (or re-activate) the demo reviewer from DEMO_EMAIL / DEMO_PASSWORD."""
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
    db.commit()
