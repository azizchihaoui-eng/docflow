"""Thin wrapper around an OpenAI-compatible chat API.

Works with OpenAI and with Google Gemini (via its OpenAI-compatible endpoint),
so the provider can be switched with environment variables only.
"""

import json
import logging
import re
import time
from contextvars import ContextVar
from typing import Any, Protocol

from openai import OpenAI, RateLimitError
from pydantic import BaseModel, Field, ValidationError

from .config import settings
from .doctypes import OTHER, DocTypeIn, FieldDef, build_model
from .schemas import InvoiceData
from .usage import record_call, reserve_request

log = logging.getLogger("docflow.llm")

# Let one thread use a different model / thinking level than configured (the evaluation compares them).
current_model: ContextVar[str | None] = ContextVar("current_model", default=None)
current_effort: ContextVar[str | None] = ContextVar("current_effort", default=None)

# A document is processed in a background worker, so waiting a minute is fine.
RATE_LIMIT_RETRIES = 5
# The SDK default is 10 minutes. A hanging request should be cancelled and retried
# instead of blocking one of the two workers.
# Measured on Vertex: most calls answer in 2-10 s, but some stall for ~2 minutes – the
# retry then answers in seconds. So small requests get a short timeout, big ones
# (long documents, scanned page images) up to REQUEST_TIMEOUT_S.
REQUEST_TIMEOUT_S = 180
MIN_TIMEOUT_S = 30
# How often the SDK retries a timeout / connection error / 5xx (with backoff). The SDK default
# of 2 was not enough: on 24 Oct Vertex stalled three times in a row for several documents.
TIMEOUT_RETRIES = 4


def request_timeout(messages: list[dict]) -> float:
    """30 s + 1 s per 2,000 characters of request (images count by their base64 size)."""
    size = len(json.dumps(messages, ensure_ascii=False))
    return min(REQUEST_TIMEOUT_S, MIN_TIMEOUT_S + size / 2000)

EXTRACTION_PROMPT = """You extract data from business documents (German or English).
Return ONLY a JSON object with exactly these keys:
document_type ("invoice" | "credit_note" | "delivery_note" | "other"),
supplier_name, supplier_vat_id, supplier_iban, invoice_number,
invoice_date (YYYY-MM-DD), due_date (YYYY-MM-DD), currency (ISO code),
net_amount, vat_rate (percent number, e.g. 19), vat_amount, gross_amount,
line_items (list of {description, quantity, unit_price, total}),
confidence (0-1, how sure you are overall).
Rules: numbers use a dot as decimal separator and no thousands separator.
Use null for anything not in the document. Never invent values.
The supplier is the company that ISSUED the document, not the recipient."""

CLASSIFY_PROMPT = """You sort incoming business documents (German or English) into types.
Available types (key: description):
{types}
Return ONLY a JSON object: {{"doc_type": <one key from the list, or "other">,
"confidence": <0-1>, "reason": <one short sentence in German>}}"""

FIELDS_PROMPT = """You extract data from a business document of type "{name}" (German or English).
Return ONLY a JSON object with exactly these keys:
{fields}
confidence (number 0-1, how sure you are overall),
sources (object: for every field you filled, the page number where you found it).
The text marks pages with [Seite N]; read ALL pages, values can be anywhere.
Rules: numbers use a dot as decimal separator and no thousands separator.
Dates as YYYY-MM-DD. Lists are JSON arrays of short strings. Booleans are true/false.
Use null (or [] for lists) for anything not in the document. Never invent values."""

SUGGEST_PROMPT = """You design extraction schemas for business documents of German companies.
The user describes in German what information they need; sometimes a sample document is attached.
Return ONLY a JSON object:
{"name": <short German name of the document type>,
 "description": <one German sentence how to recognise this type of document>,
 "fields": [{"key", "label", "type", "description", "required", "role"}, ...]}
Rules for fields (3 to 25 fields, cover everything the user asked for):
- key: snake_case ASCII, starts with a letter, max 50 chars; never "confidence" or "sources"
- label: short German label
- type: "text" | "number" | "date" | "boolean" | "list" – use "list" when there can be several
  values (e.g. all parties, all notice periods), "number" for amounts/durations, "date" for dates
- description: short German hint for the extraction model (unit, what exactly to take)
- required: true only for fields every document of this type must contain
- role: at most one field each for "partner" (main counterparty), "reference" (document
  number or title), "amount" (main amount, number), "date" (main date, date); otherwise null"""

ASK_PROMPT = """You answer questions about ONE business document (German or English).
Use ONLY the document text below – no outside knowledge, no assumptions.
The text marks pages with [Seite N].
Return ONLY a JSON object:
{"found": <true if the document answers the question, else false>,
 "answer": <short answer in German; if not found, say so briefly>,
 "pages": [<page numbers the answer is based on>],
 "quote": <the most relevant passage, copied WORD FOR WORD from the document, max. 300 characters;
           empty string if not found>}"""


OCR_PROMPT = """These images are scanned pages of one business document (German or English).
Transcribe ALL text of every page exactly as written – keep numbers, dates, IBANs and
amounts character for character; keep the reading order (top to bottom, left to right).
Do not summarise, translate or correct anything.
Return ONLY a JSON object: {"pages": [{"page": <page number as given>, "text": <full text>}]}"""


class OcrPage(BaseModel):
    page: int
    text: str


class OcrResult(BaseModel):
    pages: list[OcrPage]


class DocumentAnswer(BaseModel):
    found: bool
    answer: str = Field(min_length=1, max_length=2000)
    pages: list[int] = []
    quote: str = Field("", max_length=600)


# The sample document only needs to show which information exists; its beginning is enough.
SUGGEST_SAMPLE_CHARS = 20_000

# The classifier only needs the beginning of a document; this keeps the call cheap.
CLASSIFY_CHARS = 4000


class Classification(BaseModel):
    doc_type: str
    confidence: float = Field(ge=0, le=1)
    reason: str = ""


class LLM(Protocol):
    def extract(self, text: str) -> InvoiceData: ...
    def classify(self, text: str, types: list[tuple[str, str]]) -> Classification: ...
    def extract_fields(self, text: str, type_name: str, fields: list[FieldDef]) -> dict: ...
    def suggest_schema(self, description: str, sample_text: str = "") -> DocTypeIn: ...
    def ask(self, text: str, question: str) -> DocumentAnswer: ...
    def ocr(self, images: list[tuple[int, str]]) -> dict[int, str]: ...
    def chat(self, messages: list[dict], tools: list[dict]) -> Any: ...


class OpenAICompatibleLLM:
    _vertex_creds = None  # only set when VERTEX_PROJECT is configured

    def __init__(self) -> None:
        self.model = settings.llm_model
        if settings.vertex_project:
            # Vertex AI (Google Cloud): billed via the Cloud billing account, so Cloud credits apply.
            # It speaks the same OpenAI protocol, but authenticates with short-lived
            # service-account tokens instead of a fixed API key (see _refresh_vertex_token).
            import google.auth

            self._vertex_creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            self.client = OpenAI(
                api_key="set-per-request",
                base_url=vertex_base_url(),
                timeout=REQUEST_TIMEOUT_S,
                max_retries=TIMEOUT_RETRIES,
                # With a personal (gcloud) login Google needs to know which project pays.
                default_headers={"x-goog-user-project": settings.vertex_project},
            )
            return
        if not settings.llm_api_key:
            raise RuntimeError("LLM_API_KEY is not set")
        self.client = OpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url or None,
                             timeout=REQUEST_TIMEOUT_S, max_retries=TIMEOUT_RETRIES)

    def _refresh_vertex_token(self) -> None:
        # Tokens live ~1 hour; refresh only when needed. The OpenAI client reads
        # api_key on every request, so swapping it here is enough.
        if not self._vertex_creds.valid:
            from google.auth.transport.requests import Request

            self._vertex_creds.refresh(Request())
        self.client.api_key = self._vertex_creds.token

    def extract(self, text: str) -> InvoiceData:
        return self._json("extract", EXTRACTION_PROMPT, f"Document text:\n\n{text}", InvoiceData)

    def classify(self, text: str, types: list[tuple[str, str]]) -> Classification:
        """types: (key, description) pairs. An unknown key from the model becomes 'other'."""
        prompt = CLASSIFY_PROMPT.format(types="\n".join(f"- {k}: {d}" for k, d in types))
        result = self._json("classify", prompt, f"Document text (beginning):\n\n{text[:CLASSIFY_CHARS]}", Classification)
        if result.doc_type not in {k for k, _ in types}:
            result.doc_type = OTHER
        return result

    def extract_fields(self, text: str, type_name: str, fields: list[FieldDef]) -> dict:
        """Generic extraction for any document type, validated by a model built from its fields."""
        lines = "\n".join(
            f"{f.key} ({f.type}{', required' if f.required else ''}): {f.label}"
            + (f" – {f.description}" if f.description else "")
            for f in fields
        )
        prompt = FIELDS_PROMPT.format(name=type_name, fields=lines)
        return self._json("extract_fields", prompt, f"Document text:\n\n{text}", build_model(fields)).model_dump()

    def ocr(self, images: list[tuple[int, str]]) -> dict[int, str]:
        """Text of scanned pages via the vision model. images: (page number, PNG base64)."""
        content: list[dict] = []
        for page, b64 in images:
            content.append({"type": "text", "text": f"Seite {page}:"})
            content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})
        result = self._json("ocr", OCR_PROMPT, content, OcrResult)
        return {p.page: p.text for p in result.pages}

    def ask(self, text: str, question: str) -> DocumentAnswer:
        """Question about one document, answered only from its text, with page and verbatim quote."""
        return self._json("ask", ASK_PROMPT, f"Frage: {question}\n\nDokument:\n{text}", DocumentAnswer)

    def suggest_schema(self, description: str, sample_text: str = "") -> DocTypeIn:
        """Draft a document type from a plain-language description (+ optional sample document).
        Validated like a hand-made type – the user still reviews it before saving."""
        user = f"Was der Nutzer extrahieren möchte:\n{description}"
        if sample_text:
            user += f"\n\nBeispieldokument (Anfang):\n{sample_text[:SUGGEST_SAMPLE_CHARS]}"
        return self._json("suggest_schema", SUGGEST_PROMPT, user, DocTypeIn)

    def _json(self, purpose: str, system: str, user: str | list[dict], schema: type[BaseModel]):
        # user: plain text, or content parts (text + images) for the vision model
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        # Up to 2 attempts: if the JSON does not match the schema, we send the
        # validation error back to the model so it can correct itself.
        last_error: Exception | None = None
        for _ in range(2):
            resp = self._create(
                purpose,
                model=self.model,
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0,
            )
            content = resp.choices[0].message.content or "{}"
            try:
                return schema.model_validate(json.loads(content))
            except (ValidationError, json.JSONDecodeError) as e:
                last_error = e
                messages.append({"role": "assistant", "content": content})
                messages.append(
                    {"role": "user", "content": f"Your JSON was invalid: {e}. Return corrected JSON only."}
                )
        raise ValueError(f"LLM returned invalid data twice: {last_error}")

    def chat(self, messages: list[dict], tools: list[dict]):
        resp = self._create("agent", model=self.model, messages=messages, tools=tools, temperature=0)
        return resp.choices[0].message

    def _create(self, purpose: str, **kwargs):
        """chat.completions.create with cost tracking and patience for rate limits (429).
        Free tiers allow only a few requests per minute, so we wait as long as the
        provider asks ("retry in 14s") instead of failing the whole document.
        Every attempt is logged (usage.record_call) – failed ones cost time, sometimes money."""
        kwargs["model"] = current_model.get() or kwargs["model"]
        effort = current_effort.get() or settings.llm_reasoning_effort
        if effort:  # not a named argument in every SDK version, so it goes into the request body
            kwargs["extra_body"] = {**kwargs.get("extra_body", {}), "reasoning_effort": effort}
        kwargs["timeout"] = request_timeout(kwargs["messages"])
        for attempt in range(RATE_LIMIT_RETRIES + 1):
            reserve_request()  # raises when the daily cost brake is reached
            if self._vertex_creds is not None:
                self._refresh_vertex_token()
            started = time.monotonic()
            try:
                resp = self.client.chat.completions.create(**kwargs)
                record_call(purpose, kwargs["model"], *token_counts(resp.usage),
                            latency_ms=int((time.monotonic() - started) * 1000))
                return resp
            except Exception as e:
                record_call(purpose, kwargs["model"], latency_ms=int((time.monotonic() - started) * 1000),
                            error=f"{type(e).__name__}: {e}")
                if not isinstance(e, RateLimitError):
                    raise
                # A daily quota won't reset in a minute – waiting would only block a worker.
                if "PerDay" in str(e):
                    raise RuntimeError("Tageslimit der KI-API erreicht – morgen erneut versuchen "
                                       "oder Abrechnung für den API-Key aktivieren.") from e
                if attempt == RATE_LIMIT_RETRIES:
                    raise
                delay = retry_delay_seconds(str(e))
                log.warning("LLM rate limit hit, waiting %.0fs (attempt %d)", delay, attempt + 1)
                time.sleep(delay)


def token_counts(usage) -> tuple[int, int, int]:
    """(input, visible output, thinking) from an OpenAI-style usage object. Gemini reports the
    thinking separately in completion_tokens_details.reasoning_tokens, billed as output."""
    if usage is None:
        return 0, 0, 0
    details = getattr(usage, "completion_tokens_details", None)
    reasoning = (getattr(details, "reasoning_tokens", None) or 0) if details else 0
    return usage.prompt_tokens or 0, usage.completion_tokens or 0, reasoning


def vertex_base_url() -> str:
    """Vertex AI's OpenAI-compatible endpoint. The host depends on the location:
    - "global":     any Google data centre (aiplatform.googleapis.com)
    - "eu" / "us":  multi-region, processing stays inside the EU / US (aiplatform.eu.rep.googleapis.com)
    - a region like "europe-west3" (Frankfurt): only that region – but not every model is offered there"""
    loc = settings.vertex_location
    if loc == "global":
        host = "aiplatform.googleapis.com"
    elif loc in ("eu", "us"):
        host = f"aiplatform.{loc}.rep.googleapis.com"
    else:
        host = f"{loc}-aiplatform.googleapis.com"
    return f"https://{host}/v1/projects/{settings.vertex_project}/locations/{loc}/endpoints/openapi"


def retry_delay_seconds(error_text: str, default: float = 20.0, maximum: float = 65.0) -> float:
    """Read the wait time the provider suggests, e.g. Gemini's 'Please retry in 14.2s'."""
    m = re.search(r"retry in ([\d.]+)\s*s", error_text, re.IGNORECASE)
    delay = float(m.group(1)) + 1 if m else default
    return min(delay, maximum)


_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = OpenAICompatibleLLM()
    return _llm


def set_llm(llm: LLM) -> None:
    """Used by tests to plug in a fake model."""
    global _llm
    _llm = llm
