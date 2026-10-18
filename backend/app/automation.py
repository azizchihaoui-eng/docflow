"""What happens after a human approves a document.

1. The data is appended to a CSV export per document type (invoices: for import into
   accounting software).
2. If WEBHOOK_URL is set, the data is POSTed there (e.g. n8n, Zapier,
   Power Automate or an ERP endpoint).
"""

import csv
import os
import time

import httpx
from sqlalchemy.orm import Session

from .config import settings
from .doctypes import INVOICE
from .events import log_event
from .models import Document, DocType

CSV_FILENAME = "approved_invoices.csv"
CSV_FIELDS = [
    "document_id", "supplier_name", "supplier_vat_id", "supplier_iban", "invoice_number",
    "invoice_date", "due_date", "currency", "net_amount", "vat_rate", "vat_amount", "gross_amount",
]


def export_filename(doc_type: str | None) -> str:
    """Invoices keep the accounting file name; every other type gets its own CSV."""
    return CSV_FILENAME if doc_type in (None, INVOICE) else f"approved_{doc_type}.csv"


def build_payload(db: Session, doc: Document) -> tuple[list[str], dict]:
    """(CSV columns, row) – invoice columns are fixed, other types follow their schema."""
    ex = doc.extracted or {}
    if doc.doc_type in (None, INVOICE):
        columns = CSV_FIELDS
    else:
        t = db.get(DocType, doc.doc_type)
        columns = ["document_id"] + [f["key"] for f in (t.fields if t else [])]
    row = {"document_id": doc.id}
    for k in columns[1:]:
        v = ex.get(k)
        row[k] = " | ".join(v) if isinstance(v, list) else v  # lists in one CSV cell
    return columns, row


def _append_csv(path: str, columns: list[str], row: dict) -> None:
    header = ";".join(columns)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            existing = f.readline().strip()
        if existing != header:
            # The type's schema changed: keep the old file, start a new one with the new columns.
            os.replace(path, path.replace(".csv", f".{int(time.time())}.old.csv"))
    new_file = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, delimiter=";")
        if new_file:
            w.writeheader()
        w.writerow(row)


def run_approval_automation(db: Session, doc: Document) -> None:
    columns, payload = build_payload(db, doc)

    os.makedirs(settings.export_dir, exist_ok=True)
    filename = export_filename(doc.doc_type)
    _append_csv(os.path.join(settings.export_dir, filename), columns, payload)
    log_event(db, doc, "exported", f"In CSV-Export geschrieben ({filename})")

    if settings.webhook_url:
        try:
            body = {"event": "document.approved", "doc_type": doc.doc_type or INVOICE, "data": payload}
            r = httpx.post(settings.webhook_url, json=body, timeout=10)
            r.raise_for_status()
            log_event(db, doc, "webhook_sent", f"Webhook gesendet ({r.status_code})")
        except httpx.HTTPError as e:
            # The approval stays valid; the failed delivery is visible in the log.
            log_event(db, doc, "webhook_failed", f"Webhook fehlgeschlagen: {e}")
