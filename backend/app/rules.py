"""User-defined check rules ("Prüfregeln").

The built-in guardrails cover what every company needs (amounts, IBAN, duplicates).
Rules let each client add its own checks in the UI, e.g. "gross > 5000 € needs
a second look", "contract term > 24 months" or "text contains 'Mahnung'". Like the
guardrails they run in plain code after the AI, so the result is deterministic and explainable.

A rule belongs to one document type (its fields come from that type's schema) or to
all types (then only the document text can be checked).
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .doctypes import INVOICE
from .events import log_event
from .models import Document, DocType, Rule

# Invoice fields: key -> (German label, kind). Kinds: "number", "text", "boolean".
FIELDS: dict[str, tuple[str, str]] = {
    "gross_amount": ("Bruttobetrag", "number"),
    "net_amount": ("Nettobetrag", "number"),
    "vat_rate": ("USt-Satz %", "number"),
    "confidence": ("KI-Sicherheit (0–1)", "number"),
    "days_until_due": ("Tage bis Fälligkeit", "number"),
    "supplier_name": ("Lieferant", "text"),
    "invoice_number": ("Rechnungsnummer", "text"),
    "supplier_iban": ("IBAN", "text"),
    "document_type": ("Dokumenttyp", "text"),
    "raw_text": ("Dokumenttext", "text"),
}
UNIVERSAL = {"raw_text": ("Dokumenttext", "text")}

# key -> (symbol shown in the UI, kinds it applies to)
OPERATORS: dict[str, tuple[str, set[str]]] = {
    "gt": (">", {"number"}),
    "lt": ("<", {"number"}),
    "eq": ("=", {"number", "text", "boolean"}),
    "contains": ("enthält", {"text"}),
    "not_contains": ("enthält nicht", {"text"}),
}
YES, NO = {"ja", "true", "yes"}, {"nein", "false", "no"}


def fields_for(db: Session, doc_type: str | None) -> dict[str, tuple[str, str]]:
    """The fields a rule for this document type can check."""
    if doc_type is None:
        return UNIVERSAL
    if doc_type == INVOICE:
        return FIELDS
    t = db.get(DocType, doc_type)
    if t is None:
        return UNIVERSAL
    out = {}
    for f in t.fields:
        if f["type"] == "date":
            # Dates are compared as "days from today", e.g. deadline in < 14 days.
            out[f["key"]] = (f"{f['label']} (Tage bis)", "number")
        elif f["type"] in ("number", "boolean"):
            out[f["key"]] = (f["label"], f["type"])
        else:  # text and list
            out[f["key"]] = (f["label"], "text")
    out["confidence"] = ("KI-Sicherheit (0–1)", "number")
    return out | UNIVERSAL


def validate_rule(db: Session, doc_type: str | None, field: str, operator: str, value: str) -> str | None:
    """Return a German error message, or None if the rule makes sense."""
    if doc_type is not None and doc_type != INVOICE and db.get(DocType, doc_type) is None:
        return f"Unbekannter Dokumenttyp '{doc_type}'"
    fields = fields_for(db, doc_type)
    if field not in fields:
        return f"Unbekanntes Feld '{field}' für diesen Dokumenttyp"
    kind = fields[field][1]
    if operator not in OPERATORS or kind not in OPERATORS[operator][1]:
        return f"Operator '{operator}' passt nicht zum Feld '{field}'"
    if kind == "number":
        try:
            parse_number(value)
        except ValueError:
            return f"'{value}' ist keine Zahl"
    if kind == "boolean" and value.strip().lower() not in YES | NO:
        return "Wert muss 'ja' oder 'nein' sein"
    return None


def parse_number(value: str) -> float:
    """Accepts German input like '5.000,50' as well as '5000.50'."""
    v = value.strip().replace(" ", "")
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    return float(v)


def _days_until(iso: str | None, today: date) -> int | None:
    try:
        return (date.fromisoformat(iso or "") - today).days
    except ValueError:
        return None


def field_value(db: Session, doc: Document, field: str, today: date) -> float | str | bool | None:
    if field == "raw_text":
        return doc.raw_text
    ex = doc.extracted or {}
    if doc.doc_type == INVOICE:
        return _days_until(ex.get("due_date"), today) if field == "days_until_due" else ex.get(field)
    t = db.get(DocType, doc.doc_type) if doc.doc_type else None
    ftype = next((f["type"] for f in (t.fields if t else []) if f["key"] == field), None)
    v = ex.get(field)
    if ftype == "date":
        return _days_until(v, today)
    if isinstance(v, list):
        return "; ".join(v) or None
    return v


def matches(rule: Rule, kind: str, actual: float | str | bool | None) -> bool:
    # Unknown values never match – missing data is the job of the required-field checks.
    if actual is None:
        return False
    if kind == "number":
        a, v = float(actual), parse_number(rule.value)
        return {"gt": a > v, "lt": a < v, "eq": abs(a - v) < 0.005}[rule.operator]
    if kind == "boolean":
        return bool(actual) == (rule.value.strip().lower() in YES)
    a, v = str(actual).casefold(), rule.value.strip().casefold()
    return {"eq": a.strip() == v, "contains": v in a, "not_contains": v not in a}[rule.operator]


def evaluate_rules(db: Session, doc: Document, today: date | None = None) -> list[str]:
    """Return one review reason per matching enabled rule and log each hit."""
    today = today or date.today()
    fields = fields_for(db, doc.doc_type)
    rules = db.scalars(
        select(Rule).where(Rule.enabled.is_(True), (Rule.doc_type.is_(None)) | (Rule.doc_type == doc.doc_type))
        .order_by(Rule.id)
    ).all()
    reasons = []
    for rule in rules:
        if rule.field not in fields:  # e.g. the type's schema was edited and the field is gone
            continue
        label, kind = fields[rule.field]
        actual = field_value(db, doc, rule.field, today)
        if not matches(rule, kind, actual):
            continue
        reason = f"Regel „{rule.name}“: {label} {OPERATORS[rule.operator][0]} {rule.value}"
        if rule.field != "raw_text":  # the full text would be noise in the reason
            reason += f" (Wert: {'ja' if actual is True else 'nein' if actual is False else actual})"
        reasons.append(reason)
        log_event(db, doc, "rule", reason, {"rule_id": rule.id, "field": rule.field,
                                            "operator": rule.operator, "value": rule.value})
    return reasons
