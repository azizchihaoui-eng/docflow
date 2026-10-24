from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str
    quantity: float | None = None
    unit_price: float | None = None
    total: float | None = None


class InvoiceData(BaseModel):
    """The structured data the LLM must return. Pydantic validates it, so the
    rest of the system never works with unchecked AI output."""

    document_type: Literal["invoice", "credit_note", "delivery_note", "other"] = "invoice"
    supplier_name: str | None = None
    supplier_vat_id: str | None = None
    supplier_iban: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = Field(None, description="YYYY-MM-DD")
    due_date: str | None = Field(None, description="YYYY-MM-DD")
    currency: str = "EUR"
    net_amount: float | None = None
    vat_rate: float | None = Field(None, description="Percent, e.g. 19")
    vat_amount: float | None = None
    gross_amount: float | None = None
    line_items: list[LineItem] = []
    confidence: float = Field(0.5, ge=0, le=1, description="Model's own confidence 0-1")


class EventOut(BaseModel):
    id: int
    type: str
    message: str
    data: dict | None
    actor: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class DocumentListItem(BaseModel):
    id: int
    filename: str
    file_kind: str = "pdf"  # pdf, docx, xlsx
    status: str
    doc_type: str | None = None
    type_confidence: float | None = None
    # Generic list columns, filled from the fields with that role in the type's schema
    partner: str | None = None
    reference: str | None = None
    amount: float | None = None
    currency: str | None = None
    doc_date: str | None = None
    confidence: float | None = None
    review_reasons: list[str] = []
    created_at: datetime
    updated_at: datetime


class DocumentDetail(DocumentListItem):
    requested_type: str | None
    page_count: int | None
    pages_read: int | None
    extracted: dict | None
    agent_summary: str | None
    error: str | None
    supplier_id: int | None
    events: list[EventOut]
    llm_cost: dict  # calls, tokens and estimated cost of the LLM calls for this document
    related: list[dict] = []  # invoice -> its contract, contract -> invoices referring to it


class DocumentUpdate(BaseModel):
    """From the review screen: corrected fields (validated against the document's
    schema in main.py) and/or a different document type (triggers a full re-run)."""

    extracted: dict | None = None
    doc_type: str | None = None


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    doc_type: str | None = None  # None = all document types
    field: str
    operator: str
    value: str = Field(min_length=1, max_length=255)
    enabled: bool = True


class RuleOut(RuleIn):
    id: int

    model_config = {"from_attributes": True}


class RuleToggle(BaseModel):
    enabled: bool


class SupplierIn(BaseModel):
    name: str
    vat_id: str | None = None
    iban: str | None = None


class SupplierOut(SupplierIn):
    id: int

    model_config = {"from_attributes": True}


class DocTypeOut(BaseModel):
    key: str
    name: str
    description: str
    fields: list[dict]
    builtin: bool

    model_config = {"from_attributes": True}


class EvalRunIn(BaseModel):
    model: str | None = None  # None = the configured model
    reasoning_effort: str | None = None  # None = the model's default thinking


class QuestionIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    role: str
    active: bool
    created_at: datetime
    last_login_at: datetime | None
    document_limit: int | None = None  # None = unlimited
    question_limit: int | None = None
    documents_used: int = 0
    questions_used: int = 0

    model_config = {"from_attributes": True}


class UserCreate(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    name: str = Field(min_length=1, max_length=255)
    role: Literal["admin", "reviewer"] = "reviewer"
    password: str = Field(min_length=10, max_length=200)
    document_limit: int | None = Field(None, ge=0, le=10_000)  # test accounts; None = unlimited
    question_limit: int | None = Field(None, ge=0, le=10_000)


class UserUpdate(BaseModel):
    """Only the fields that are sent are changed. For the limits, null means "unlimited"."""

    name: str | None = Field(None, min_length=1, max_length=255)
    role: Literal["admin", "reviewer"] | None = None
    active: bool | None = None
    password: str | None = Field(None, min_length=10, max_length=200)  # admin resets a password
    document_limit: int | None = Field(None, ge=0, le=10_000)
    question_limit: int | None = Field(None, ge=0, le=10_000)
    reset_usage: bool = False  # start the user's counters again at 0


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=200)
