"""Demo master data. Matches the sample documents in /samples."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .doctypes import BUILTIN_TYPES
from .models import DocType, Rule, Supplier

SUPPLIERS = [
    {"name": "Büro Schmidt GmbH", "vat_id": "DE123456789", "iban": "DE89370400440532013000"},
    {"name": "CloudHost Rhein-Main GmbH", "vat_id": "DE987654321", "iban": "DE02120300000000202051"},
    {"name": "Druckerei Weber KG", "vat_id": "DE111222333", "iban": "DE44500105175407324931"},
]


# Example rules per document type (the samples trigger them). Not seeded: an invoice
# due-date rule, because the sample invoices' due dates get closer every day and would start firing.
RULES = {
    "invoice": [
        {"name": "Hoher Betrag", "field": "gross_amount", "operator": "gt", "value": "5000"},
        {"name": "Mahnung erkannt", "field": "raw_text", "operator": "contains", "value": "Mahnung"},
    ],
    "contract": [
        {"name": "Lange Mindestlaufzeit", "field": "term_months", "operator": "gt", "value": "24"},
        {"name": "Automatische Verlängerung", "field": "auto_renewal", "operator": "eq", "value": "ja"},
    ],
    "tender": [
        {"name": "Angebotsfrist knapp", "field": "submission_deadline", "operator": "lt", "value": "14"},
    ],
}


def seed_suppliers(db: Session) -> None:
    if db.scalar(select(func.count(Supplier.id))):
        return
    db.add_all(Supplier(**s) for s in SUPPLIERS)
    db.commit()


def seed_doc_types(db: Session) -> None:
    """Built-in types are owned by the code: inserted or updated on every start,
    so improving a built-in schema is a normal code change. Custom types are untouched."""
    for t in BUILTIN_TYPES:
        row = db.get(DocType, t["key"]) or DocType(key=t["key"])
        row.name, row.description, row.builtin = t["name"], t["description"], True
        row.fields = [f.model_dump() for f in t["fields"]]
        db.add(row)
    db.commit()


def seed_rules(db: Session) -> None:
    # Per type, and only if that type has no rules yet – a rule the user deleted stays deleted
    # as long as the type still has others.
    for doc_type, rules in RULES.items():
        if db.scalar(select(func.count(Rule.id)).where(Rule.doc_type == doc_type)):
            continue
        db.add_all(Rule(doc_type=doc_type, **r) for r in rules)
    db.commit()
