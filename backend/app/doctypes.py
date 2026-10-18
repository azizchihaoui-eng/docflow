"""Document types ("schemas"): which fields the AI extracts for which kind of document.

A schema is DATA, not code: a list of field definitions stored in the database.
Built-in types are seeded from BUILTIN_TYPES below; users can add their own in the UI.
Supporting a new customer use case is therefore configuration, not a code change.

The invoice is special: it keeps its hand-written InvoiceData schema and the checking
agent with tools (agent.py). All other types use the generic path in pipeline.py.
"""

import re
from typing import Literal

from pydantic import BaseModel, Field, create_model, field_validator

INVOICE = "invoice"
OTHER = "other"

FieldType = Literal["text", "number", "date", "boolean", "list"]
# Which field the document list shows in its generic columns (partner, reference, amount, date)
FieldRole = Literal["partner", "reference", "amount", "date"]


class FieldDef(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,49}$", description="snake_case, used as JSON key")
    label: str = Field(min_length=1, max_length=80)
    type: FieldType = "text"
    description: str = Field("", max_length=300, description="Tells the AI what to look for")
    required: bool = False
    role: FieldRole | None = None


class DocTypeIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=500, description="Used by the AI to recognise the type")
    fields: list[FieldDef] = Field(min_length=1, max_length=40)

    @field_validator("fields")
    @classmethod
    def unique_keys_and_roles(cls, fields: list[FieldDef]) -> list[FieldDef]:
        keys = [f.key for f in fields]
        if len(keys) != len(set(keys)):
            raise ValueError("Feldnamen (key) müssen eindeutig sein")
        if {"confidence", "sources"} & set(keys):
            raise ValueError("'confidence' und 'sources' sind reserviert")
        roles = [f.role for f in fields if f.role]
        if len(roles) != len(set(roles)):
            raise ValueError("Jede Listen-Rolle (Partner, Referenz, Betrag, Datum) darf nur einmal vorkommen")
        return fields


def slugify(name: str) -> str:
    """'Wartungsvertrag IT' -> 'wartungsvertrag_it' (used as the type key)."""
    s = name.lower().translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}))
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return (s or "typ")[:40]


def build_model(fields: list[FieldDef]) -> type[BaseModel]:
    """Turn field definitions into a Pydantic model at runtime, so AI output for custom
    types is validated exactly like invoices. Every field may be null ("never invent
    values"); missing *required* fields are flagged for review instead of rejected."""
    py_types = {"text": str, "number": float, "date": str, "boolean": bool, "list": list[str]}
    spec: dict = {}
    for f in fields:
        if f.type == "list":
            spec[f.key] = (list[str], Field(default_factory=list))
        else:
            spec[f.key] = (py_types[f.type] | None, None)
    spec["confidence"] = (float, Field(0.5, ge=0, le=1))
    # field key -> page number where the value was found (long documents: the reviewer jumps there)
    spec["sources"] = (dict[str, int], Field(default_factory=dict))
    model = create_model("ExtractedDocument", **spec)

    date_keys = [f.key for f in fields if f.type == "date"]
    if not date_keys:
        return model

    # Dates must be ISO, otherwise rules ("deadline in < 14 days") cannot compute with them.
    def check_dates(cls, v):
        if v is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            raise ValueError("date must be YYYY-MM-DD")
        return v

    return create_model(
        "ExtractedDocument", __base__=model,
        __validators__={"iso_dates": field_validator(*date_keys)(check_dates)},
    )


def role_values(fields: list[FieldDef], extracted: dict) -> dict:
    """{'partner': ..., 'reference': ..., 'amount': ..., 'date': ...} for the document list."""
    out: dict = {}
    for f in fields:
        if f.role:
            v = extracted.get(f.key)
            out[f.role] = ", ".join(v) if isinstance(v, list) else v
    return out


# Shown in the UI for the invoice type (its real schema is InvoiceData in schemas.py).
INVOICE_FIELDS = [
    FieldDef(key="supplier_name", label="Lieferant", required=True, role="partner"),
    FieldDef(key="invoice_number", label="Rechnungsnummer", required=True, role="reference"),
    FieldDef(key="invoice_date", label="Rechnungsdatum", type="date", role="date"),
    FieldDef(key="due_date", label="Fällig am", type="date"),
    FieldDef(key="supplier_iban", label="IBAN"),
    FieldDef(key="net_amount", label="Netto", type="number"),
    FieldDef(key="vat_amount", label="USt-Betrag", type="number"),
    FieldDef(key="gross_amount", label="Brutto", type="number", required=True, role="amount"),
]


def _f(key, label, type="text", description="", required=False, role=None) -> FieldDef:
    return FieldDef(key=key, label=label, type=type, description=description, required=required, role=role)


BUILTIN_TYPES: list[dict] = [
    {
        "key": INVOICE, "name": "Rechnung",
        "description": "Rechnung oder Gutschrift eines Lieferanten mit Beträgen, Umsatzsteuer und Zahlungsinformationen.",
        "fields": INVOICE_FIELDS,
    },
    {
        "key": "contract", "name": "Vertrag",
        "description": "Vertrag oder Vertragsentwurf zwischen Parteien, z. B. Wartungs-, Dienstleistungs-, Liefer-, Miet- oder Lizenzvertrag.",
        "fields": [
            _f("parties", "Vertragsparteien", "list", "Firmennamen aller Vertragsparteien, ohne Adresse", True),
            _f("counterparty", "Vertragspartner", description="Name der anderen Partei aus Sicht des Empfängers (nicht der Kunde selbst), ohne Adresse", role="partner"),
            _f("contract_type", "Vertragsart", description="z. B. Wartungsvertrag, Rahmenvertrag, Mietvertrag"),
            _f("subject", "Vertragsgegenstand", description="Worum geht es, in einem Satz", required=True),
            _f("contract_number", "Vertragsnummer", role="reference"),
            _f("start_date", "Vertragsbeginn", "date", required=True, role="date"),
            _f("end_date", "Vertragsende", "date", "Ende der Mindestlaufzeit"),
            _f("term_months", "Laufzeit (Monate)", "number", "Mindestlaufzeit in Monaten"),
            _f("notice_period", "Kündigungsfrist", description="z. B. '3 Monate zum Laufzeitende'"),
            _f("notice_deadline", "Kündigung spätestens am", "date", "Letzter Tag, an dem fristgerecht gekündigt werden kann"),
            _f("auto_renewal", "Automatische Verlängerung", "boolean", "Verlängert sich der Vertrag ohne Kündigung automatisch?"),
            _f("monthly_fee", "Monatliche Vergütung", "number", "Netto pro Monat, falls angegeben", role="amount"),
            _f("total_value", "Gesamtwert", "number", "Netto über die gesamte Laufzeit, falls angegeben"),
            _f("liability_and_penalties", "Haftung / Vertragsstrafen", "list", "Klauseln zu Haftung, Vertragsstrafen, SLAs"),
            _f("governing_law", "Gerichtsstand / Recht"),
        ],
    },
    {
        "key": "tender", "name": "Ausschreibung",
        "description": "Öffentliche oder private Ausschreibung bzw. Aufforderung zur Angebotsabgabe (Vergabe, RFP, RFQ).",
        "fields": [
            _f("contracting_authority", "Auftraggeber", description="Name der ausschreibenden Stelle, ohne Adresse", required=True, role="partner"),
            _f("title", "Titel", required=True),
            _f("reference_number", "Vergabenummer", role="reference"),
            _f("procedure_type", "Verfahrensart", description="z. B. offenes Verfahren, Verhandlungsverfahren"),
            _f("submission_deadline", "Angebotsfrist", "date", "Spätester Termin für die Angebotsabgabe", True, "date"),
            _f("questions_deadline", "Frist für Bieterfragen", "date"),
            _f("place_of_performance", "Leistungsort"),
            _f("contract_duration", "Vertragslaufzeit"),
            _f("lots", "Lose", "list"),
            _f("award_criteria", "Zuschlagskriterien", "list", "Kriterien mit Gewichtung, falls angegeben"),
            _f("eligibility_requirements", "Eignungskriterien", "list", "Nachweise und Anforderungen an Bieter"),
            _f("estimated_value", "Geschätzter Auftragswert", "number", role="amount"),
        ],
    },
    {
        "key": "offer", "name": "Angebot",
        "description": "Angebot oder Kostenvoranschlag eines Anbieters an einen Kunden.",
        "fields": [
            _f("vendor_name", "Anbieter", required=True, role="partner"),
            _f("offer_number", "Angebotsnummer", role="reference"),
            _f("offer_date", "Angebotsdatum", "date", role="date"),
            _f("valid_until", "Gültig bis", "date"),
            _f("customer_name", "Kunde"),
            _f("items", "Positionen", "list", "Je Position: Beschreibung, Menge, Preis"),
            _f("net_amount", "Netto", "number"),
            _f("gross_amount", "Brutto", "number", required=True, role="amount"),
            _f("currency", "Währung", description="ISO-Code, z. B. EUR"),
            _f("delivery_time", "Lieferzeit"),
            _f("payment_terms", "Zahlungsbedingungen"),
        ],
    },
    {
        "key": "purchase_order", "name": "Bestellung",
        "description": "Bestellung bzw. Auftrag eines Kunden an einen Lieferanten.",
        "fields": [
            _f("buyer", "Besteller", required=True, role="partner"),
            _f("supplier", "Lieferant"),
            _f("order_number", "Bestellnummer", required=True, role="reference"),
            _f("order_date", "Bestelldatum", "date", role="date"),
            _f("delivery_date", "Liefertermin", "date"),
            _f("delivery_address", "Lieferadresse"),
            _f("items", "Positionen", "list", "Je Position: Beschreibung, Menge, Preis"),
            _f("total_amount", "Gesamtbetrag", "number", role="amount"),
            _f("currency", "Währung"),
        ],
    },
    {
        "key": "customer_request", "name": "Kundenanfrage",
        "description": "Anfrage eines (potenziellen) Kunden nach Produkten, Dienstleistungen oder einem Angebot, z. B. per Brief oder E-Mail.",
        "fields": [
            _f("customer_name", "Kunde / Firma", required=True, role="partner"),
            _f("contact_person", "Ansprechpartner"),
            _f("email", "E-Mail"),
            _f("phone", "Telefon"),
            _f("subject", "Betreff", required=True, role="reference"),
            _f("requested_items", "Gewünschte Leistungen", "list"),
            _f("desired_date", "Gewünschter Termin", "date", role="date"),
            _f("budget", "Budget", "number", role="amount"),
            _f("urgency", "Dringlichkeit", description="niedrig, mittel oder hoch"),
            _f("summary", "Zusammenfassung", description="2-3 Sätze: was will der Kunde?", required=True),
        ],
    },
    {
        "key": OTHER, "name": "Sonstiges",
        "description": "Alles, was zu keinem anderen Typ passt.",
        "fields": [
            _f("title", "Titel / Betreff", required=True, role="reference"),
            _f("sender", "Absender", role="partner"),
            _f("document_date", "Datum", "date", role="date"),
            _f("summary", "Zusammenfassung", description="2-3 Sätze", required=True),
            _f("key_points", "Wichtige Punkte", "list"),
            _f("action_required", "Handlungsbedarf", "boolean", "Muss der Empfänger etwas tun?"),
        ],
    },
]
