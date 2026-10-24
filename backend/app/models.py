from datetime import date, datetime, timezone
from enum import Enum

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


class DocStatus(str, Enum):
    UPLOADED = "uploaded"          # file stored, waiting for the worker
    PROCESSING = "processing"      # text extraction + LLM + agent running
    READY = "ready"                # agent found no problems, waiting for approval
    NEEDS_REVIEW = "needs_review"  # agent flagged something, a human must check
    APPROVED = "approved"          # human approved, automation triggered
    FAILED = "failed"              # technical error


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    vat_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    iban: Mapped[str | None] = mapped_column(String(64), nullable=True)


class LlmCall(Base):
    """One request to the LLM: what for, which model, how many tokens, how long, what it cost.
    No foreign key on document_id on purpose: the cost stays on record when a document is deleted."""

    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    document_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    purpose: Mapped[str] = mapped_column(String(32))  # classify, extract, extract_fields, agent, suggest_schema
    model: Mapped[str] = mapped_column(String(128))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)  # visible answer
    reasoning_tokens: Mapped[int] = mapped_column(Integer, default=0)  # "thinking", billed like output
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)  # estimate from the configured prices
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class LlmUsage(Base):
    """LLM requests and tokens per day – the basis of the cost brake in usage.py."""

    __tablename__ = "llm_usage"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    tokens: Mapped[int] = mapped_column(Integer, default=0)


class DocType(Base):
    """A document type and the fields the AI extracts for it. See doctypes.py."""

    __tablename__ = "doc_types"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)
    fields: Mapped[list] = mapped_column(JSON)  # list of FieldDef dicts
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Rule(Base):
    """A user-defined check, e.g. gross_amount gt 5000. See rules.py."""

    __tablename__ = "rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    # Which document type the rule applies to; None = all types (then only the text can be checked)
    doc_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    field: Mapped[str] = mapped_column(String(64))
    operator: Mapped[str] = mapped_column(String(32))
    value: Mapped[str] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    file_path: Mapped[str] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(32), default=DocStatus.UPLOADED.value, index=True)
    # requested_type: what the user picked at upload (None = detect automatically)
    # doc_type: the type actually used; type_confidence: the classifier's certainty (None if picked)
    requested_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    doc_type: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    type_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pages_read: Mapped[int | None] = mapped_column(Integer, nullable=True)  # < page_count = cut
    # Set for documents created by an evaluation run: hidden from lists, isolated duplicate check
    eval_run_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    review_reasons: Mapped[list] = mapped_column(JSON, default=list)
    agent_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    supplier: Mapped[Supplier | None] = relationship()

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    events: Mapped[list["Event"]] = relationship(
        back_populates="document", order_by="Event.id", cascade="all, delete-orphan"
    )


class Event(Base):
    """Audit log: every step (extraction, each agent tool call, approval) is recorded."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    type: Mapped[str] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Who did it: a user's name for human actions (GoBD: who approved what), None = the system/AI
    actor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    document: Mapped[Document] = relationship(back_populates="events")


class EvalRun(Base):
    """One run of the golden set (evals.py) with one model."""

    __tablename__ = "eval_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    model: Mapped[str] = mapped_column(String(128))
    reasoning_effort: Mapped[str | None] = mapped_column(String(16), nullable=True)  # None = model default
    status: Mapped[str] = mapped_column(String(16))  # running, done, failed
    total_cases: Mapped[int] = mapped_column(Integer)
    done_cases: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # accuracies, cost, time
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class EvalResult(Base):
    """The score of one case (one sample PDF) in a run."""

    __tablename__ = "eval_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("eval_runs.id"), index=True)
    case_id: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(255))
    document_id: Mapped[int] = mapped_column(Integer)
    scores: Mapped[dict] = mapped_column(JSON)  # see evals.score_case
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)


class User(Base):
    """A person who can log in. role: "admin" or "reviewer" (Sachbearbeiter). See auth.py."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="reviewer")
    password_hash: Mapped[str] = mapped_column(String(255))  # scrypt, never the password itself
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Test accounts: max. documents / questions the AI may process for this user (None = unlimited)
    document_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    question_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)


class UserSession(Base):
    """A login. Only the SHA-256 hash of the cookie token is stored."""

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StoredFile(Base):
    """Copy of an uploaded file in Postgres, for hosts whose disk is wiped on restart
    (STORE_FILES_IN_DB). Keyed by the path the file has on disk. See storage.py."""

    __tablename__ = "stored_files"

    path: Mapped[str] = mapped_column(String(512), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)


class TrialUsage(Base):
    """How much of the public demo limit a user has used. See trial.py."""

    __tablename__ = "trial_usage"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    documents: Mapped[int] = mapped_column(Integer, default=0)
    questions: Mapped[int] = mapped_column(Integer, default=0)
