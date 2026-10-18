"""Cross-document checks: does an invoice fit the contract it refers to?

A single document can look perfect and still be wrong in context: the maintenance invoice
says 495 € while the contract says 450 €/month. Here invoices are linked to contracts that
DocFlow already knows – only via an explicit contract number in the invoice text, never by
supplier name alone (a supplier can have several unrelated contracts and invoices).
Like the guardrails, the comparison itself is plain code.
"""

from datetime import date
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import DocStatus, Document
from .schemas import InvoiceData

CONTRACT = "contract"
USABLE = (DocStatus.READY.value, DocStatus.NEEDS_REVIEW.value, DocStatus.APPROVED.value)


def _norm(s: str | None) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def _same_world(doc: Document):
    # Real documents only see real documents; an evaluation run only sees its own
    return Document.eval_run_id == doc.eval_run_id if doc.eval_run_id is not None else Document.eval_run_id.is_(None)


def contracts_with(db: Session, doc: Document, supplier_name: str | None) -> list[Document]:
    """Processed contracts whose counterparty (or one of the parties) is this supplier."""
    name = _norm(supplier_name)
    if not name:
        return []
    found = []
    for c in db.scalars(select(Document).where(Document.doc_type == CONTRACT, Document.status.in_(USABLE),
                                               Document.id != doc.id, _same_world(doc))).all():
        ex = c.extracted or {}
        names = [ex.get("counterparty")] + list(ex.get("parties") or [])
        if any(n and SequenceMatcher(None, name, _norm(n)).ratio() >= 0.8 for n in names):
            found.append(c)
    return found


def referenced_contract(db: Session, doc: Document, supplier_name: str | None) -> Document | None:
    """The supplier's contract whose number appears in the invoice text, if any."""
    text = _norm(doc.raw_text)
    for c in contracts_with(db, doc, supplier_name):
        number = _norm((c.extracted or {}).get("contract_number"))
        if len(number) >= 4 and number in text:
            return c
    return None


def summary(c: Document) -> dict:
    ex = c.extracted or {}
    return {"document_id": c.id, "filename": c.filename, "contract_number": ex.get("contract_number"),
            "monthly_fee": ex.get("monthly_fee"), "start_date": ex.get("start_date"), "end_date": ex.get("end_date"),
            "auto_renewal": ex.get("auto_renewal")}


def _eur(v: float) -> str:
    return f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def contract_checks(db: Session, doc: Document, data: InvoiceData) -> list[str]:
    """Compare an invoice with the contract it refers to. Returns review reasons (German)."""
    c = referenced_contract(db, doc, data.supplier_name)
    if c is None:
        return []
    ex = c.extracted or {}
    number = ex.get("contract_number")
    reasons = []

    fee = ex.get("monthly_fee")
    if fee and data.net_amount is not None:
        # One invoice may cover several months: 1–12 × the monthly fee is fine
        if not any(abs(data.net_amount - k * fee) <= 0.01 for k in range(1, 13)):
            reasons.append(f"Betrag passt nicht zum Vertrag {number}: Rechnung {_eur(data.net_amount)} netto, "
                           f"vereinbart {_eur(fee)} pro Monat.")

    try:
        invoice_day = date.fromisoformat(data.invoice_date or "")
    except ValueError:
        invoice_day = None
    if invoice_day:
        start = ex.get("start_date")
        end = ex.get("end_date")
        if start and invoice_day < date.fromisoformat(start):
            reasons.append(f"Rechnung vom {invoice_day:%d.%m.%Y} liegt vor Beginn von Vertrag {number} ({start}).")
        if end and not ex.get("auto_renewal") and invoice_day > date.fromisoformat(end):
            reasons.append(f"Vertrag {number} ist seit {end} beendet (keine automatische Verlängerung).")
    return reasons


def related_documents(db: Session, doc: Document) -> list[dict]:
    """For the review page: invoice -> its contract, contract -> invoices referring to it."""
    ex = doc.extracted or {}
    if doc.doc_type == "invoice":
        c = referenced_contract(db, doc, ex.get("supplier_name"))
        return [{"relation": "Vertrag", **summary(c)}] if c else []
    if doc.doc_type == CONTRACT and _norm(ex.get("contract_number")):
        number = _norm(ex.get("contract_number"))
        invoices = db.scalars(select(Document).where(Document.doc_type == "invoice", Document.id != doc.id,
                                                     _same_world(doc))).all()
        return [{"relation": "Rechnung", "document_id": i.id, "filename": i.filename,
                 "invoice_number": (i.extracted or {}).get("invoice_number"),
                 "gross_amount": (i.extracted or {}).get("gross_amount"), "status": i.status}
                for i in invoices if number in _norm(i.raw_text)]
    return []
