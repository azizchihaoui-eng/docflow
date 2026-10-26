# DocFlow – AI document inbox (interview demo project)

> Brief for Claude Code working in this repo. Read this fully before changing anything.

## Why this project exists

Aziz Arrahmen Chihaoui (junior full-stack developer, B.Sc. Informatik, Hochschule Darmstadt,
working student at ISTARI.AI) has a **technical interview on Thursday 22 Oct 2026** with
**hiko systems GmbH (Darmstadt)** for the role *Software Engineer (m/w/d) – AI & Business Solutions*.

The job ad asks for:
- backend systems for client projects: APIs, integrations, custom **automation**
- **AI features for processing and analysing documents**, and passing the information on
- concept → development → **production operation**, architecture decisions
- stack: Go, **Next.js, TypeScript, Tailwind CSS**, **Ubuntu, Docker, PostgreSQL**, AI experience
- hiko's core business: IT infrastructure, IT security, **Microsoft 365**, digital transformation for SMEs

DocFlow is a small but production-minded demo that matches that ad almost 1:1.
We deliberately use **Python/FastAPI instead of Go** (Aziz knows Python; 4 days is too short
to learn Go). Keep the architecture language-agnostic so it is easy to say
"this would port to Go".

**Deadline: working demo by Wednesday evening, 21 Oct 2026.** On 18 Oct Aziz decided to widen
the scope from invoices to configurable document types (see below); Mon–Wed are for polishing,
README and demo rehearsal, not for more features. Prefer a polished, reliable core over
half-finished features.

## What the product does

A small company uploads incoming **PDFs, Word (.docx) and Excel (.xlsx) files** – invoices, contracts,
tenders, quotes, orders, customer requests or **custom document types defined in the UI**. The system:

0. before uploading, the user decides **what to extract**: let the AI pick a schema, pick one,
   or **describe the need in plain German** – the **schema assistant** (LLM, optional sample PDF)
   drafts a schema, the user edits and saves it
1. reads the text of **all pages** (`files.py`: `pdfplumber`, `python-docx` incl. tables, `openpyxl`
   with one "page" per worksheet), each prefixed with `[Seite N]`; documents
   over `MAX_DOCUMENT_CHARS` (~100+ pages) are cut at a page boundary and flagged – never silently.
   **Scanned pages** (no text layer) are rendered as images and read by the vision model (OCR, batches of 4)
2. determines the **document type**: picked at upload, or **classified by the LLM**
   (with confidence and a German reason; < 70 % confidence → needs review)
3. lets an **LLM extract structured data with that type's schema**, validated by Pydantic,
   with one automatic retry where the validation error is sent back to the model.
   - invoices: hand-written `InvoiceData` schema
   - all other types: a Pydantic model **built at runtime from the type's field definitions**
     (`doctypes.build_model`) – a schema is data, not code. The model also returns the
     **source page** per field; the review form links each value to its page in the PDF
4. checks the result:
   - **invoices**: a **checking agent** (LLM + tool calling) with `find_supplier`
     (master data + IBAN comparison), `check_duplicate`, `validate_amounts`, `validate_iban`
     (mod-97), `find_contract`, `flag_for_review`, then **guardrails in code** (amounts, duplicates,
     IBAN checksum, IBAN differs from master data = classic invoice fraud, unknown supplier, low confidence,
     and the **cross-document check** `crossref.py`: an invoice that names a known contract number
     must match its monthly fee / term).
     Principle: *the LLM decides what to check, deterministic code decides the result,
     and guardrails catch anything the model missed.*
   - **other types**: deterministic checks in code (required fields, confidence, type unknown)
   - **all types**: user-defined **Prüfregeln** per type (e.g. contract term > 24 months,
     tender deadline in < 14 days – date fields compare as "days until")
5. sets status `ready` (no problems) or `needs_review` (with German reasons)
6. a human reviews in the UI (PDF next to the fields; the form is generated from the schema),
   can correct fields (→ re-check only) or change the type (→ full re-run), then **approves**
7. **automation on approval**: row appended to a per-type CSV export (`;`-separated; invoices
   go to `approved_invoices.csv` for accounting import) and optional `POST` to `WEBHOOK_URL`
   (n8n / Power Automate / ERP) with `doc_type` in the payload

Every step is written to an **audit log** (`events` table) – shown as a timeline in the UI.
Every LLM call is written to `llm_calls` (purpose, model, input / thinking / output tokens, latency,
estimated cost from `LLM_PRICE_*` in .env) – shown on the **KI-Kosten** page and per document.
The **Übersicht** dashboard shows KPIs (open reviews, share without findings, median processing time, cost).
**Fragen an das Dokument**: answers only from the document, with page and a verbatim quote that the
code verifies against the text (unverifiable quote = warning) – logged as `question` events.
**Qualität** (evals.py): a golden set (`samples/eval/cases.json`, 12 cases) runs through the real
pipeline per model + thinking level; fields / type / status / findings / source pages are scored in code.

Status flow: `uploaded → processing → ready | needs_review → approved` (or `failed`).

**Security** (`auth.py`, decided 18 Oct): login/logout with server-side sessions (HttpOnly,
SameSite=Lax cookie; only the token's SHA-256 in the DB; 12 h), scrypt password hashes, 5 failed
logins → 15 min lock, roles `admin` (users, schemas, rules, master data, evals, deleting) and
`reviewer` (upload, review, correct, approve, ask), the user's name on every human audit event
(`events.actor`), CSRF protection via Origin check, security headers in API and frontend, first
admin from `ADMIN_EMAIL`/`ADMIN_PASSWORD` in .env. **Invite only** (no sign-up); optional per-user
limits of documents / questions for test accounts (`trial.py`). Online demo: Cloud Run + Cloud SQL, see `DEPLOY.md`. LLM calls go to Vertex AI **EU multi-region**
(`VERTEX_LOCATION=eu`, `aiplatform.eu.rep.googleapis.com`) – data is processed only in the EU.

## Current state (done and tested)

```
docflow/
├── CLAUDE.md
├── docker-compose.yml        # postgres + api + frontend, all ports bound to 127.0.0.1
├── .env.example              # LLM config (OpenAI / Gemini key / Vertex AI), WEBHOOK_URL, CORS_ORIGINS
├── backend/
│   ├── app/
│   │   ├── main.py        # FastAPI routes, security middleware, lifespan (create tables, seed, requeue)
│   │   ├── auth.py        # passwords (scrypt), sessions, roles, login lockout, first admin
│   │   ├── config.py      # pydantic-settings, all config from env
│   │   ├── db.py          # SQLAlchemy engine/session
│   │   ├── models.py      # Supplier, DocType, Rule, Document, Event, LlmCall, LlmUsage, EvalRun/Result,
│   │   │                  #   User, UserSession + DocStatus enum
│   │   ├── schemas.py     # InvoiceData (invoice schema), API DTOs
│   │   ├── doctypes.py    # FieldDef/DocTypeIn, built-in types, build_model(), list roles
│   │   ├── files.py       # supported formats (PDF/Word/Excel): text extraction + preview data
│   │   ├── pdf.py         # pdfplumber text extraction per page + page rendering for OCR
│   │   ├── llm.py         # OpenAI-compatible client (OpenAI, Gemini, Vertex AI):
│   │   │                  #   extract() invoice, classify(), extract_fields(), chat()
│   │   ├── tools.py       # invoice agent tools + JSON tool specs
│   │   ├── agent.py       # invoice agent loop (max 8 steps) + guardrails
│   │   ├── rules.py       # Prüfregeln: field catalogue per type, validation, evaluation
│   │   ├── pipeline.py    # worker: type → extraction → checks; ThreadPoolExecutor(max_workers=2)
│   │   ├── automation.py  # per-type CSV export + webhook on approval
│   │   ├── usage.py       # LLM call log (record_call, current_document) + cost brake (daily request/token limits)
│   │   ├── stats.py       # read-only aggregates for the overview dashboard and the cost page
│   │   ├── evals.py       # golden-set evaluation: run in a thread, score in code, compare models
│   │   ├── crossref.py    # invoice <-> contract: linking by contract number + comparison
│   │   ├── events.py      # audit log helper
│   │   └── seed.py        # demo suppliers, built-in doc types (code-owned), demo rules per type
│   └── tests/test_pipeline.py   # e2e tests with a FakeLLM (50 tests, pass on SQLite AND a fresh Postgres)
├── frontend/              # Next.js 15 + TS + Tailwind 4, German UI
│   ├── app/layout.tsx            # AppShell: login required, Sidebar (navigation, usage, user, logout)
│   ├── app/login/, app/account/  # login page, own account (change password)
│   ├── app/users/                # user management (admins)
│   ├── lib/auth.tsx              # AuthProvider / useAuth (user, isAdmin, logout)
│   ├── app/page.tsx              # Übersicht: KPI tiles, uploads per day, status, top review reasons
│   ├── app/documents/page.tsx    # Dokumente: upload (1. what to extract, 2. PDFs), filters, table, bulk bar
│   ├── app/costs/                # KI-Kosten: KPIs, cost per day, token split, by step/type/model, calls
│   ├── app/quality/              # Qualität: start eval runs, model comparison, per-case results
│   ├── components/AskBox.tsx     # "Frage an das Dokument" on the review page
│   ├── components/DocPreview.tsx # Word/Excel preview (browsers can't show them in an iframe)
│   ├── components/ui.tsx         # PageHeader, Card, StatTile, BarList, ColumnChart, StackedBar
│   ├── components/SchemaEditor.tsx  # schema editor + AI schema assistant (upload page and /types)
│   ├── app/documents/[id]/       # Prüfen: PDF | type selector + form (invoice or generic) | timeline
│   ├── app/types/                # Dokumenttypen: list, schema details, editor, copy built-in as template
│   ├── app/rules/                # Prüfregeln per document type
│   └── app/suppliers/            # master data
└── samples/               # generate_samples.py + 11 PDFs (01–05 invoices, 06 contract, 07 tender,
                           #   08 request, 09 29-page agreement, 10 scanned invoice, 11 invoice vs. contract 06,
                           #   12 Word offer, 13 Excel purchase order)
                           #   + eval/cases.json (golden set)
```

### API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | health check |
| POST | `/documents` | multipart upload (`file`: .pdf/.docx/.xlsx, optional `doc_type`, default `auto`), max 20 MB |
| GET | `/documents/{id}/preview` | Word/Excel content as structured data for the review page |
| GET | `/documents?status=` | list (newest first), generic columns partner/reference/amount/doc_date |
| GET | `/documents/{id}` | detail incl. `extracted`, `review_reasons`, `agent_summary`, `events` |
| GET | `/documents/{id}/file` | the original PDF, served inline (for an `<iframe>`) |
| PATCH | `/documents/{id}` | `{"extracted": {...}}` correction (validated against the type's schema, re-check) or `{"doc_type": "..."}` (full re-run) |
| POST | `/documents/{id}/approve` | only from `ready`/`needs_review`; runs automation |
| POST | `/documents/{id}/reprocess` | full re-run |
| DELETE | `/documents/{id}` | delete doc + file |
| GET/POST/PUT/DELETE | `/doc-types[/{key}]` | document types; built-ins are read-only, types in use can't be deleted |
| POST | `/doc-types/suggest` | schema assistant: multipart `description` + optional `file` (sample PDF) → draft, not saved |
| GET | `/rules/options?doc_type=` | field + operator catalogue for one type |
| GET/POST/PATCH/DELETE | `/rules[/{id}]` | Prüfregeln |
| GET | `/exports/{doc_type}.csv` | approval export of one type |
| GET | `/usage` | today's LLM requests/tokens vs. the cost brake (both have a daily limit), model, provider |
| GET | `/stats/overview` | KPIs for the overview dashboard |
| GET | `/costs/summary?days=` | LLM costs: totals, per day, by purpose / model / doc type, top documents |
| GET | `/costs/calls?limit=&document_id=` | individual LLM calls |
| POST | `/documents/{id}/ask` | `{"question"}` → answer with pages + verified quote (stored as event) |
| GET | `/evals/setup` | golden set + comparable models / thinking levels |
| GET/POST | `/evals/runs` | list / start (`{"model", "reasoning_effort"}`) an evaluation run |
| GET | `/evals/runs/{id}` | run with per-case scores |
| GET/POST | `/suppliers` | master data |
| POST | `/auth/login`, `/auth/logout` | session cookie; login is the only route (besides `/health`) without auth |
| GET/POST | `/auth/me`, `/auth/password` | current user, change own password (logs out other devices) |
| GET/POST/PATCH | `/users[/{id}]` | user management (admin): create, role, deactivate, reset password |

Interactive docs: http://localhost:8000/docs

### Run

```bash
cp .env.example .env          # configure the LLM (see .env.example)
docker compose up --build     # postgres :5432, api :8000, frontend :3000 (localhost only)
```

Tests (no API key, no Postgres needed):
```bash
cd backend
pip install -r requirements.txt
DATABASE_URL=sqlite:///./test.db pytest -q        # PowerShell: $env:DATABASE_URL="sqlite:///./test.db"; pytest -q
```

No migration tool: `create_all` only creates missing tables. When adding columns to an
existing table, add them to the dev database by hand (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`)
or reset the volume (`docker compose down -v`).

## Next steps (in this order)

1. **README.md** – short, for the interviewers: what it does, architecture diagram (Mermaid:
   Browser → Next.js → FastAPI → worker pool → LLM / Postgres → CSV / webhook), how to run,
   design decisions (see below), and "what I would do next".
2. `git init` + clean first commit (never commit `.env`, secrets, `data/`).
3. Demo rehearsal with all 8 samples; fix whatever looks rough in the UI.

Ideas for "what I would do next" (talk about them, don't build them before Thursday):
- pull documents from a **Microsoft 365 / Outlook mailbox via Microsoft Graph API**,
  push approved data to the client's ERP / DATEV
- login via **Microsoft Entra ID (SSO)** before any deployment
- OCR fallback for scanned PDFs (`pytesseract` + `pdf2image`)
- Server-Sent Events instead of polling; Alembic migrations instead of `create_all`
- a real spending stop via budget → Pub/Sub → function that disables billing
- per-type agents with tools (e.g. contract: compare with a contract register)
- deploy on a small Ubuntu VPS with Docker + Caddy (HTTPS)

## Design decisions (Aziz must be able to explain these in the interview)

- **Structured output + Pydantic validation**: AI output is never used unchecked –
  also for custom types, whose Pydantic model is generated from the schema at runtime.
- **Schemas are data, not code**: a new customer use case is a new document type in the UI –
  drafted by the schema assistant from a plain-language description, reviewed by a human.
  Built-in types are code-owned (re-seeded on start), custom types belong to the user.
- **Long documents**: all pages are read with page markers, the AI cites the source page per
  field, and anything cut off for length is flagged – silent data loss is the worst failure mode.
- **Agent with tools, but guardrails in code**: the LLM plans the checks; results are
  deterministic; critical checks always run even if the model forgets them
  (the test proves this: the fake agent never calls `check_duplicate`, the guardrail still catches it).
- **Deep where it matters**: invoices (money leaves the company) get the full agent;
  other types get schema-driven extraction + deterministic checks + rules.
- **Human in the loop**: nothing goes out without approval; bulk approval only for `ready` docs.
- **Background jobs with limited concurrency** (2 workers) to respect LLM rate limits;
  upload returns immediately; unfinished jobs are re-queued on restart.
- **Audit log** for traceability (important for invoices / GoBD in Germany).
- **Provider-agnostic LLM** (OpenAI, Gemini key or Vertex AI via env vars) – no vendor lock-in.
- **Cost control in code**: daily request and token limits plus a hard monthly cost cap
  (`LLM_MONTHLY_COST_LIMIT_USD`, default 15 $), because cloud budgets only alert. Google budget
  "DocFlow – KI-Kosten" (20 €/month, alerts at 50/100 %) sends the emails.
- **Measured quality (evals)**: "how do you know the AI is right?" – a golden set scored in code,
  re-run per model / thinking level. Results (18 Oct): 3.8 Flash default thinking 100 % (1.8 ct/doc,
  47 s), 3.8 Flash thinking "low" 100 % on 12 cases (0.7 ct, 32 s) → now the default (LLM_REASONING_EFFORT=low),
  3.5 Flash-Lite 100 % (0.4 ct, 8 s). Online demo since 26 Oct: **3.5 Flash-Lite** (3.8 Flash was overloaded in the EU
  region for hours; Flash-Lite scored 14/14 live at 0.3 ct and 4 s per document). Honest caveat: the set is too easy to separate the models –
  next step is harder cases (bad scans, tables, real customer documents).
- **Hallucination check for answers**: the quote must be found verbatim in the document text.
- **Resilience against provider stalls**: Vertex sometimes stalls for ~2 min; the per-request
  timeout scales with the request size (30 s for small calls), so a stall is cancelled and retried.
  The SDK retries up to 4 times; if a document still fails on an overloaded provider, the pipeline
  re-runs it once automatically (`retry` event) before marking it failed with a German hint.
- **Cost transparency**: every LLM call is logged with tokens (incl. hidden "thinking" tokens, billed
  as output) and an estimated price – cost per document, per step and per model is visible.
  Measured: ~1–3 US cents per document with Gemini 3.8 Flash.
- **Security by default**: login + roles + audit with names, EU data processing, CSRF/header
  protection, sessions that can be revoked (logout, password change, deactivation).
- **Everything in Docker**, config only via environment variables, secrets never in code
  (Google credentials live outside the repo and OneDrive, see `DOCFLOW_SECRETS_DIR`).

## Rules for working in this repo

- Keep it simple and readable – Aziz must understand and explain every file.
  Add short comments explaining *why*, not *what*.
- Auth exists (login, roles) – keep every new route behind it; admin-only for configuration.
  Do not add multi-tenancy or heavy frameworks (no Celery/Redis, no ORM migrations unless asked).
- New DB columns: `create_all` doesn't add them to existing tables – add them to the dev DB with
  `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` and check a fresh Postgres (run pytest with a
  postgres DATABASE_URL) still matches.
- Keep the backend tests green (`pytest -q`); add a test when adding backend behaviour.
- UI text in German, code and comments in English.
- Never commit `.env`, API keys or credential files.
- Google Cloud: only Aziz's private account/project is used for DocFlow – never the ISTARI work account.
