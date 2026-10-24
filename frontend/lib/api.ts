// Thin typed wrapper around the FastAPI backend.
// The types mirror backend/app/schemas.py – keep them in sync when the API changes.

// Locally (docker compose) the API runs on its own port. Deployed, the browser talks to "/api" on the
// frontend's own domain and Next.js forwards it to the backend (next.config.ts) – same origin, so the
// session cookie works without third-party cookies.
export const API_URL = process.env.NEXT_PUBLIC_API_URL || "/api"; // || : an empty build arg also means "/api"

export type DocStatus = "uploaded" | "processing" | "ready" | "needs_review" | "approved" | "failed";

export interface LineItem {
  description: string;
  quantity: number | null;
  unit_price: number | null;
  total: number | null;
}

export interface InvoiceData {
  document_type: "invoice" | "credit_note" | "delivery_note" | "other";
  supplier_name: string | null;
  supplier_vat_id: string | null;
  supplier_iban: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  due_date: string | null;
  currency: string;
  net_amount: number | null;
  vat_rate: number | null;
  vat_amount: number | null;
  gross_amount: number | null;
  line_items: LineItem[];
  confidence: number;
}

export interface AuditEvent {
  id: number;
  type: string;
  message: string;
  data: Record<string, unknown> | null;
  created_at: string;
  actor: string | null; // who did it (null = system / AI)
}

export type Role = "admin" | "reviewer";

export interface User {
  id: number;
  email: string;
  name: string;
  role: Role;
  active: boolean;
  created_at: string;
  last_login_at: string | null;
  document_limit: number | null; // test accounts; null = unlimited
  question_limit: number | null;
  documents_used: number;
  questions_used: number;
}

export type UserLimits = { document_limit: number | null; question_limit: number | null };

export type FileKind = "pdf" | "docx" | "xlsx";

// Accepted uploads – must match backend/app/files.py
export const ACCEPTED_FILES = ".pdf,.docx,.xlsx";
export const fileKindOf = (name: string): FileKind | null =>
  (({ pdf: "pdf", docx: "docx", xlsx: "xlsx" }) as Record<string, FileKind>)[name.split(".").pop()?.toLowerCase() ?? ""] ?? null;

export type DocPreviewData =
  | { kind: "pdf" }
  | { kind: "docx"; blocks: ({ type: "p" | "heading"; text: string } | { type: "table"; rows: string[][] })[] }
  | { kind: "xlsx"; sheets: { name: string; rows: string[][]; total_rows: number }[] };

export interface DocumentListItem {
  id: number;
  filename: string;
  file_kind: FileKind;
  status: DocStatus;
  doc_type: string | null;
  type_confidence: number | null;
  // Generic columns, filled from the schema fields with that role
  partner: string | null;
  reference: string | null;
  amount: number | null;
  currency: string | null;
  doc_date: string | null;
  confidence: number | null;
  review_reasons: string[];
  created_at: string;
  updated_at: string;
}

// Invoices use InvoiceData, all other types a flat object following their schema.
export type ExtractedData = InvoiceData | Record<string, FieldValue>;
export type FieldValue = string | number | boolean | string[] | null;

export interface DocumentDetail extends DocumentListItem {
  requested_type: string | null;
  page_count: number | null;
  pages_read: number | null; // < page_count: document was too long and got cut (flagged)
  extracted: ExtractedData | null;
  agent_summary: string | null;
  error: string | null;
  supplier_id: number | null;
  events: AuditEvent[];
  llm_cost: CostRow & { latency_ms: number };
  related: RelatedDocument[];
}

export interface Supplier {
  id: number;
  name: string;
  vat_id: string | null;
  iban: string | null;
}

export type FieldType = "text" | "number" | "date" | "boolean" | "list";
export type FieldRole = "partner" | "reference" | "amount" | "date";

export interface FieldDef {
  key: string;
  label: string;
  type: FieldType;
  description: string;
  required: boolean;
  role: FieldRole | null;
}

export interface DocType {
  key: string;
  name: string;
  description: string;
  fields: FieldDef[];
  builtin: boolean;
}

export type DocTypeIn = Pick<DocType, "name" | "description" | "fields">;

export const INVOICE = "invoice";

export interface Rule {
  id: number;
  name: string;
  doc_type: string | null; // null = all types
  field: string;
  operator: string;
  value: string;
  enabled: boolean;
}

export type FieldKind = "number" | "text" | "boolean";

export interface RuleOptions {
  fields: { key: string; label: string; kind: FieldKind }[];
  operators: { key: string; label: string; kinds: FieldKind[] }[];
}

// Public demo login: how much of its limit is used (backend/app/trial.py)
export interface Trial {
  active: boolean;
  documents_used?: number;
  documents_limit?: number;
  questions_used?: number;
  questions_limit?: number;
}

export interface Usage {
  day: string;
  requests: number;
  tokens: number;
  limit: number;
  token_limit: number;
  month_cost_usd: number;
  month_limit_usd: number;
  model: string;
  provider: string;
}

export interface CostRow {
  calls: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  tokens: number;
  cost_usd: number;
}

export interface CostSummary {
  days: number;
  currency: string;
  prices: { input_per_m: number; output_per_m: number };
  total: CostRow & { errors: number; avg_latency_ms: number; documents: number; avg_cost_per_document: number };
  today_cost_usd: number;
  month_cost_usd: number;
  per_day: (CostRow & { day: string })[];
  by_purpose: (CostRow & { key: string; label: string })[];
  by_model: (CostRow & { key: string })[];
  by_doc_type: (CostRow & { key: string })[];
  top_documents: (CostRow & { id: number; filename: string; doc_type: string | null; page_count: number | null })[];
}

export interface LlmCallRow {
  id: number;
  created_at: string;
  document_id: number | null;
  filename: string | null;
  purpose: string;
  purpose_label: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  latency_ms: number;
  cost_usd: number;
  error: string | null;
}

export interface Overview {
  documents: number;
  by_status: Partial<Record<DocStatus, number>>;
  by_type: { key: string; count: number }[];
  open_reviews: number;
  straight_through_rate: number | null;
  median_processing_s: number | null;
  pages_processed: number;
  per_day: { day: string; count: number }[];
  top_reasons: { reason: string; count: number }[];
  month_cost_usd: number;
  avg_cost_per_document: number;
}

export interface EvalSummary {
  fields: number | null;
  doc_type: number | null;
  status: number | null;
  findings: number | null;
  pages: number | null;
  cases_perfect: number;
  cost_usd: number;
  avg_cost_per_document: number;
  avg_seconds: number;
}

export interface EvalRunRow {
  id: number;
  model: string;
  reasoning_effort: string | null;
  status: "running" | "done" | "failed";
  created_at: string;
  finished_at: string | null;
  total_cases: number;
  done_cases: number;
  summary: EvalSummary | null;
  error: string | null;
}

export interface EvalCheck {
  field: string;
  expected: unknown;
  actual: unknown;
  ok: boolean;
}

export interface EvalCaseResult {
  case_id: string;
  filename: string;
  document_id: number;
  cost_usd: number;
  duration_s: number;
  scores: {
    type_ok: boolean;
    status_ok: boolean;
    fields: EvalCheck[];
    findings: { expected: string[]; ok: boolean }[];
    pages: EvalCheck[];
    actual_type: string | null;
    actual_status: string;
    reasons: string[];
    error: string | null;
  };
}

export interface EvalSetup {
  cases: { id: string; file: string; doc_type: string; fields: number }[];
  models: { model: string; price: [number, number] | null }[];
  reasoning_efforts: string[];
}

export interface RelatedDocument {
  relation: "Vertrag" | "Rechnung";
  document_id: number;
  filename: string;
  contract_number?: string | null;
  monthly_fee?: number | null;
  start_date?: string | null;
  end_date?: string | null;
  invoice_number?: string | null;
  gross_amount?: number | null;
  status?: DocStatus;
}

// Statuses where the backend worker is still busy – the UI keeps polling while any doc has one.
export const BUSY_STATUSES: DocStatus[] = ["uploaded", "processing"];

// Thrown for 401 so the app shell can send the user to the login page
export class NotLoggedIn extends Error {}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

// A free-tier backend sleeps when idle and needs up to a minute to wake up. Reads are retried
// meanwhile (writes are not: a retried upload could run twice).
async function fetchWithWakeUp(url: string, init: RequestInit): Promise<Response> {
  const canRetry = !init.method || init.method === "GET";
  for (let attempt = 0; ; attempt++) {
    try {
      const res = await fetch(url, init);
      if (!canRetry || attempt >= 6 || ![502, 503, 504].includes(res.status)) return res;
    } catch (e) {
      if (!canRetry || attempt >= 6) throw e;
    }
    await sleep(5000);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // credentials: "include" sends the HttpOnly session cookie (locally the API runs on another port)
  const res = await fetchWithWakeUp(`${API_URL}${path}`, { cache: "no-store", credentials: "include", ...init });
  if (res.status === 401 && path !== "/auth/login") {
    // Session expired or logged out elsewhere – back to the login page (keep where we were)
    if (typeof window !== "undefined" && window.location.pathname !== "/login") {
      window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
    }
    throw new NotLoggedIn("Nicht angemeldet");
  }
  if (!res.ok) {
    // FastAPI puts the error message in "detail"
    const body = await res.json().catch(() => null);
    // 422 validation errors come as a list of {msg}
    const detail =
      typeof body?.detail === "string"
        ? body.detail
        : Array.isArray(body?.detail)
          ? body.detail.map((d: { msg: string }) => d.msg.replace(/^Value error, /, "")).join("; ")
          : res.statusText;
    throw new Error(`${res.status}: ${detail}`);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const api = {
  listDocuments: (status?: DocStatus) =>
    request<DocumentListItem[]>(`/documents${status ? `?status=${status}` : ""}`),
  getDocument: (id: number) => request<DocumentDetail>(`/documents/${id}`),
  fileUrl: (id: number) => `${API_URL}/documents/${id}/file`,
  preview: (id: number) => request<DocPreviewData>(`/documents/${id}/preview`),

  upload: (file: File, docType: string = "auto") => {
    const form = new FormData();
    form.append("file", file);
    form.append("doc_type", docType);
    return request<DocumentDetail>("/documents", { method: "POST", body: form });
  },
  correct: (id: number, extracted: ExtractedData) =>
    request<DocumentDetail>(`/documents/${id}`, json("PATCH", { extracted })),
  changeType: (id: number, docType: string) =>
    request<DocumentDetail>(`/documents/${id}`, json("PATCH", { doc_type: docType })),
  approve: (id: number) => request<DocumentDetail>(`/documents/${id}/approve`, json("POST")),
  reprocess: (id: number) => request<DocumentDetail>(`/documents/${id}/reprocess`, json("POST")),
  remove: (id: number) => request<void>(`/documents/${id}`, { method: "DELETE" }),
  ask: (id: number, question: string) => request<AuditEvent>(`/documents/${id}/ask`, json("POST", { question })),

  listSuppliers: () => request<Supplier[]>("/suppliers"),
  createSupplier: (s: Omit<Supplier, "id">) => request<Supplier>("/suppliers", json("POST", s)),

  ruleOptions: (docType: string | null) =>
    request<RuleOptions>(`/rules/options${docType ? `?doc_type=${encodeURIComponent(docType)}` : ""}`),
  listRules: () => request<Rule[]>("/rules"),
  createRule: (r: Omit<Rule, "id">) => request<Rule>("/rules", json("POST", r)),
  toggleRule: (id: number, enabled: boolean) => request<Rule>(`/rules/${id}`, json("PATCH", { enabled })),
  deleteRule: (id: number) => request<void>(`/rules/${id}`, { method: "DELETE" }),

  usage: () => request<Usage>("/usage"),
  trial: () => request<Trial>("/trial"),
  health: () => request<{ ok: boolean }>("/health"), // GET: retried while a sleeping backend wakes up

  login: (email: string, password: string) => request<User>("/auth/login", json("POST", { email, password })),
  logout: () => request<void>("/auth/logout", json("POST")),
  me: () => request<User>("/auth/me"),
  changePassword: (current_password: string, new_password: string) =>
    request<void>("/auth/password", json("POST", { current_password, new_password })),
  listUsers: () => request<User[]>("/users"),
  createUser: (u: { email: string; name: string; role: Role; password: string } & UserLimits) =>
    request<User>("/users", json("POST", u)),
  updateUser: (
    id: number,
    patch: Partial<{ name: string; role: Role; active: boolean; password: string; reset_usage: boolean } & UserLimits>,
  ) =>
    request<User>(`/users/${id}`, json("PATCH", patch)),
  evalSetup: () => request<EvalSetup>("/evals/setup"),
  evalRuns: () => request<EvalRunRow[]>("/evals/runs"),
  evalRun: (id: number) => request<EvalRunRow & { results: EvalCaseResult[] }>(`/evals/runs/${id}`),
  startEval: (model: string, reasoningEffort: string | null) =>
    request<{ id: number }>("/evals/runs", json("POST", { model, reasoning_effort: reasoningEffort })),
  overview: () => request<Overview>("/stats/overview"),
  costSummary: (days = 30) => request<CostSummary>(`/costs/summary?days=${days}`),
  costCalls: (opts: { limit?: number; documentId?: number } = {}) =>
    request<LlmCallRow[]>(
      `/costs/calls?limit=${opts.limit ?? 50}${opts.documentId != null ? `&document_id=${opts.documentId}` : ""}`,
    ),
  exportUrl: (docType: string) => `${API_URL}/exports/${docType}.csv`,

  listDocTypes: () => request<DocType[]>("/doc-types"),
  createDocType: (t: DocTypeIn) => request<DocType>("/doc-types", json("POST", t)),
  updateDocType: (key: string, t: DocTypeIn) => request<DocType>(`/doc-types/${key}`, json("PUT", t)),
  deleteDocType: (key: string) => request<void>(`/doc-types/${key}`, { method: "DELETE" }),
  // Schema assistant: the AI drafts a type from a description (+ optional sample PDF); nothing is saved.
  suggestDocType: (description: string, sample?: File | null) => {
    const form = new FormData();
    form.append("description", description);
    if (sample) form.append("file", sample);
    return request<DocTypeIn>("/doc-types/suggest", { method: "POST", body: form });
  },
};
