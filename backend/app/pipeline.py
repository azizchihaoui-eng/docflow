"""Background processing: PDF -> text -> document type -> LLM extraction -> checks.

Jobs run in a small thread pool, so uploads return immediately and at most
MAX_WORKERS documents are processed at the same time (protects the LLM rate
limit). Status changes are stored in Postgres, the frontend polls them.
"""

import logging
import time
from concurrent.futures import ThreadPoolExecutor

from openai import APIConnectionError, InternalServerError, RateLimitError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .agent import run_agent
from .db import SessionLocal
from .doctypes import INVOICE, OTHER, FieldDef
from .events import log_event
from .llm import get_llm
from .models import Document, DocStatus, DocType
from .config import settings
from .storage import ensure_file
from .files import extract, kind_of
from .pdf import DocText, render_pages
from .rules import evaluate_rules
from .schemas import InvoiceData
from .usage import current_document

log = logging.getLogger("docflow.pipeline")

MAX_WORKERS = 2
OCR_BATCH = 4  # scanned pages per vision request
# Provider overloaded / stalled even after the SDK's retries (APITimeoutError is an APIConnectionError):
# such a document is re-run once after a pause before it is marked "failed".
TRANSIENT_ERRORS = (APIConnectionError, InternalServerError, RateLimitError)
DOCUMENT_RETRY_PAUSE_S = 20
# What a "page" is per format (see files.py)
UNITS = {"pdf": "Seiten", "xlsx": "Tabellenblättern", "docx": "Abschnitten"}
_executor = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="docflow-worker")


def enqueue(doc_id: int, only_check: bool = False) -> None:
    _executor.submit(_safe_process, doc_id, only_check)


def _safe_process(doc_id: int, only_check: bool) -> None:
    try:
        process_document(doc_id, only_check)
    except Exception:  # never let a worker thread die silently
        log.exception("Processing document %s crashed", doc_id)


def process_document(doc_id: int, only_check: bool = False, retry: bool = True) -> None:
    """only_check=True skips PDF, type detection and extraction and re-runs the
    checks on the current (possibly human-corrected) data."""
    retry_now = False
    db = SessionLocal()
    token = current_document.set(doc_id)  # LLM calls in this worker are booked on this document
    try:
        doc = db.get(Document, doc_id)
        if doc is None:
            return
        doc.status = DocStatus.PROCESSING.value
        doc.error = None
        db.commit()

        try:
            if not (only_check and doc.extracted):
                kind = kind_of(doc.filename) or "pdf"
                content = extract(ensure_file(doc.file_path), kind, settings.max_document_chars)
                if kind == "pdf":  # only PDFs can be scans
                    _ocr_scanned_pages(db, doc, content)
                text = content.text
                doc.raw_text, doc.page_count, doc.pages_read = text, content.page_count, content.pages_read
                db.commit()
                if not text:
                    raise ValueError("Kein Text gefunden – leere Datei, oder auch die Texterkennung (OCR) hat nichts gelesen.")
                chars = f"{len(text):,}".replace(",", ".")
                log_event(db, doc, "text_extracted",
                          f"{content.pages_read} von {content.page_count} {UNITS[kind]} gelesen, {chars} Zeichen",
                          {"kind": kind, "page_count": content.page_count, "pages_read": content.pages_read,
                           "chars": len(text)})
                _determine_type(db, doc, text)
                _extract(db, doc, text)

            if doc.doc_type == INVOICE:
                # Invoices get the full treatment: an agent with tools + guardrails (agent.py)
                flags, summary = run_agent(db, doc, InvoiceData.model_validate(doc.extracted))
            else:
                flags, summary = _generic_checks(db, doc)
            flags = _document_flags(db, doc) + flags
            flags += evaluate_rules(db, doc)  # the client's own rules, after the built-in checks
            doc.review_reasons = flags
            doc.agent_summary = summary
            doc.status = DocStatus.NEEDS_REVIEW.value if flags else DocStatus.READY.value
            db.commit()
            log_event(db, doc, "checked", summary, {"flags": flags})

        except Exception as e:
            db.rollback()
            if retry and isinstance(e, TRANSIENT_ERRORS):
                retry_now = True
                log_event(db, doc, "retry", "KI-Dienst gerade überlastet – automatischer neuer Versuch.",
                          {"error": f"{type(e).__name__}: {e}"})
            else:
                error = str(e)
                if isinstance(e, TRANSIENT_ERRORS):
                    error = "KI-Dienst gerade überlastet – bitte in ein paar Minuten „Neu verarbeiten“ klicken."
                doc.status = DocStatus.FAILED.value
                doc.error = error
                db.commit()
                log_event(db, doc, "failed", error, {"error": f"{type(e).__name__}: {e}"})
    finally:
        current_document.reset(token)
        db.close()
    if retry_now:
        time.sleep(DOCUMENT_RETRY_PAUSE_S)  # give the provider a moment instead of hitting it again at once
        process_document(doc_id, only_check, retry=False)


def _ocr_scanned_pages(db: Session, doc: Document, pdf: DocText) -> None:
    """Scans have no text layer. Their pages are rendered as images and read by the vision
    model, in small batches (request size), at most OCR_MAX_PAGES pages (cost)."""
    pages = pdf.scanned_pages
    if not pages or not settings.ocr_enabled:
        return
    todo = pages[: settings.ocr_max_pages]
    for i in range(0, len(todo), OCR_BATCH):
        batch = todo[i: i + OCR_BATCH]
        texts = get_llm().ocr(render_pages(ensure_file(doc.file_path), batch))
        for n in batch:
            pdf.pages[n - 1] = texts.get(n, "")
    skipped = len(pages) - len(todo)
    log_event(db, doc, "ocr",
              f"{len(todo)} gescannte Seite(n) per KI-Texterkennung gelesen"
              + (f", {skipped} übersprungen (Limit)" if skipped else ""),
              {"pages": todo, "skipped": skipped})


def _determine_type(db: Session, doc: Document, text: str) -> None:
    """Use the type the user picked at upload, otherwise let the AI classify."""
    types = db.scalars(select(DocType).order_by(DocType.builtin.desc(), DocType.name)).all()
    picked = next((t for t in types if t.key == doc.requested_type), None)
    if picked:
        doc.doc_type, doc.type_confidence = picked.key, None
        db.commit()
        log_event(db, doc, "type_selected", f"Dokumenttyp vorgegeben: {picked.name}")
        return
    candidates = [(t.key, t.description) for t in types if t.key != OTHER]
    result = get_llm().classify(text, candidates)
    doc.doc_type, doc.type_confidence = result.doc_type, result.confidence
    db.commit()
    name = next((t.name for t in types if t.key == result.doc_type), result.doc_type)
    log_event(db, doc, "classified", f"Als „{name}“ erkannt ({result.confidence:.0%})",
              {"doc_type": result.doc_type, "confidence": result.confidence, "reason": result.reason})


def _extract(db: Session, doc: Document, text: str) -> None:
    if doc.doc_type == INVOICE:
        data = get_llm().extract(text).model_dump()
    else:
        t = _get_type(db, doc)
        data = get_llm().extract_fields(text, t.name, [FieldDef(**f) for f in t.fields])
    doc.extracted = data
    db.commit()
    log_event(db, doc, "llm_extracted", "Daten mit KI extrahiert", {"confidence": data.get("confidence")})


def _generic_checks(db: Session, doc: Document) -> tuple[list[str], str]:
    """Deterministic checks for all non-invoice types: required fields and confidence."""
    t = _get_type(db, doc)
    ex = doc.extracted or {}
    flags = []

    def flag(reason: str) -> None:
        flags.append(reason)
        log_event(db, doc, "guardrail", reason)

    if t.key == OTHER:
        flag("Dokumenttyp nicht erkannt – bitte prüfen oder einen Typ wählen.")
    for f in t.fields:
        if f["required"] and ex.get(f["key"]) in (None, "", []):
            flag(f"Pflichtfeld „{f['label']}“ fehlt.")
    if (ex.get("confidence") or 0) < 0.7:
        flag(f"Niedrige Extraktions-Sicherheit ({ex.get('confidence') or 0:.2f}).")

    filled = sum(1 for f in t.fields if ex.get(f["key"]) not in (None, "", []))
    summary = f"{t.name}: {filled} von {len(t.fields)} Feldern erkannt."
    if ex.get("summary"):
        summary += " " + ex["summary"]
    return flags, summary


def _document_flags(db: Session, doc: Document) -> list[str]:
    """Problems with the document itself, independent of its content."""
    reasons = []
    # Never lose pages silently: whatever was cut off has not been checked.
    if doc.page_count and doc.pages_read is not None and doc.pages_read < doc.page_count:
        reasons.append(f"Dokument sehr lang: nur Seiten 1–{doc.pages_read} von {doc.page_count} ausgewertet.")
    # An uncertain classification is itself a reason for a human to look.
    if doc.type_confidence is not None and doc.type_confidence < 0.7:
        reasons.append(f"Dokumenttyp unsicher erkannt ({doc.type_confidence:.0%}) – bitte Typ prüfen.")
    for r in reasons:
        log_event(db, doc, "guardrail", r)
    return reasons


def _get_type(db: Session, doc: Document) -> DocType:
    t = db.get(DocType, doc.doc_type) if doc.doc_type else None
    if t is None:
        raise ValueError(f"Dokumenttyp '{doc.doc_type}' existiert nicht (mehr).")
    return t


def requeue_unfinished() -> int:
    """After a restart, pick up documents that were still waiting or running."""
    db = SessionLocal()
    try:
        ids = db.scalars(
            select(Document.id).where(Document.status.in_([DocStatus.UPLOADED.value, DocStatus.PROCESSING.value]))
        ).all()
    finally:
        db.close()
    for i in ids:
        enqueue(i)
    return len(ids)
