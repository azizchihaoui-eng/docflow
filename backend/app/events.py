from sqlalchemy.orm import Session

from .models import Document, Event


def log_event(db: Session, doc: Document, type_: str, message: str, data: dict | None = None,
              actor: str | None = None) -> None:
    """Append one entry to the document's audit log. actor: who did it (None = system/AI)."""
    db.add(Event(document_id=doc.id, type=type_, message=message, data=data, actor=actor))
    db.commit()
