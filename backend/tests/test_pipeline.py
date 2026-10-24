"""End-to-end test of the backend with a fake LLM (no API key, no Postgres needed).

Run from backend/:  DATABASE_URL=sqlite:///./test.db pytest -q
"""

import json
import time
import types

import pytest
from fastapi.testclient import TestClient

from app import llm
from app.llm import Classification
from app.schemas import InvoiceData

INVOICE_TEXT = "Büro Schmidt GmbH - Rechnung RE-2026-001 - Netto 100,00 MwSt 19% 19,00 Brutto 119,00"
CONTRACT_TEXT = "Wartungsvertrag zwischen CloudHost Rhein-Main GmbH und Beispiel Handels GmbH"


def _make_pdf(path: str, text: str = INVOICE_TEXT) -> None:
    from reportlab.pdfgen import canvas  # pip install reportlab (dev only)

    c = canvas.Canvas(path)
    c.drawString(50, 800, text)
    c.save()


def _upload(client, tmp_path, text: str = INVOICE_TEXT, doc_type: str = "auto") -> dict:
    pdf = tmp_path / "doc.pdf"
    _make_pdf(str(pdf), text)
    files = {"file": ("doc.pdf", pdf.read_bytes(), "application/pdf")}
    return client.post("/documents", files=files, data={"doc_type": doc_type}).json()


class _Call:
    def __init__(self, id_, name, args):
        self.id = id_
        self.function = types.SimpleNamespace(name=name, arguments=json.dumps(args))


class FakeLLM:
    """Extracts fixed data; the 'agent' calls two tools, then finishes.
    Recognises a contract by the word 'vertrag', everything else is an invoice."""

    def classify(self, text, types):
        if "vertrag" in text.lower():
            return Classification(doc_type="contract", confidence=0.93, reason="Vertragstext")
        return Classification(doc_type="invoice", confidence=0.97, reason="Rechnung")

    def suggest_schema(self, description, sample_text=""):
        from app.doctypes import DocTypeIn

        # Echo whether the sample arrived, so the test can see it was read
        return DocTypeIn(name="Mietvertrag", description=f"Gewerbemietvertrag ({'mit' if sample_text else 'ohne'} Beispiel)",
                         fields=[{"key": "landlord", "label": "Vermieter", "required": True, "role": "partner"},
                                 {"key": "notice_periods", "label": "Kündigungsfristen", "type": "list"}])

    def ocr(self, images):
        # Pretend the scan says what the invoice PDF says; remember what was sent
        self.ocr_images = images
        return {page: INVOICE_TEXT for page, _ in images}

    def ask(self, text, question):
        from app.llm import DocumentAnswer

        # One answer quotes the document, one invents a quote – the code must tell them apart
        if "erfunden" in question:
            return DocumentAnswer(found=True, answer="Sechs Monate.", pages=[1], quote="Kündigungsfrist sechs Monate")
        return DocumentAnswer(found=True, answer="119,00 € brutto.", pages=[1], quote="Brutto 119,00")

    def extract_fields(self, text, type_name, fields):
        self.last_text = text  # lets tests check that all pages reached the model
        # A contract where the required start date is missing and the term is long
        return {"sources": {"parties": 1, "term_months": 2}, "parties": ["CloudHost Rhein-Main GmbH", "Beispiel Handels GmbH"], "counterparty": "CloudHost Rhein-Main GmbH",
                "subject": "IT-Wartung", "start_date": None, "term_months": 36.0, "auto_renewal": True,
                "notice_deadline": "2029-07-31", "confidence": 0.9}

    def extract(self, text):
        return InvoiceData(
            supplier_name="Büro Schmidt GmbH", supplier_iban="DE89370400440532013000",
            invoice_number="RE-2026-001", net_amount=100, vat_rate=19, vat_amount=19,
            gross_amount=119, confidence=0.95,
        )

    def chat(self, messages, tools):
        if not any(m.get("role") == "tool" for m in messages):
            return types.SimpleNamespace(content="", tool_calls=[
                _Call("1", "find_supplier", {"name": "Büro Schmidt GmbH", "iban": "DE89370400440532013000"}),
                _Call("2", "validate_amounts", {"net_amount": 100, "vat_amount": 19, "gross_amount": 119, "vat_rate": 19}),
            ])
        return types.SimpleNamespace(content="Alles in Ordnung.", tool_calls=None)


def _wait(client, doc_id, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        d = client.get(f"/documents/{doc_id}").json()
        if d["status"] not in ("uploaded", "processing"):
            return d
        time.sleep(0.2)
    raise AssertionError("processing timed out")


@pytest.fixture()
def client(tmp_path):
    llm.set_llm(FakeLLM())
    from app.db import Base, engine
    from app.main import app

    # Start every test with empty tables, otherwise documents from earlier runs count as duplicates.
    # (The app's lifespan recreates the tables and seeds the suppliers.)
    Base.metadata.drop_all(engine)
    from app.auth import limiter

    limiter._failures.clear()  # failed logins from other tests must not lock this one
    with TestClient(app) as c:
        _make_user("admin@test.de", "admin")
        _login(c, "admin@test.de")  # the TestClient keeps the session cookie like a browser
        yield c


PASSWORD = "richtig-langes-passwort"


def _make_user(email: str, role: str, password: str = PASSWORD) -> None:
    from app.auth import hash_password
    from app.db import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        db.add(User(email=email, name=email.split("@")[0].title(), role=role, password_hash=hash_password(password)))
        db.commit()


def _login(c, email: str, password: str = PASSWORD):
    r = c.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r


def test_upload_check_duplicate_and_approve(client, tmp_path):
    pdf = tmp_path / "inv.pdf"
    _make_pdf(str(pdf))

    first = client.post("/documents", files={"file": ("inv.pdf", pdf.read_bytes(), "application/pdf")}).json()
    d1 = _wait(client, first["id"])
    assert d1["status"] == "ready", d1

    second = client.post("/documents", files={"file": ("inv.pdf", pdf.read_bytes(), "application/pdf")}).json()
    d2 = _wait(client, second["id"])
    # The fake agent never calls check_duplicate, the guardrail must catch it anyway.
    assert d2["status"] == "needs_review"
    assert any("Duplikat" in r for r in d2["review_reasons"])

    approved = client.post(f"/documents/{first['id']}/approve").json()
    assert approved["status"] == "approved"
    assert "exported" in [e["type"] for e in approved["events"]]


def test_pdf_is_served_inline(client, tmp_path):
    # The review page shows the PDF in an <iframe>; "attachment" would trigger a download instead.
    pdf = tmp_path / "inv.pdf"
    _make_pdf(str(pdf))
    doc = client.post("/documents", files={"file": ("inv.pdf", pdf.read_bytes(), "application/pdf")}).json()

    r = client.get(f"/documents/{doc['id']}/file")
    assert r.status_code == 200
    assert r.headers["content-disposition"].startswith("inline")


def test_tool_call_extras_are_sent_back():
    # Gemini 3 returns a thought signature with each tool call and rejects the next
    # request if it is missing, so the agent must echo provider extras unchanged.
    from openai.types.chat import ChatCompletionMessageToolCall

    from app.agent import _tool_call_dict

    call = ChatCompletionMessageToolCall.model_validate({
        "id": "c1", "type": "function",
        "function": {"name": "find_supplier", "arguments": "{}"},
        "extra_content": {"google": {"thought_signature": "abc"}},
    })
    assert _tool_call_dict(call)["extra_content"] == {"google": {"thought_signature": "abc"}}


def test_retry_delay_from_rate_limit_message():
    from app.llm import retry_delay_seconds

    assert retry_delay_seconds("Quota exceeded ... Please retry in 14.2s.") == pytest.approx(15.2)
    assert retry_delay_seconds("no hint here") == 20.0
    assert retry_delay_seconds("Please retry in 300s") == 65.0


def test_custom_rule_flags_document(client, tmp_path):
    rule = client.post("/rules", json={"name": "Ab 100 €", "doc_type": "invoice", "field": "gross_amount",
                                       "operator": "gt", "value": "100"})
    assert rule.status_code == 201

    pdf = tmp_path / "inv.pdf"
    _make_pdf(str(pdf))
    doc = client.post("/documents", files={"file": ("inv.pdf", pdf.read_bytes(), "application/pdf")}).json()
    d = _wait(client, doc["id"])
    assert d["status"] == "needs_review"
    assert any("Ab 100 €" in r for r in d["review_reasons"])
    assert "rule" in [e["type"] for e in d["events"]]

    # A disabled rule must not fire any more.
    client.patch(f"/rules/{rule.json()['id']}", json={"enabled": False})
    client.post(f"/documents/{doc['id']}/reprocess")
    assert _wait(client, doc["id"])["status"] == "ready"


def test_rule_validation(client):
    # "contains" makes no sense for an amount, and the value of a number field must be a number.
    assert client.post("/rules", json={"name": "x", "field": "gross_amount", "operator": "contains", "value": "1"}).status_code == 422
    assert client.post("/rules", json={"name": "x", "field": "gross_amount", "operator": "gt", "value": "viel"}).status_code == 422
    assert client.post("/rules", json={"name": "x", "field": "nope", "operator": "eq", "value": "1"}).status_code == 422


def test_rule_matching():
    from app.models import Rule
    from app.rules import matches

    r = lambda op, v: Rule(name="t", field="x", operator=op, value=v)
    assert matches(r("gt", "5.000,00"), "number", 6250.0)  # German number format
    assert not matches(r("lt", "5000"), "number", 6250.0)
    assert matches(r("contains", "mahnung"), "text", "ZAHLUNGSERINNERUNG – 1. Mahnung")  # case-insensitive
    assert matches(r("not_contains", "weber"), "text", "Büro Schmidt GmbH")
    assert matches(r("eq", "ja"), "boolean", True) and not matches(r("eq", "ja"), "boolean", False)
    assert not matches(r("gt", "1"), "number", None)  # unknown values never match


def test_daily_quota_fails_fast(client, monkeypatch):  # client: creates the usage table
    # Per-minute limits are waited out; a per-day limit must fail at once with a clear message.
    import httpx
    from openai import RateLimitError

    from app.llm import OpenAICompatibleLLM

    llm = OpenAICompatibleLLM.__new__(OpenAICompatibleLLM)  # skip __init__ (needs an API key)
    llm.model = "test-model"
    resp = httpx.Response(429, request=httpx.Request("POST", "http://x"))

    def create(**kwargs):
        raise RateLimitError("quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier", response=resp, body=None)

    llm.client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))
    monkeypatch.setattr("app.llm.time.sleep", lambda s: pytest.fail("must not wait for a daily quota"))
    with pytest.raises(RuntimeError, match="Tageslimit"):
        llm._create("extract", model="m", messages=[])


def test_provider_stall_is_retried_once_per_document(client, tmp_path, monkeypatch):
    # Vertex sometimes stalls even after the SDK's retries: the document is re-run once
    # automatically, and only fails (with a German hint) if the second run stalls too.
    import httpx
    from openai import APITimeoutError

    monkeypatch.setattr("app.pipeline.DOCUMENT_RETRY_PAUSE_S", 0)
    fake = FakeLLM()
    stalls = {"left": 1}
    real_extract = fake.extract

    def extract(text):
        if stalls["left"] > 0:
            stalls["left"] -= 1
            raise APITimeoutError(request=httpx.Request("POST", "http://x"))
        return real_extract(text)

    fake.extract = extract
    llm.set_llm(fake)

    d = _wait(client, _upload(client, tmp_path)["id"])
    assert d["status"] == "ready", d
    assert "retry" in [e["type"] for e in d["events"]]

    stalls["left"] = 2  # stalls on the automatic retry as well
    d = _wait(client, client.post(f"/documents/{d['id']}/reprocess").json()["id"])
    assert d["status"] == "failed"
    assert "überlastet" in d["error"]


def test_vertex_uses_fresh_service_account_token(monkeypatch):
    # Vertex has no fixed API key: every request must carry a valid (refreshed) access token.
    import google.auth

    from app import llm as llm_mod

    class FakeCreds:
        valid, token = False, None

        def refresh(self, request):
            self.valid, self.token = True, "token-123"

    monkeypatch.setattr(llm_mod.settings, "vertex_project", "my-proj")
    monkeypatch.setattr(llm_mod.settings, "vertex_location", "global")
    monkeypatch.setattr(google.auth, "default", lambda scopes: (FakeCreds(), "my-proj"))

    client = llm_mod.OpenAICompatibleLLM()
    assert str(client.client.base_url).startswith(
        "https://aiplatform.googleapis.com/v1/projects/my-proj/locations/global/endpoints/openapi")
    client._refresh_vertex_token()
    assert client.client.auth_headers["Authorization"] == "Bearer token-123"
    assert client.client.timeout == llm_mod.REQUEST_TIMEOUT_S  # never the SDK's 10-minute default


def test_cost_brake_stops_llm_requests(client, monkeypatch):
    # Budgets in the cloud only alert; this daily limit in our code actually stops spending.
    from app.usage import UsageLimitReached, reserve_request

    monkeypatch.setattr("app.usage.settings.llm_daily_request_limit", 2)
    reserve_request()
    reserve_request()
    with pytest.raises(UsageLimitReached, match="Kostenbremse"):
        reserve_request()
    usage = client.get("/usage").json()
    assert (usage["requests"], usage["tokens"], usage["limit"]) == (2, 0, 2)


def test_cost_brake_counts_tokens(client, monkeypatch):
    # Long documents cost many tokens per request, so tokens have their own daily limit.
    from app.usage import UsageLimitReached, record_call, reserve_request

    monkeypatch.setattr("app.usage.settings.llm_daily_token_limit", 1000)
    reserve_request()
    record_call("extract", "test-model", input_tokens=1000, output_tokens=100, reasoning_tokens=100)
    with pytest.raises(UsageLimitReached, match="Tokens"):
        reserve_request()


def test_contract_is_classified_extracted_and_checked(client, tmp_path):
    d = _wait(client, _upload(client, tmp_path, CONTRACT_TEXT)["id"])
    assert d["doc_type"] == "contract" and d["type_confidence"] == pytest.approx(0.93)
    assert d["extracted"]["parties"] == ["CloudHost Rhein-Main GmbH", "Beispiel Handels GmbH"]
    assert d["partner"] == "CloudHost Rhein-Main GmbH"  # list column filled via the field's role
    reasons = " ".join(d["review_reasons"])
    assert "Pflichtfeld „Vertragsbeginn“ fehlt" in reasons  # generic required-field check
    assert "Lange Mindestlaufzeit" in reasons and "Automatische Verlängerung" in reasons  # seeded contract rules
    types_ = [e["type"] for e in d["events"]]
    assert "classified" in types_ and "tool_call" not in types_  # no invoice agent for contracts


def test_picked_type_skips_classification(client, tmp_path):
    d = _wait(client, _upload(client, tmp_path, INVOICE_TEXT, doc_type="contract")["id"])
    assert d["doc_type"] == "contract" and d["type_confidence"] is None
    assert "type_selected" in [e["type"] for e in d["events"]]
    assert client.post("/documents", files={"file": ("x.pdf", b"%PDF", "application/pdf")},
                       data={"doc_type": "gibtsnicht"}).status_code == 422


def test_changing_type_reprocesses_with_new_schema(client, tmp_path):
    doc = _wait(client, _upload(client, tmp_path)["id"])
    assert doc["doc_type"] == "invoice"
    client.patch(f"/documents/{doc['id']}", json={"doc_type": "contract"})
    d = _wait(client, doc["id"])
    assert d["doc_type"] == "contract" and "parties" in d["extracted"]
    assert "type_changed" in [e["type"] for e in d["events"]]


def test_generic_correction_is_validated(client, tmp_path):
    d = _wait(client, _upload(client, tmp_path, CONTRACT_TEXT)["id"])
    bad = client.patch(f"/documents/{d['id']}", json={"extracted": {**d["extracted"], "start_date": "01.11.2026"}})
    assert bad.status_code == 422  # dates must be ISO, like for AI output
    ok = client.patch(f"/documents/{d['id']}", json={"extracted": {**d["extracted"], "start_date": "2026-11-01"}})
    assert ok.status_code == 200 and ok.json()["status"] == "uploaded"  # busy at once, old reasons are outdated
    d = _wait(client, d["id"])
    assert not any("Vertragsbeginn" in r for r in d["review_reasons"])  # required field now filled


def test_custom_doc_type_lifecycle(client, tmp_path):
    body = {"name": "Mietvertrag Büro", "description": "Gewerbemietvertrag für Büroflächen",
            "fields": [{"key": "landlord", "label": "Vermieter", "required": True, "role": "partner"},
                       {"key": "rent", "label": "Monatsmiete", "type": "number", "role": "amount"},
                       {"key": "end_date", "label": "Mietende", "type": "date"}]}
    t = client.post("/doc-types", json=body)
    assert t.status_code == 201 and t.json()["key"] == "mietvertrag_buero"
    assert client.post("/doc-types", json=body).json()["key"] == "mietvertrag_buero_2"  # unique keys

    # Rules can use the custom fields; dates become "days until"
    opts = client.get("/rules/options", params={"doc_type": "mietvertrag_buero"}).json()["fields"]
    assert {"key": "end_date", "label": "Mietende (Tage bis)", "kind": "number"} in opts
    ok_rule = {"name": "Teuer", "doc_type": "mietvertrag_buero", "field": "rent", "operator": "gt", "value": "2000"}
    assert client.post("/rules", json=ok_rule).status_code == 201
    assert client.post("/rules", json={**ok_rule, "field": "gross_amount"}).status_code == 422  # invoice field

    # Invalid schemas are rejected
    dup = {**body, "fields": body["fields"] + [{"key": "rent", "label": "Doppelt"}]}
    assert client.post("/doc-types", json=dup).status_code == 422
    assert client.post("/doc-types", json={**body, "fields": [{"key": "Bad Key", "label": "x"}]}).status_code == 422

    # Built-ins are fixed; custom types in use cannot be deleted
    assert client.delete("/doc-types/invoice").status_code == 409
    _wait(client, _upload(client, tmp_path, doc_type="mietvertrag_buero")["id"])
    assert client.delete("/doc-types/mietvertrag_buero").status_code == 409
    assert client.delete("/doc-types/mietvertrag_buero_2").status_code == 204


def test_approval_exports_per_type(client, tmp_path):
    import csv
    import os

    from app.config import settings

    d = _wait(client, _upload(client, tmp_path, CONTRACT_TEXT)["id"])
    approved = client.post(f"/documents/{d['id']}/approve").json()
    assert "approved_contract.csv" in [e["message"] for e in approved["events"] if e["type"] == "exported"][0]
    with open(os.path.join(settings.export_dir, "approved_contract.csv"), encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    assert rows[-1]["parties"] == "CloudHost Rhein-Main GmbH | Beispiel Handels GmbH"  # list in one cell
    assert client.get("/exports/contract.csv").status_code == 200


def _make_long_pdf(path: str, pages: int, clue_page: int) -> None:
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(path)
    for i in range(1, pages + 1):
        c.drawString(50, 800, f"Rahmenvertrag – Seite {i}")
        for line in range(40):  # ~2,500 characters of filler per page
            c.drawString(50, 780 - line * 18, "Allgemeine Bestimmungen zu Leistung, Abnahme und Gewährleistung.")
        if i == clue_page:
            c.drawString(50, 60, "Die Kündigungsfrist beträgt sechs Monate zum Quartalsende.")
        c.showPage()
    c.save()


def test_long_documents_are_read_completely(client, tmp_path):
    from app.pdf import extract_text

    pdf = tmp_path / "long.pdf"
    _make_long_pdf(str(pdf), pages=40, clue_page=33)
    result = extract_text(str(pdf), max_chars=400_000)
    assert (result.page_count, result.pages_read) == (40, 40)
    assert "[Seite 33]" in result.text and "sechs Monate zum Quartalsende" in result.text

    # End to end: the model gets every page, and the page count is stored
    files = {"file": ("long.pdf", pdf.read_bytes(), "application/pdf")}
    d = _wait(client, client.post("/documents", files=files, data={"doc_type": "contract"}).json()["id"])
    assert "sechs Monate zum Quartalsende" in llm.get_llm().last_text
    assert (d["page_count"], d["pages_read"]) == (40, 40)
    assert d["extracted"]["sources"] == {"parties": 1, "term_months": 2}  # source pages kept
    assert not any("sehr lang" in r for r in d["review_reasons"])


def test_too_long_documents_are_cut_and_flagged(client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.pipeline.settings.max_document_chars", 20_000)
    pdf = tmp_path / "long.pdf"
    _make_long_pdf(str(pdf), pages=40, clue_page=33)
    files = {"file": ("long.pdf", pdf.read_bytes(), "application/pdf")}
    d = _wait(client, client.post("/documents", files=files, data={"doc_type": "contract"}).json()["id"])
    assert d["page_count"] == 40 and d["pages_read"] < 40
    assert d["status"] == "needs_review"
    assert any(f"nur Seiten 1–{d['pages_read']} von 40" in r for r in d["review_reasons"])  # never silently


def test_schema_assistant_suggests_without_saving(client, tmp_path):
    r = client.post("/doc-types/suggest", data={"description": "Vermieter und alle Kündigungsfristen"})
    assert r.status_code == 200
    assert r.json()["name"] == "Mietvertrag" and "ohne Beispiel" in r.json()["description"]
    assert "mietvertrag" not in [t["key"] for t in client.get("/doc-types").json()]  # only a draft

    pdf = tmp_path / "sample.pdf"
    _make_pdf(str(pdf), CONTRACT_TEXT)
    files = {"file": ("sample.pdf", pdf.read_bytes(), "application/pdf")}
    r = client.post("/doc-types/suggest", data={"description": "Mietvertrag"}, files=files)
    assert "mit Beispiel" in r.json()["description"]  # the sample PDF reached the assistant

    bad = client.post("/doc-types/suggest", data={"description": "x y z"},
                      files={"file": ("x.pdf", b"not a pdf", "application/pdf")})
    assert bad.status_code == 415


def test_token_counts_include_thinking():
    # Shape of a real Vertex/Gemini usage object: thinking is reported separately from the answer.
    from openai.types import CompletionUsage

    from app.llm import token_counts

    usage = CompletionUsage.model_validate({"prompt_tokens": 14, "completion_tokens": 3, "total_tokens": 186,
                                            "completion_tokens_details": {"reasoning_tokens": 169}})
    assert token_counts(usage) == (14, 3, 169)
    assert token_counts(None) == (0, 0, 0)


def test_llm_calls_are_logged_with_cost(client, monkeypatch):
    from app.usage import current_document, estimate_cost, record_call

    monkeypatch.setattr("app.usage.settings.llm_price_input_per_m", 1.0)
    monkeypatch.setattr("app.usage.settings.llm_price_output_per_m", 10.0)
    # Thinking is billed like output
    assert estimate_cost(1_000_000, 50_000, 50_000) == pytest.approx(1.0 + 1.0)

    token = current_document.set(4242)
    try:
        record_call("extract_fields", "google/test", input_tokens=2000, output_tokens=300, reasoning_tokens=700,
                    latency_ms=1500)
        record_call("extract_fields", "google/test", latency_ms=200, error="RateLimitError: 429")
    finally:
        current_document.reset(token)
    record_call("suggest_schema", "google/test", input_tokens=500, output_tokens=100)  # no document

    summary = client.get("/costs/summary").json()
    assert summary["total"]["calls"] >= 3 and summary["total"]["errors"] >= 1
    by_purpose = {r["key"]: r for r in summary["by_purpose"]}
    assert by_purpose["extract_fields"]["reasoning_tokens"] >= 700
    assert by_purpose["extract_fields"]["label"] == "Felder extrahieren"
    assert len(summary["per_day"]) == 30 and summary["per_day"][-1]["calls"] >= 3

    calls = client.get("/costs/calls", params={"document_id": 4242}).json()
    assert [c["error"] is not None for c in calls] == [True, False]
    assert calls[1]["cost_usd"] == pytest.approx((2000 * 1.0 + 1000 * 10.0) / 1_000_000)


def test_document_shows_its_llm_cost_and_overview_kpis(client, tmp_path):
    from app.usage import current_document, record_call

    d = _wait(client, _upload(client, tmp_path)["id"])
    token = current_document.set(d["id"])  # the FakeLLM makes no real calls – book one by hand
    try:
        record_call("extract", "google/test", input_tokens=1000, output_tokens=200)
    finally:
        current_document.reset(token)
    d = client.get(f"/documents/{d['id']}").json()
    assert d["llm_cost"]["calls"] == 1 and d["llm_cost"]["tokens"] == 1200

    o = client.get("/stats/overview").json()
    assert o["documents"] >= 1 and o["by_status"].get("ready", 0) >= 1
    assert o["straight_through_rate"] is not None and o["median_processing_s"] is not None
    assert len(o["per_day"]) == 14


def test_eval_field_comparison():
    from app.evals import field_ok

    assert field_ok(566.44, 566.44) and field_ok(36, 36.0) and not field_ok(566.44, 566.54)
    assert field_ok("2026-10-12", "2026-10-12") and not field_ok("2026-10-12", "2026-10-21")
    assert field_ok(True, True) and not field_ok(True, None)
    # Free text is tolerant to case, punctuation and an added suffix
    assert field_ok("Digitalverbund Bergstraße-Odenwald", "Digitalverbund Bergstraße-Odenwald (Zweckverband)")
    assert field_ok("Büro Schmidt GmbH", "BÜRO SCHMIDT GMBH") and not field_ok("Büro Schmidt GmbH", "Druckerei Weber KG")
    assert field_ok(["Los 1", "Los 2"], ["Los 1: Migration", "Los 2: Sicherheit"]) and not field_ok(["Los 3"], ["Los 1"])


def test_eval_run_scores_the_golden_set(client, tmp_path, monkeypatch):
    # A tiny golden set in a temp dir: the FakeLLM gets some values right and some wrong on purpose.
    (tmp_path / "eval").mkdir()
    _make_pdf(str(tmp_path / "inv.pdf"))
    _make_pdf(str(tmp_path / "contract.pdf"), CONTRACT_TEXT)
    cases = {"cases": [
        {"id": "ok", "file": "inv.pdf", "doc_type": "invoice", "status": "ready",
         "fields": {"supplier_name": "Büro Schmidt GmbH", "gross_amount": 119.0}, "findings": []},
        {"id": "dup", "file": "inv.pdf", "doc_type": "invoice", "status": "needs_review",
         "fields": {"gross_amount": 120.0}, "findings": [["duplikat"]]},          # 120 is wrong on purpose
        {"id": "vertrag", "file": "contract.pdf", "doc_type": "contract", "status": "needs_review",
         "fields": {"term_months": 36, "start_date": "2026-11-01"},              # FakeLLM misses the start date
         "pages": {"term_months": 2}, "findings": [["mindestlaufzeit"]]},
    ]}
    (tmp_path / "eval" / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    monkeypatch.setattr("app.evals.settings.samples_dir", str(tmp_path))

    # A real document with the same invoice number must NOT make the eval's first case a duplicate
    _wait(client, _upload(client, tmp_path)["id"])

    run_id = client.post("/evals/runs", json={}).json()["id"]
    end = time.time() + 20
    while (run := client.get(f"/evals/runs/{run_id}").json())["status"] == "running" and time.time() < end:
        time.sleep(0.2)
    assert run["status"] == "done", run
    s = run["summary"]
    assert s["doc_type"] == 1.0 and s["status"] == 1.0 and s["findings"] == 1.0 and s["pages"] == 1.0
    assert s["fields"] == pytest.approx(3 / 5)  # 5 expected fields, 2 wrong: 120 and start_date
    assert s["cases_perfect"] == 1
    ok_case = next(r for r in run["results"] if r["case_id"] == "ok")
    assert ok_case["scores"]["status_ok"]  # not flagged as duplicate of the real document

    # Eval documents stay out of the normal document list
    listed = {d["id"] for d in client.get("/documents").json()}
    assert not any(r["document_id"] in listed for r in run["results"])


def test_model_override_for_one_thread(client):
    # The evaluation compares models: a ContextVar switches the model for one thread only.
    from app.llm import OpenAICompatibleLLM, current_effort, current_model

    seen = {}

    def create(**kwargs):
        seen["model"] = kwargs["model"]
        seen["extra_body"] = kwargs.get("extra_body")
        return types.SimpleNamespace(usage=None, model=kwargs["model"])

    llm_ = OpenAICompatibleLLM.__new__(OpenAICompatibleLLM)
    llm_.model = "google/default"
    llm_.client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))
    llm_._create("classify", model="google/default", messages=[])
    assert seen["model"] == "google/default" and seen["extra_body"] is None
    token = current_model.set("google/gemini-3.5-flash-lite")
    effort = current_effort.set("low")
    try:
        llm_._create("classify", model="google/default", messages=[])
    finally:
        current_model.reset(token)
        current_effort.reset(effort)
    assert seen["model"] == "google/gemini-3.5-flash-lite"
    assert seen["extra_body"] == {"reasoning_effort": "low"}  # thinking level goes into the request body
    calls = client.get("/costs/calls", params={"limit": 1}).json()
    assert calls[0]["model"] == "google/gemini-3.5-flash-lite"  # cost is booked on the model actually used


def test_questions_are_answered_with_verified_quotes(client, tmp_path):
    d = _wait(client, _upload(client, tmp_path)["id"])

    ok = client.post(f"/documents/{d['id']}/ask", json={"question": "Wie hoch ist der Bruttobetrag?"})
    assert ok.status_code == 200
    assert ok.json()["type"] == "question" and ok.json()["data"]["quote_verified"] is True

    # A quote that is not in the document is marked as unverified (hallucination check)
    bad = client.post(f"/documents/{d['id']}/ask", json={"question": "erfundene Kündigungsfrist?"}).json()
    assert bad["data"]["quote_verified"] is False

    events = client.get(f"/documents/{d['id']}").json()["events"]
    assert [e["message"] for e in events if e["type"] == "question"] == [
        "Wie hoch ist der Bruttobetrag?", "erfundene Kündigungsfrist?"]  # in the audit log


def test_scanned_pdf_is_read_by_ocr(client, tmp_path):
    import base64

    from reportlab.pdfgen import canvas

    from app.pdf import extract_text, render_pages

    # An "image only" page: graphics, but no text layer – like a scanner produces
    scan = tmp_path / "scan.pdf"
    c = canvas.Canvas(str(scan))
    c.rect(50, 500, 300, 200, fill=1)
    c.save()
    assert extract_text(str(scan), 10_000).scanned_pages == [1]
    (page, png), = render_pages(str(scan), [1])
    assert page == 1 and base64.b64decode(png)[:8] == b"\x89PNG\r\n\x1a\n"  # a real PNG goes to the model

    files = {"file": ("scan.pdf", scan.read_bytes(), "application/pdf")}
    d = _wait(client, client.post("/documents", files=files).json()["id"])
    assert "ocr" in [e["type"] for e in d["events"]]
    assert d["doc_type"] == "invoice" and d["extracted"]["supplier_name"] == "Büro Schmidt GmbH"
    assert [p for p, _ in llm.get_llm().ocr_images] == [1]


def test_invoice_is_checked_against_its_contract(client):
    from app.crossref import contract_checks, related_documents
    from app.db import SessionLocal
    from app.models import Document

    with SessionLocal() as db:
        contract = Document(filename="vertrag.pdf", file_path="-", status="needs_review", doc_type="contract",
                            extracted={"counterparty": "CloudHost Rhein-Main GmbH", "contract_number": "WV-2026-014",
                                       "monthly_fee": 450.0, "start_date": "2026-11-01", "end_date": "2029-10-31",
                                       "auto_renewal": True})
        invoice = Document(filename="rechnung.pdf", file_path="-", status="processing", doc_type="invoice",
                           raw_text="CloudHost Rhein-Main GmbH – Wartungspauschale gemäß Vertrag WV-2026-014",
                           extracted={"supplier_name": "CloudHost Rhein-Main GmbH"})
        unrelated = Document(filename="server.pdf", file_path="-", status="processing", doc_type="invoice",
                             raw_text="CloudHost Rhein-Main GmbH – Managed Server Oktober",
                             extracted={"supplier_name": "CloudHost Rhein-Main GmbH"})
        db.add_all([contract, invoice, unrelated])
        db.commit()

        def check(doc, **kw):
            return contract_checks(db, doc, InvoiceData(supplier_name="CloudHost Rhein-Main GmbH", **kw))

        wrong = check(invoice, net_amount=495.0, invoice_date="2026-11-01")
        assert len(wrong) == 1 and "Vertrag WV-2026-014" in wrong[0] and "450,00 €" in wrong[0]
        assert check(invoice, net_amount=1350.0, invoice_date="2026-12-01") == []  # 3 months at once is fine
        assert any("vor Beginn" in r for r in check(invoice, net_amount=450.0, invoice_date="2026-10-15"))
        # No contract number in the text -> no comparison (same supplier alone is not enough)
        assert check(unrelated, net_amount=495.0, invoice_date="2026-11-01") == []

        # Links in both directions for the review page
        assert related_documents(db, invoice)[0]["contract_number"] == "WV-2026-014"
        assert [r["filename"] for r in related_documents(db, contract)] == ["rechnung.pdf"]


def test_request_timeout_scales_with_size():
    from app.llm import MIN_TIMEOUT_S, REQUEST_TIMEOUT_S, request_timeout

    small = [{"role": "user", "content": "x" * 2000}]
    large = [{"role": "user", "content": "x" * 120_000}]
    huge = [{"role": "user", "content": "x" * 2_000_000}]  # e.g. scanned page images
    assert MIN_TIMEOUT_S <= request_timeout(small) < 32  # a stalled small call is retried quickly
    assert 80 < request_timeout(large) < REQUEST_TIMEOUT_S
    assert request_timeout(huge) == REQUEST_TIMEOUT_S


def test_interrupted_eval_runs_are_marked(client):
    from app.db import SessionLocal
    from app.evals import mark_interrupted_runs
    from app.models import EvalRun

    with SessionLocal() as db:
        db.add(EvalRun(model="m", status="running", total_cases=3, done_cases=1))
        db.commit()
    mark_interrupted_runs()
    runs = client.get("/evals/runs").json()
    assert runs[0]["status"] == "failed" and "Neustart" in runs[0]["error"]


def _make_docx(path) -> None:
    from docx import Document as WordDocument

    d = WordDocument()
    d.add_heading("Angebot AN-2026-311", level=1)
    d.add_paragraph("Rhein-Neckar Systemhaus GmbH bietet der Beispiel Handels GmbH an:")
    t = d.add_table(rows=2, cols=3)
    for i, v in enumerate(["Pos", "Beschreibung", "Preis"]):
        t.rows[0].cells[i].text = v
    for i, v in enumerate(["1", "Notebook 14 Zoll", "1.290,00"]):
        t.rows[1].cells[i].text = v
    d.save(str(path))


def _make_xlsx(path) -> None:
    from datetime import date

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Bestellung"
    ws.append(["Bestellnummer", "BE-2026-077"])
    ws.append(["Datum", date(2026, 10, 20)])
    items = wb.create_sheet("Positionen")
    items.append(["Artikel", "Menge", "Einzelpreis"])
    items.append(["Monitor 27 Zoll", 10, 249.5])
    wb.save(str(path))


def test_word_and_excel_text_and_preview(tmp_path):
    from app.files import extract, kind_of, preview

    docx, xlsx = tmp_path / "angebot.docx", tmp_path / "bestellung.xlsx"
    _make_docx(docx)
    _make_xlsx(xlsx)
    assert (kind_of("a.PDF"), kind_of("b.docx"), kind_of("c.xlsx"), kind_of("d.doc")) == ("pdf", "docx", "xlsx", None)

    word = extract(str(docx), "docx", 400_000)
    assert "Angebot AN-2026-311" in word.text and "1 | Notebook 14 Zoll | 1.290,00" in word.text  # tables kept
    blocks = preview(str(docx), "docx")["blocks"]
    assert blocks[0] == {"type": "heading", "text": "Angebot AN-2026-311"} and blocks[-1]["type"] == "table"

    excel = extract(str(xlsx), "xlsx", 400_000)
    assert excel.page_count == 2  # one "page" per worksheet
    assert "[Seite 2]\nTabellenblatt „Positionen“" in excel.text
    assert "Datum | 2026-10-20" in excel.text and "Monitor 27 Zoll | 10 | 249.5" in excel.text  # ISO dates, plain numbers
    sheets = preview(str(xlsx), "xlsx")["sheets"]
    assert [s["name"] for s in sheets] == ["Bestellung", "Positionen"] and sheets[1]["rows"][1][0] == "Monitor 27 Zoll"


def test_upload_formats(client, tmp_path):
    docx = tmp_path / "angebot.docx"
    _make_docx(docx)
    files = {"file": ("angebot.docx", docx.read_bytes(),
                      "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
    d = _wait(client, client.post("/documents", files=files, data={"doc_type": "offer"}).json()["id"])
    assert d["file_kind"] == "docx" and d["status"] != "failed"
    assert "Abschnitten gelesen" in next(e["message"] for e in d["events"] if e["type"] == "text_extracted")
    assert client.get(f"/documents/{d['id']}/preview").json()["kind"] == "docx"
    assert client.get(f"/documents/{d['id']}/file").headers["content-disposition"].startswith("attachment")

    old = client.post("/documents", files={"file": ("alt.doc", b"x", "application/msword")})
    assert old.status_code == 415 and ".docx" in old.json()["detail"]
    assert client.post("/documents", files={"file": ("notiz.txt", b"x", "text/plain")}).status_code == 415


def test_monthly_cost_cap(client, monkeypatch):
    # The money cap: once this month's estimated cost reaches the limit, no more LLM calls
    from app.usage import UsageLimitReached, record_call, reserve_request

    monkeypatch.setattr("app.usage.settings.llm_monthly_cost_limit_usd", 0.01)
    monkeypatch.setattr("app.usage.settings.llm_price_input_per_m", 10.0)
    reserve_request()
    record_call("extract", "test-model", input_tokens=2000)  # 2000 * 10 / 1M = 0.02 $ > 0.01 $
    with pytest.raises(UsageLimitReached, match="Monatslimit"):
        reserve_request()
    u = client.get("/usage").json()
    assert u["month_cost_usd"] >= 0.02 and u["month_limit_usd"] == 0.01


def test_vertex_hosts_per_location(monkeypatch):
    from app import llm as llm_mod

    monkeypatch.setattr(llm_mod.settings, "vertex_project", "p")
    expected = {"global": "https://aiplatform.googleapis.com/",
                "eu": "https://aiplatform.eu.rep.googleapis.com/",  # EU multi-region (data stays in the EU)
                "europe-west3": "https://europe-west3-aiplatform.googleapis.com/"}
    for loc, host in expected.items():
        monkeypatch.setattr(llm_mod.settings, "vertex_location", loc)
        assert llm_mod.vertex_base_url().startswith(host + f"v1/projects/p/locations/{loc}/")


def test_password_hashing():
    from app.auth import hash_password, verify_password

    h = hash_password("geheimes-passwort-123")
    assert h.startswith("scrypt$") and "geheimes" not in h
    assert verify_password("geheimes-passwort-123", h) and not verify_password("falsch", h)
    assert hash_password("geheimes-passwort-123") != h  # random salt: same password, different hash


def test_login_required_and_logout(client):
    from app.main import app

    with TestClient(app) as anon:  # a second "browser" without a session
        assert anon.get("/health").status_code == 200  # public
        assert anon.get("/documents").status_code == 401
        assert anon.post("/auth/login", json={"email": "admin@test.de", "password": "falsch"}).status_code == 401
        # Unknown email gives the same answer – nobody can probe which accounts exist
        assert anon.post("/auth/login", json={"email": "gibts@nicht.de", "password": "x"}).json()["detail"] == \
            "E-Mail oder Passwort falsch."
        r = _login(anon, "Admin@Test.de")  # email is case-insensitive
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie
        assert anon.get("/auth/me").json()["role"] == "admin"
        anon.post("/auth/logout")
        assert anon.get("/documents").status_code == 401  # the session is gone on the server


def test_login_is_locked_after_failures(client):
    from app.main import app

    with TestClient(app) as anon:
        for _ in range(5):
            assert anon.post("/auth/login", json={"email": "admin@test.de", "password": "falsch"}).status_code == 401
        # Locked now – even the right password is refused for 15 minutes
        r = anon.post("/auth/login", json={"email": "admin@test.de", "password": PASSWORD})
        assert r.status_code == 429


def test_reviewer_role_and_audit_actor(client, tmp_path):
    from app.main import app

    _make_user("sachbearbeiter@test.de", "reviewer")
    with TestClient(app) as rev:
        _login(rev, "sachbearbeiter@test.de")
        d = _wait(rev, _upload(rev, tmp_path)["id"])  # reviewers can upload, review, approve …
        assert rev.post(f"/documents/{d['id']}/approve").status_code == 200
        events = rev.get(f"/documents/{d['id']}").json()["events"]
        approved = next(e for e in events if e["type"] == "approved")
        assert approved["actor"] == "Sachbearbeiter" and "Sachbearbeiter" in approved["message"]  # who approved
        assert next(e for e in events if e["type"] == "uploaded")["actor"] == "Sachbearbeiter"
        # … but not change configuration, delete documents or manage users
        rule = {"name": "x", "doc_type": "invoice", "field": "gross_amount", "operator": "gt", "value": "1"}
        assert rev.post("/rules", json=rule).status_code == 403
        assert rev.delete(f"/documents/{d['id']}").status_code == 403
        assert rev.get("/users").status_code == 403


def test_csrf_foreign_origin_is_rejected(client):
    rule = {"name": "x", "doc_type": "invoice", "field": "gross_amount", "operator": "gt", "value": "1"}
    assert client.post("/rules", json=rule, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post("/rules", json=rule, headers={"Origin": "http://localhost:3000"}).status_code == 201
    h = client.get("/documents").headers
    assert h["x-content-type-options"] == "nosniff" and h["cache-control"] == "no-store"


def test_user_management_rules(client):
    from app.main import app

    me = client.get("/auth/me").json()
    created = client.post("/users", json={"email": "neu@test.de", "name": "Neu", "role": "reviewer",
                                          "password": "noch-ein-langes-pw"})
    assert created.status_code == 201
    assert client.post("/users", json={"email": "kurz@test.de", "name": "K", "password": "kurz"}).status_code == 422
    # The last admin can't lock himself out
    assert client.patch(f"/users/{me['id']}", json={"active": False}).status_code == 409
    # Deactivating a user ends their sessions immediately
    with TestClient(app) as other:
        _login(other, "neu@test.de", "noch-ein-langes-pw")
        client.patch(f"/users/{created.json()['id']}", json={"active": False})
        assert other.get("/documents").status_code == 401


def test_password_change_logs_out_other_devices(client):
    from app.main import app

    with TestClient(app) as laptop:
        _login(laptop, "admin@test.de")
        assert client.post("/auth/password", json={"current_password": "falsch", "new_password": "x" * 12}).status_code == 400
        assert client.post("/auth/password", json={"current_password": PASSWORD,
                                                   "new_password": "ganz-neues-passwort"}).status_code == 204
        assert laptop.get("/documents").status_code == 401  # the other device is logged out
        assert client.get("/documents").status_code == 200  # this one stays logged in


def test_first_admin_from_env(monkeypatch, caplog):
    from app.auth import seed_admin
    from app.db import Base, SessionLocal, engine
    from app.models import User

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        monkeypatch.setattr("app.auth.settings.admin_email", None)
        seed_admin(db)
        assert "ADMIN_EMAIL und ADMIN_PASSWORD" in caplog.text  # no user -> a clear warning, not silence
        monkeypatch.setattr("app.auth.settings.admin_email", "Chef@Firma.de")
        monkeypatch.setattr("app.auth.settings.admin_password", "zu-kurz")
        seed_admin(db)
        assert db.query(User).count() == 0  # too short -> refused
        monkeypatch.setattr("app.auth.settings.admin_password", "lang-genug-123")
        seed_admin(db)
        admin = db.query(User).one()
        assert admin.email == "chef@firma.de" and admin.role == "admin"


# --- Public demo (trial.py) and files kept in Postgres (storage.py) ---------------------------

@pytest.fixture()
def demo(client, monkeypatch):
    """A demo login with tiny limits; the TestClient is switched to that user."""
    from app import trial
    from app.config import settings
    from app.db import SessionLocal

    monkeypatch.setattr(settings, "demo_email", "Demo@Test.de")
    monkeypatch.setattr(settings, "demo_password", PASSWORD)
    monkeypatch.setattr(settings, "demo_document_limit", 2)
    monkeypatch.setattr(settings, "demo_question_limit", 1)
    with SessionLocal() as db:
        trial.seed_demo_user(db)
    _login(client, "demo@test.de")
    return client


def test_demo_user_is_limited(demo, tmp_path):
    assert demo.get("/trial").json() == {"active": True, "documents_used": 0, "documents_limit": 2,
                                         "questions_used": 0, "questions_limit": 1}
    first = _upload(demo, tmp_path)
    _upload(demo, tmp_path)
    r = demo.post("/documents", files={"file": ("doc.pdf", b"%PDF-1.4", "application/pdf")})
    assert r.status_code == 403 and "Limit erreicht" in r.json()["detail"]
    # a re-run also needs the AI, so it is refused too
    _wait(demo, first["id"])
    assert demo.post(f"/documents/{first['id']}/reprocess").status_code == 403
    assert demo.get("/trial").json()["documents_used"] == 2

    assert demo.post(f"/documents/{first['id']}/ask", json={"question": "Wie hoch ist der Betrag?"}).status_code == 200
    assert demo.post(f"/documents/{first['id']}/ask", json={"question": "Und die Steuer?"}).status_code == 403


def test_demo_password_cannot_be_changed(demo):
    r = demo.post("/auth/password", json={"current_password": PASSWORD, "new_password": "ein-ganz-neues-passwort"})
    assert r.status_code == 403


def test_normal_users_have_no_limit(client, tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "demo_email", "demo@test.de")
    monkeypatch.setattr(settings, "demo_document_limit", 0)
    assert client.get("/trial").json() == {"active": False}
    assert _upload(client, tmp_path)["status"] == "uploaded"  # the admin is not the demo user


def test_file_is_restored_from_postgres(client, tmp_path, monkeypatch):
    # Free hosting wipes the disk on restart; the PDF must still be viewable and processable.
    import os

    from app.config import settings

    monkeypatch.setattr(settings, "store_files_in_db", True)
    doc = _wait(client, _upload(client, tmp_path)["id"])
    from app.db import SessionLocal
    from app.models import Document

    with SessionLocal() as db:
        path = db.get(Document, doc["id"]).file_path
    os.remove(path)  # "restart"
    r = client.get(f"/documents/{doc['id']}/file")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    os.remove(path)
    assert _wait(client, client.post(f"/documents/{doc['id']}/reprocess").json()["id"])["status"] != "failed"


def test_hosted_database_urls_get_the_psycopg_driver():
    from app.config import Settings

    assert Settings(database_url="postgres://u:p@h/db").database_url == "postgresql+psycopg://u:p@h/db"
    assert Settings(database_url="postgresql://u:p@h/db?sslmode=require").database_url.startswith("postgresql+psycopg://")


def test_admin_sets_limits_for_invited_users(client, tmp_path):
    from app.main import app

    # Invite-only: the admin creates a test account with limits
    created = client.post("/users", json={"email": "tester@firma.de", "name": "Tester", "role": "reviewer",
                                          "password": "test-passwort-123", "document_limit": 1, "question_limit": 0})
    assert created.status_code == 201
    u = created.json()
    assert (u["document_limit"], u["question_limit"], u["documents_used"]) == (1, 0, 0)

    with TestClient(app) as tester:
        _login(tester, "tester@firma.de", "test-passwort-123")
        assert tester.get("/trial").json()["documents_limit"] == 1
        d = _wait(tester, _upload(tester, tmp_path)["id"])
        assert tester.post("/documents", files={"file": ("x.pdf", b"%PDF", "application/pdf")}).status_code == 403
        assert tester.post(f"/documents/{d['id']}/ask", json={"question": "Wie hoch?"}).status_code == 403
        # Test accounts can't change their own password, and can't manage users
        assert tester.post("/auth/password", json={"current_password": "test-passwort-123",
                                                   "new_password": "ein-anderes-pw-12"}).status_code == 403
        assert tester.get("/users").status_code == 403

        # The admin sees the usage, raises the limit and resets the counter
        listed = next(x for x in client.get("/users").json() if x["email"] == "tester@firma.de")
        assert listed["documents_used"] == 1
        client.patch(f"/users/{u['id']}", json={"document_limit": 3, "reset_usage": True})
        assert tester.get("/trial").json()["documents_used"] == 0
        # Sending null removes a limit; fields that aren't sent stay as they are
        r = client.patch(f"/users/{u['id']}", json={"question_limit": None}).json()
        assert (r["document_limit"], r["question_limit"]) == (3, None)
        # Negative limits are rejected
        assert client.patch(f"/users/{u['id']}", json={"document_limit": -1}).status_code == 422
