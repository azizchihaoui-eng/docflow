import io
import os
import re
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .auth import (
    COOKIE,
    create_session,
    current_user,
    delete_other_sessions,
    delete_session,
    hash_password,
    limiter,
    require_admin,
    require_user,
    seed_admin,
    verify_password,
)
from .automation import export_filename, run_approval_automation
from .config import settings
from .crossref import related_documents
from .db import Base, SessionLocal, engine, get_db
from .doctypes import INVOICE, DocTypeIn, FieldDef, build_model, role_values, slugify
from .evals import load_cases, mark_interrupted_runs, start_run, summarize
from .events import log_event
from .llm import SUGGEST_SAMPLE_CHARS, get_llm
from .models import DocStatus, DocType, Document, EvalResult, EvalRun, Rule, Supplier, TrialUsage, User
from .files import extract, kind_of, media_type, preview, unsupported_message
from .pipeline import enqueue, requeue_unfinished
from .rules import OPERATORS, fields_for, validate_rule
from .schemas import (
    DocTypeOut,
    DocumentDetail,
    DocumentListItem,
    DocumentUpdate,
    EvalRunIn,
    EventOut,
    QuestionIn,
    InvoiceData,
    LoginIn,
    PasswordChange,
    RuleIn,
    RuleOut,
    RuleToggle,
    SupplierIn,
    SupplierOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from .seed import seed_doc_types, seed_rules, seed_suppliers
from .stats import cost_summary, document_cost, overview, recent_calls
from .storage import delete_file, ensure_file, save_file
from . import trial
from .usage import current_document, today_usage

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(settings.upload_dir, exist_ok=True)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_suppliers(db)
        seed_doc_types(db)  # before the rules: rules refer to types
        seed_rules(db)
        seed_admin(db)
        trial.seed_demo_user(db)
    requeue_unfinished()
    mark_interrupted_runs()
    yield


ALLOWED_ORIGINS = [o.strip() for o in settings.cors_origins.split(",")]

# Every route needs a logged-in user (auth.require_user), except /health and /auth/login.
app = FastAPI(title="DocFlow API", lifespan=lifespan, dependencies=[Depends(require_user)],
              docs_url="/docs" if settings.api_docs else None, redoc_url=None,
              openapi_url="/openapi.json" if settings.api_docs else None)


@app.middleware("http")
async def security(request: Request, call_next):
    # CSRF: a changing request from a foreign website is rejected (the browser sends its Origin).
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and origin not in ALLOWED_ORIGINS:
            return Response("Fremde Herkunft (CSRF-Schutz)", status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "no-store"  # responses contain business data
    # Only our own frontend may show API responses (the PDF) in a frame
    response.headers["Content-Security-Policy"] = "frame-ancestors 'self' " + " ".join(ALLOWED_ORIGINS)
    return response


# Added last = runs first: CORS answers the browser's preflight before anything else
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,  # the session cookie travels with the requests
    allow_methods=["*"],
    allow_headers=["*"],
)


def _type_fields(db: Session, key: str | None) -> list[FieldDef]:
    t = db.get(DocType, key) if key else None
    return [FieldDef(**f) for f in t.fields] if t else []


def _list_item(db: Session, d: Document) -> DocumentListItem:
    ex = d.extracted or {}
    roles = role_values(_type_fields(db, d.doc_type), ex)
    amount = roles.get("amount")
    return DocumentListItem(
        id=d.id, filename=d.filename, file_kind=kind_of(d.filename) or "pdf", status=d.status,
        doc_type=d.doc_type, type_confidence=d.type_confidence,
        partner=roles.get("partner"), reference=roles.get("reference"),
        amount=amount if isinstance(amount, (int, float)) else None,
        currency=ex.get("currency"), doc_date=roles.get("date"), confidence=ex.get("confidence"),
        review_reasons=d.review_reasons or [], created_at=d.created_at, updated_at=d.updated_at,
    )


def _detail(db: Session, d: Document) -> DocumentDetail:
    return DocumentDetail(
        **_list_item(db, d).model_dump(),
        requested_type=d.requested_type, page_count=d.page_count, pages_read=d.pages_read, extracted=d.extracted, agent_summary=d.agent_summary,
        error=d.error, supplier_id=d.supplier_id, events=[EventOut.model_validate(e) for e in d.events],
        llm_cost=document_cost(db, d.id), related=related_documents(db, d),
    )


def _get_doc(db: Session, doc_id: int) -> Document:
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/documents", response_model=DocumentDetail, status_code=201)
async def upload_document(file: UploadFile, doc_type: str = Form("auto"), db: Session = Depends(get_db),
                          user: User = Depends(current_user)):
    """file: PDF, Word (.docx) or Excel (.xlsx). doc_type: a type key, or "auto" to let the AI recognise the type."""
    kind = kind_of(file.filename or "")
    if kind is None:
        raise HTTPException(415, unsupported_message(file.filename or ""))
    requested = None if doc_type == "auto" else doc_type
    if requested and not db.get(DocType, requested):
        raise HTTPException(422, f"Unbekannter Dokumenttyp '{requested}'")
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File larger than 20 MB")

    trial.consume(db, user, "documents")  # public demo: counted before any AI work starts

    # Keep the extension: the pipeline picks the text extractor by it
    path = os.path.join(settings.upload_dir, f"{uuid.uuid4()}{os.path.splitext(file.filename)[1].lower()}")
    save_file(db, path, content)

    doc = Document(filename=file.filename, file_path=path, status=DocStatus.UPLOADED.value,
                   requested_type=requested)
    db.add(doc)
    db.commit()
    log_event(db, doc, "uploaded", f"{doc.filename} hochgeladen", actor=user.name)
    enqueue(doc.id)
    db.refresh(doc)
    return _detail(db, doc)


@app.get("/documents", response_model=list[DocumentListItem])
def list_documents(status: str | None = None, db: Session = Depends(get_db)):
    q = select(Document).where(Document.eval_run_id.is_(None)).order_by(Document.id.desc())
    if status:
        q = q.where(Document.status == status)
    return [_list_item(db, d) for d in db.scalars(q).all()]


@app.get("/documents/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: int, db: Session = Depends(get_db)):
    return _detail(db, _get_doc(db, doc_id))


@app.get("/documents/{doc_id}/file")
def get_document_file(doc_id: int, db: Session = Depends(get_db)):
    doc = _get_doc(db, doc_id)
    kind = kind_of(doc.filename) or "pdf"
    # PDFs "inline" so the browser shows them in the review page's <iframe>; Word/Excel download
    return FileResponse(ensure_file(doc.file_path), media_type=media_type(kind), filename=doc.filename,
                        content_disposition_type="inline" if kind == "pdf" else "attachment")


@app.get("/documents/{doc_id}/preview")
def get_document_preview(doc_id: int, db: Session = Depends(get_db)):
    """Word/Excel content as structured data for the review page (the browser can't show those files)."""
    doc = _get_doc(db, doc_id)
    return preview(ensure_file(doc.file_path), kind_of(doc.filename) or "pdf")


@app.patch("/documents/{doc_id}", response_model=DocumentDetail)
def correct_document(doc_id: int, body: DocumentUpdate, db: Session = Depends(get_db),
                     user: User = Depends(current_user)):
    """A human corrects the document. A new type means a full re-run with that type's
    schema; corrected fields are validated and then only re-checked."""
    doc = _get_doc(db, doc_id)
    if doc.status == DocStatus.APPROVED.value:
        raise HTTPException(409, "Approved documents cannot be changed")

    if body.doc_type and body.doc_type != doc.doc_type:
        t = db.get(DocType, body.doc_type)
        if not t:
            raise HTTPException(422, f"Unbekannter Dokumenttyp '{body.doc_type}'")
        trial.consume(db, user, "documents")  # a new type means a full AI re-run
        doc.requested_type = doc.doc_type = t.key
        doc.type_confidence = None
        doc.status = DocStatus.UPLOADED.value
        db.commit()
        log_event(db, doc, "type_changed", f"Dokumenttyp manuell geändert: {t.name}", actor=user.name)
        enqueue(doc.id)
        db.refresh(doc)
        return _detail(db, doc)

    if body.extracted is None:
        raise HTTPException(422, "Nothing to change")
    # Same rule as for AI output: corrections must match the schema of the document's type.
    schema = InvoiceData if doc.doc_type in (None, INVOICE) else build_model(_type_fields(db, doc.doc_type))
    try:
        new = schema.model_validate(body.extracted).model_dump()
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False, include_context=False)) from None
    old = doc.extracted or {}
    changed = {k: {"old": old.get(k), "new": v} for k, v in new.items() if old.get(k) != v}
    doc.extracted = new
    # Busy right away: until the worker has re-checked, the old review reasons are outdated
    doc.status = DocStatus.UPLOADED.value
    db.commit()
    log_event(db, doc, "corrected", f"{len(changed)} Feld(er) manuell korrigiert", changed, actor=user.name)
    enqueue(doc.id, only_check=True)
    db.refresh(doc)
    return _detail(db, doc)


def quote_in_text(quote: str, text: str) -> bool:
    """Is the quote really in the document? Compared without whitespace/case differences
    (PDF text breaks lines differently). This is the hallucination check for answers."""
    def squash(s: str) -> str:
        return re.sub(r"\s+", "", s).casefold()

    q = squash(quote)
    return len(q) >= 8 and q in squash(text)


@app.post("/documents/{doc_id}/ask", response_model=EventOut)
def ask_document(doc_id: int, body: QuestionIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Ask the document a question. The answer must cite a passage word for word; the code
    checks that the passage exists. Question and answer go into the audit log."""
    doc = _get_doc(db, doc_id)
    if not doc.raw_text:
        raise HTTPException(409, "Das Dokument hat noch keinen Text (wird es gerade verarbeitet?)")
    trial.consume(db, user, "questions")
    token = current_document.set(doc.id)  # book the LLM cost on this document
    try:
        answer = get_llm().ask(doc.raw_text, body.question.strip())
    except Exception as e:
        raise HTTPException(502, f"Antwort fehlgeschlagen: {e}") from None
    finally:
        current_document.reset(token)
    verified = bool(answer.quote) and quote_in_text(answer.quote, doc.raw_text)
    log_event(db, doc, "question", body.question.strip(), {**answer.model_dump(), "quote_verified": verified},
              actor=user.name)
    db.refresh(doc)
    return EventOut.model_validate(doc.events[-1])


@app.post("/documents/{doc_id}/approve", response_model=DocumentDetail)
def approve_document(doc_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    doc = _get_doc(db, doc_id)
    if doc.status not in (DocStatus.READY.value, DocStatus.NEEDS_REVIEW.value):
        raise HTTPException(409, f"Cannot approve a document with status '{doc.status}'")
    doc.status = DocStatus.APPROVED.value
    db.commit()
    log_event(db, doc, "approved", f"Freigegeben von {user.name}", actor=user.name)
    run_approval_automation(db, doc)
    db.refresh(doc)
    return _detail(db, doc)


@app.post("/documents/{doc_id}/reprocess", response_model=DocumentDetail)
def reprocess_document(doc_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    doc = _get_doc(db, doc_id)
    trial.consume(db, user, "documents")
    doc.status = DocStatus.UPLOADED.value
    db.commit()
    log_event(db, doc, "reprocess", "Neu verarbeiten gestartet", actor=user.name)
    enqueue(doc.id)
    return _detail(db, doc)


@app.delete("/documents/{doc_id}", status_code=204, dependencies=[Depends(require_admin)])
def delete_document(doc_id: int, db: Session = Depends(get_db)):
    doc = _get_doc(db, doc_id)
    delete_file(db, doc.file_path)
    db.delete(doc)
    db.commit()


@app.get("/suppliers", response_model=list[SupplierOut])
def list_suppliers(db: Session = Depends(get_db)):
    return db.scalars(select(Supplier).order_by(Supplier.name)).all()


@app.post("/suppliers", response_model=SupplierOut, status_code=201, dependencies=[Depends(require_admin)])
def create_supplier(body: SupplierIn, db: Session = Depends(get_db)):
    s = Supplier(**body.model_dump())
    db.add(s)
    db.commit()
    return s


@app.get("/stats/overview")
def get_overview(db: Session = Depends(get_db)):
    """KPIs for the overview dashboard."""
    return overview(db)


@app.get("/costs/summary")
def get_cost_summary(days: int = 30, db: Session = Depends(get_db)):
    """LLM costs: totals, per day, by purpose / model / document type, most expensive documents."""
    return cost_summary(db, max(1, min(days, 365)))


@app.get("/costs/calls")
def get_cost_calls(limit: int = 50, document_id: int | None = None, db: Session = Depends(get_db)):
    """The latest individual LLM calls (optionally of one document)."""
    return recent_calls(db, max(1, min(limit, 500)), document_id)


@app.get("/evals/setup")
def eval_setup():
    """The golden set and the models that can be compared."""
    return {"cases": [{"id": c["id"], "file": c["file"], "doc_type": c["doc_type"], "fields": len(c.get("fields", {}))}
                      for c in load_cases()],
            "models": [{"model": m, "price": settings.llm_model_prices.get(m)} for m in settings.eval_models],
            "reasoning_efforts": settings.eval_reasoning_efforts}


@app.post("/evals/runs", status_code=202, dependencies=[Depends(require_admin)])
def create_eval_run(body: EvalRunIn, db: Session = Depends(get_db)):
    model = body.model or settings.llm_model
    if model not in settings.eval_models and model != settings.llm_model:
        raise HTTPException(422, f"Modell '{model}' ist nicht für Evaluationen freigegeben")
    if body.reasoning_effort and body.reasoning_effort not in settings.eval_reasoning_efforts:
        raise HTTPException(422, f"Unbekannte Denk-Stufe '{body.reasoning_effort}'")
    try:
        run = start_run(db, model, body.reasoning_effort)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None
    return {"id": run.id}


@app.get("/evals/runs")
def list_eval_runs(db: Session = Depends(get_db)):
    runs = db.scalars(select(EvalRun).order_by(EvalRun.id.desc()).limit(50)).all()
    return [{"id": r.id, "model": r.model, "reasoning_effort": r.reasoning_effort, "status": r.status, "created_at": r.created_at, "finished_at": r.finished_at,
             "total_cases": r.total_cases, "done_cases": r.done_cases, "summary": r.summary, "error": r.error} for r in runs]


@app.get("/evals/runs/{run_id}")
def get_eval_run(run_id: int, db: Session = Depends(get_db)):
    r = db.get(EvalRun, run_id)
    if not r:
        raise HTTPException(404, "Run not found")
    results = db.scalars(select(EvalResult).where(EvalResult.run_id == run_id).order_by(EvalResult.id)).all()
    return {"id": r.id, "model": r.model, "reasoning_effort": r.reasoning_effort, "status": r.status,
            "created_at": r.created_at, "finished_at": r.finished_at,
            "total_cases": r.total_cases, "done_cases": r.done_cases, "error": r.error,
            "summary": r.summary or (summarize(results) if results else None),  # partial summary while running
            "results": [{"case_id": x.case_id, "filename": x.filename, "document_id": x.document_id,
                         "scores": x.scores, "cost_usd": x.cost_usd, "duration_s": x.duration_s} for x in results]}


@app.get("/usage")
def get_usage():
    """Today's LLM requests vs. the daily cost brake."""
    return today_usage()


@app.get("/rules/options")
def rule_options(doc_type: str | None = None, db: Session = Depends(get_db)):
    """Field and operator catalogue for one document type (or all types), so the UI
    builds its dropdowns from the same source the checks use."""
    return {
        "fields": [{"key": k, "label": label, "kind": kind} for k, (label, kind) in fields_for(db, doc_type).items()],
        "operators": [{"key": k, "label": label, "kinds": sorted(kinds)} for k, (label, kinds) in OPERATORS.items()],
    }


@app.get("/rules", response_model=list[RuleOut])
def list_rules(db: Session = Depends(get_db)):
    return db.scalars(select(Rule).order_by(Rule.id)).all()


@app.post("/rules", response_model=RuleOut, status_code=201, dependencies=[Depends(require_admin)])
def create_rule(body: RuleIn, db: Session = Depends(get_db)):
    error = validate_rule(db, body.doc_type, body.field, body.operator, body.value)
    if error:
        raise HTTPException(422, error)
    r = Rule(**body.model_dump())
    db.add(r)
    db.commit()
    return r


@app.patch("/rules/{rule_id}", response_model=RuleOut, dependencies=[Depends(require_admin)])
def toggle_rule(rule_id: int, body: RuleToggle, db: Session = Depends(get_db)):
    r = db.get(Rule, rule_id)
    if not r:
        raise HTTPException(404, "Rule not found")
    r.enabled = body.enabled
    db.commit()
    return r


@app.delete("/rules/{rule_id}", status_code=204, dependencies=[Depends(require_admin)])
def delete_rule(rule_id: int, db: Session = Depends(get_db)):
    r = db.get(Rule, rule_id)
    if r:
        db.delete(r)
        db.commit()


@app.get("/exports/{doc_type}.csv")
def download_export(doc_type: str):
    """The CSV that approval automation appends to – for invoices what accounting would import."""
    filename = export_filename(doc_type)
    path = os.path.join(settings.export_dir, filename)
    if not os.path.exists(path):
        raise HTTPException(404, "Noch keine freigegebenen Dokumente dieses Typs exportiert")
    return FileResponse(path, media_type="text/csv", filename=filename)


@app.post("/doc-types/suggest", response_model=DocTypeIn, dependencies=[Depends(require_admin)])
def suggest_doc_type(description: str = Form(..., min_length=3, max_length=2000),
                     file: UploadFile | None = None):
    """Schema assistant: the AI drafts a document type from a plain-language description and
    optionally a sample file (PDF, Word, Excel). Nothing is saved – the user edits the draft and saves it."""
    sample = ""
    if file is not None:
        kind = kind_of(file.filename or "")
        if kind is None:
            raise HTTPException(415, unsupported_message(file.filename or ""))
        content = file.file.read()  # sync on purpose: the whole endpoint runs in a worker thread
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "File larger than 20 MB")
        try:
            sample = extract(io.BytesIO(content), kind, SUGGEST_SAMPLE_CHARS).text
        except Exception:
            raise HTTPException(415, "Beispieldatei ist nicht lesbar") from None
    try:
        return get_llm().suggest_schema(description, sample)
    except Exception as e:  # LLM down, cost brake, invalid draft twice – show it in the UI
        raise HTTPException(502, f"Schema-Vorschlag fehlgeschlagen: {e}") from None


@app.get("/doc-types", response_model=list[DocTypeOut])
def list_doc_types(db: Session = Depends(get_db)):
    return db.scalars(select(DocType).order_by(DocType.builtin.desc(), DocType.name)).all()


@app.post("/doc-types", response_model=DocTypeOut, status_code=201, dependencies=[Depends(require_admin)])
def create_doc_type(body: DocTypeIn, db: Session = Depends(get_db)):
    """A custom document type: from now on the AI can recognise it and extracts its fields."""
    key = base = slugify(body.name)
    n = 2
    while db.get(DocType, key):  # "vertrag" exists already -> "vertrag_2"
        key, n = f"{base}_{n}", n + 1
    t = DocType(key=key, name=body.name, description=body.description,
                fields=[f.model_dump() for f in body.fields], builtin=False)
    db.add(t)
    db.commit()
    return t


@app.put("/doc-types/{key}", response_model=DocTypeOut, dependencies=[Depends(require_admin)])
def update_doc_type(key: str, body: DocTypeIn, db: Session = Depends(get_db)):
    t = db.get(DocType, key)
    if not t:
        raise HTTPException(404, "Document type not found")
    if t.builtin:
        raise HTTPException(409, "Eingebaute Typen sind fest – bitte einen eigenen Typ anlegen")
    t.name, t.description, t.fields = body.name, body.description, [f.model_dump() for f in body.fields]
    db.commit()
    return t


@app.delete("/doc-types/{key}", status_code=204, dependencies=[Depends(require_admin)])
def delete_doc_type(key: str, db: Session = Depends(get_db)):
    t = db.get(DocType, key)
    if not t:
        return
    if t.builtin:
        raise HTTPException(409, "Eingebaute Typen können nicht gelöscht werden")
    used = db.scalar(select(func.count(Document.id)).where(Document.doc_type == key))
    if used:
        raise HTTPException(409, f"Typ wird noch von {used} Dokument(en) verwendet")
    for r in db.scalars(select(Rule).where(Rule.doc_type == key)).all():
        db.delete(r)
    db.delete(t)
    db.commit()


# --- Login / logout / users ----------------------------------------------------------------

def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(COOKIE, token, max_age=settings.session_hours * 3600, httponly=True,
                        samesite="lax", secure=settings.cookie_secure, path="/")


@app.post("/auth/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    key = f"{body.email.lower()}|{request.client.host if request.client else '-'}"
    if limiter.locked(key):
        raise HTTPException(429, "Zu viele Fehlversuche – bitte in 15 Minuten erneut versuchen.")
    user = db.scalar(select(User).where(User.email == body.email.lower().strip()))
    # Same answer for "unknown email" and "wrong password": nobody can probe which accounts exist
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        limiter.failed(key)
        raise HTTPException(401, "E-Mail oder Passwort falsch.")
    limiter.reset(key)
    _set_cookie(response, create_session(db, user))
    return user


@app.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    delete_session(db, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")


@app.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@app.get("/trial")
def trial_status(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Public demo: how much of the limit is used ({"active": false} for normal users)."""
    return trial.status(db, user)


@app.post("/auth/password", status_code=204)
def change_password(body: PasswordChange, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(current_user)):
    if trial.is_limited(user):
        raise HTTPException(403, "Testzugänge können ihr Passwort nicht selbst ändern – bitte beim Administrator melden.")
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Aktuelles Passwort ist falsch.")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    delete_other_sessions(db, user, keep_token=request.cookies.get(COOKIE))  # other devices are logged out


def _user_out(db: Session, u: User) -> UserOut:
    row = db.get(TrialUsage, u.id)
    return UserOut.model_validate(u).model_copy(update={
        "documents_used": row.documents if row else 0, "questions_used": row.questions if row else 0})


@app.get("/users", response_model=list[UserOut], dependencies=[Depends(require_admin)])
def list_users(db: Session = Depends(get_db)):
    return [_user_out(db, u) for u in db.scalars(select(User).order_by(User.name)).all()]


@app.post("/users", response_model=UserOut, status_code=201, dependencies=[Depends(require_admin)])
def create_user(body: UserCreate, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "Diese E-Mail-Adresse gibt es schon.")
    u = User(email=body.email.lower(), name=body.name, role=body.role, password_hash=hash_password(body.password),
             document_limit=body.document_limit, question_limit=body.question_limit)
    db.add(u)
    db.commit()
    return _user_out(db, u)


@app.patch("/users/{user_id}", response_model=UserOut, dependencies=[Depends(require_admin)])
def update_user(user_id: int, body: UserUpdate, db: Session = Depends(get_db), me_: User = Depends(current_user)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    demoting = (body.role and body.role != "admin") or body.active is False
    if u.id == me_.id and demoting:
        raise HTTPException(409, "Das eigene Konto kann nicht deaktiviert oder herabgestuft werden.")
    if demoting and u.role == "admin" and db.scalar(
            select(func.count(User.id)).where(User.role == "admin", User.active.is_(True))) <= 1:
        raise HTTPException(409, "Es muss mindestens einen aktiven Administrator geben.")
    for field in ("name", "role", "active"):
        if getattr(body, field) is not None:
            setattr(u, field, getattr(body, field))
    # Limits: only when sent – an explicit null removes the limit
    for field in ("document_limit", "question_limit"):
        if field in body.model_fields_set:
            setattr(u, field, getattr(body, field))
    if body.password:
        u.password_hash = hash_password(body.password)
    db.commit()
    if body.reset_usage:
        trial.reset(db, u)
    if body.active is False or body.password:
        delete_other_sessions(db, u, keep_token=None)  # deactivated / reset: logged out everywhere
    return _user_out(db, u)
