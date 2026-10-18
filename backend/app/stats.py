"""Read-only figures for the overview dashboard and the cost page.

Plain SQL aggregates over llm_calls / documents / events. The data volume of a small
company is tiny, so a few queries per page view are fine – no caching or warehouse needed.
"""

import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import DocStatus, Document, Event, LlmCall

# What the purposes are called in the UI
PURPOSE_LABELS = {
    "classify": "Typ erkennen",
    "extract": "Rechnung extrahieren",
    "extract_fields": "Felder extrahieren",
    "agent": "Prüf-Agent",
    "suggest_schema": "Schema-Assistent",
    "ask": "Frage zum Dokument",
    "ocr": "Texterkennung (Scan)",
}


def _days(n: int) -> list[date]:
    today = datetime.now(timezone.utc).date()
    return [today - timedelta(days=i) for i in range(n - 1, -1, -1)]


def _cost_columns():
    return (
        func.count(LlmCall.id),
        func.coalesce(func.sum(LlmCall.input_tokens), 0),
        func.coalesce(func.sum(LlmCall.output_tokens), 0),
        func.coalesce(func.sum(LlmCall.reasoning_tokens), 0),
        func.coalesce(func.sum(LlmCall.cost_usd), 0.0),
    )


def _row(calls, inp, out, reasoning, cost) -> dict:
    return {"calls": calls, "input_tokens": inp, "output_tokens": out, "reasoning_tokens": reasoning,
            "tokens": inp + out + reasoning, "cost_usd": round(cost, 6)}


def cost_summary(db: Session, days: int = 30) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    in_period = LlmCall.created_at >= since
    month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)

    total = _row(*db.execute(select(*_cost_columns()).where(in_period)).one())
    errors = db.scalar(select(func.count(LlmCall.id)).where(in_period, LlmCall.error.is_not(None)))
    avg_latency = db.scalar(select(func.avg(LlmCall.latency_ms)).where(in_period, LlmCall.error.is_(None))) or 0
    docs = db.scalar(select(func.count(func.distinct(LlmCall.document_id))).where(in_period)) or 0
    doc_cost = db.scalar(select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0))
                         .where(in_period, LlmCall.document_id.is_not(None)))

    day_col = func.date(LlmCall.created_at)
    per_day = {str(d): _row(*rest) for d, *rest in db.execute(
        select(day_col, *_cost_columns()).where(in_period).group_by(day_col)).all()}
    empty = _row(0, 0, 0, 0, 0.0)

    def grouped(col) -> list[dict]:
        rows = db.execute(select(col, *_cost_columns()).where(in_period).group_by(col)).all()
        return sorted(({"key": k, **_row(*rest)} for k, *rest in rows), key=lambda r: -r["cost_usd"])

    # Document type via the documents table; calls without a document come from the schema assistant
    type_col = func.coalesce(Document.doc_type, "ohne Dokument")
    by_type_rows = db.execute(
        select(type_col, *_cost_columns()).select_from(LlmCall)
        .outerjoin(Document, Document.id == LlmCall.document_id).where(in_period).group_by(type_col)
    ).all()

    top = db.execute(
        select(Document.id, Document.filename, Document.doc_type, Document.page_count, *_cost_columns())
        .join(LlmCall, LlmCall.document_id == Document.id).where(in_period, Document.eval_run_id.is_(None))
        .group_by(Document.id, Document.filename, Document.doc_type, Document.page_count)
        .order_by(func.sum(LlmCall.cost_usd).desc()).limit(10)
    ).all()

    return {
        "days": days,
        "currency": "USD",
        "prices": {"input_per_m": settings.llm_price_input_per_m, "output_per_m": settings.llm_price_output_per_m},
        "total": {**total, "errors": errors, "avg_latency_ms": round(avg_latency), "documents": docs,
                  "avg_cost_per_document": round(doc_cost / docs, 6) if docs else 0.0},
        "today_cost_usd": round(db.scalar(select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0))
                                          .where(LlmCall.created_at >= today_start)), 6),
        "month_cost_usd": round(db.scalar(select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0))
                                          .where(LlmCall.created_at >= month_start)), 6),
        "per_day": [{"day": str(d), **per_day.get(str(d), empty)} for d in _days(days)],
        "by_purpose": [{**r, "label": PURPOSE_LABELS.get(r["key"], r["key"])} for r in grouped(LlmCall.purpose)],
        "by_model": grouped(LlmCall.model),
        "by_doc_type": sorted(({"key": k, **_row(*rest)} for k, *rest in by_type_rows), key=lambda r: -r["cost_usd"]),
        "top_documents": [{"id": i, "filename": f, "doc_type": t, "page_count": p, **_row(*rest)}
                          for i, f, t, p, *rest in top],
    }


def recent_calls(db: Session, limit: int = 50, document_id: int | None = None) -> list[dict]:
    q = (select(LlmCall, Document.filename).outerjoin(Document, Document.id == LlmCall.document_id)
         .order_by(LlmCall.id.desc()).limit(limit))
    if document_id is not None:
        q = q.where(LlmCall.document_id == document_id)
    return [{
        "id": c.id, "created_at": c.created_at, "document_id": c.document_id, "filename": filename,
        "purpose": c.purpose, "purpose_label": PURPOSE_LABELS.get(c.purpose, c.purpose), "model": c.model,
        "input_tokens": c.input_tokens, "output_tokens": c.output_tokens, "reasoning_tokens": c.reasoning_tokens,
        "latency_ms": c.latency_ms, "cost_usd": c.cost_usd, "error": c.error,
    } for c, filename in db.execute(q).all()]


def document_cost(db: Session, document_id: int) -> dict:
    row = _row(*db.execute(select(*_cost_columns()).where(LlmCall.document_id == document_id)).one())
    row["latency_ms"] = db.scalar(select(func.coalesce(func.sum(LlmCall.latency_ms), 0))
                                  .where(LlmCall.document_id == document_id))
    return row


def _reason_key(reason: str) -> str:
    """Group similar review reasons: 'Mögliches Duplikat von Dokument #12.' -> '... #'."""
    head = reason.split(" (Wert:")[0].split(":")[0] if reason.startswith("Regel") else reason
    return re.sub(r"\d[\d.,]*", "#", head).strip().rstrip(".")[:90]


def overview(db: Session) -> dict:
    docs = db.scalars(select(Document).where(Document.eval_run_id.is_(None))).all()
    by_status = Counter(d.status for d in docs)
    by_type = Counter(d.doc_type or "unbekannt" for d in docs)
    done = [d for d in docs if d.status in (DocStatus.READY.value, DocStatus.NEEDS_REVIEW.value,
                                            DocStatus.APPROVED.value, DocStatus.FAILED.value)]
    # "Dunkelverarbeitung": processed without any finding – no human correction needed
    clean = [d for d in done if d.status != DocStatus.FAILED.value and not d.review_reasons]

    # Processing time: first event (upload) until the first finished check
    durations = []
    real = {d.id for d in docs}
    events = [e for e in db.execute(select(Event.document_id, Event.type, Event.created_at).order_by(Event.id)).all()
              if e[0] in real]
    first_seen: dict[int, datetime] = {}
    for doc_id, etype, at in events:
        first_seen.setdefault(doc_id, at)
        if etype == "checked" and doc_id in first_seen:
            durations.append((at - first_seen.pop(doc_id)).total_seconds())

    reasons = Counter(_reason_key(r) for d in docs for r in (d.review_reasons or []))
    per_day = Counter(d.created_at.date() for d in docs)
    costs = cost_summary(db, days=30)
    return {
        "documents": len(docs),
        "by_status": dict(by_status),
        "by_type": [{"key": k, "count": n} for k, n in by_type.most_common()],
        "open_reviews": by_status.get(DocStatus.NEEDS_REVIEW.value, 0) + by_status.get(DocStatus.FAILED.value, 0),
        "straight_through_rate": round(len(clean) / len(done), 3) if done else None,
        "median_processing_s": round(median(durations), 1) if durations else None,
        "pages_processed": sum(d.pages_read or 0 for d in docs),
        "per_day": [{"day": str(d), "count": per_day.get(d, 0)} for d in _days(14)],
        "top_reasons": [{"reason": r, "count": n} for r, n in reasons.most_common(6)],
        "month_cost_usd": costs["month_cost_usd"],
        "avg_cost_per_document": costs["total"]["avg_cost_per_document"],
    }
