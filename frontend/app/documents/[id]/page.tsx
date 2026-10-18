"use client";

import { ArrowLeft, Bot, Check, Link2, RotateCw, Save, Shapes, Trash2, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { GenericForm } from "@/components/GenericForm";
import { AskBox } from "@/components/AskBox";
import { CallsTable } from "@/components/CallsTable";
import { DocPreview } from "@/components/DocPreview";
import { InvoiceForm } from "@/components/InvoiceForm";
import { StatusBadge } from "@/components/StatusBadge";
import { Timeline } from "@/components/Timeline";
import {
  api,
  BUSY_STATUSES,
  INVOICE,
  type DocumentDetail,
  type ExtractedData,
  type FieldValue,
  type InvoiceData,
  type LlmCallRow,
} from "@/lib/api";
import { formatCompact, formatDate, formatMoney, formatMs, formatUsd } from "@/lib/format";
import { useDocTypes } from "@/lib/useDocTypes";
import { useAuth } from "@/lib/auth";

const POLL_MS = 2000;
const lastEventId = (d: DocumentDetail) => d.events.at(-1)?.id ?? 0;

export default function ReviewPage() {
  const id = Number(useParams<{ id: string }>().id);
  const router = useRouter();
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [form, setForm] = useState<ExtractedData | null>(null);
  const docTypes = useDocTypes();
  const { isAdmin } = useAuth(); // admin-only actions are hidden (the API refuses them anyway)
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [acting, setActing] = useState(false);
  // After "Speichern & neu prüfen" the worker runs in the background. We keep polling
  // until a "checked"/"failed" event newer than this id shows up.
  const [waitAfterEvent, setWaitAfterEvent] = useState<number | null>(null);
  const [pdfPage, setPdfPage] = useState<number | null>(null); // set by the "S. 23" buttons
  const [calls, setCalls] = useState<LlmCallRow[] | null>(null); // loaded when the cost details are opened

  const load = useCallback(async () => {
    try {
      const d = await api.getDocument(id);
      setDoc(d);
      setError(null);
      setWaitAfterEvent((w) =>
        w !== null && d.events.some((e) => e.id > w && (e.type === "checked" || e.type === "failed")) ? null : w,
      );
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  // Take over fresh data from the server, but never overwrite the user's unsaved edits.
  useEffect(() => {
    if (doc?.extracted && !dirty) setForm(doc.extracted);
  }, [doc, dirty]);

  const busy = !!doc && (BUSY_STATUSES.includes(doc.status) || waitAfterEvent !== null);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, POLL_MS);
    return () => clearInterval(t);
  }, [busy, load]);

  async function run(action: () => Promise<DocumentDetail | void>, waitForCheck = false) {
    setActing(true);
    setError(null);
    try {
      const d = await action();
      if (d) {
        setDoc(d);
        setDirty(false);
        if (waitForCheck) setWaitAfterEvent(lastEventId(d));
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setActing(false);
    }
  }

  if (!doc) {
    return <p className="text-slate-500">{error ?? "Lade…"}</p>;
  }

  const approved = doc.status === "approved";
  const isInvoice = doc.doc_type === INVOICE;
  // Word has no fixed pages, so no page references there; Excel "pages" are worksheets
  const pageLabel = doc.file_kind === "pdf" ? "S." : doc.file_kind === "xlsx" ? "Blatt" : null;
  const typeDef = docTypes.byKey(doc.doc_type);
  const confidence = doc.extracted?.confidence;
  // Why the classifier chose this type – shown next to the type selector
  const classified = [...doc.events].reverse().find((e) => e.type === "classified");
  const canApprove = (doc.status === "ready" || doc.status === "needs_review") && !dirty && !busy;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <Link href="/documents" className="flex items-center gap-1 text-sm text-slate-500 hover:text-slate-900">
          <ArrowLeft className="h-4 w-4" /> Dokumente
        </Link>
        <h1 className="text-2xl font-normal tracking-tight">{doc.filename}</h1>
        <StatusBadge status={busy && !BUSY_STATUSES.includes(doc.status) ? "processing" : doc.status} />
        {doc.page_count != null && (
          <span className="text-xs text-slate-500">
            {doc.file_kind === "xlsx"
              ? doc.page_count === 1 ? "1 Tabellenblatt" : `${doc.page_count} Tabellenblätter`
              : doc.file_kind === "docx"
                ? "Word-Dokument"
                : `${doc.page_count} Seite${doc.page_count === 1 ? "" : "n"}`}
            {doc.pages_read != null && doc.pages_read < doc.page_count && ` (nur 1–${doc.pages_read} ausgewertet)`}
          </span>
        )}
        {typeof confidence === "number" && (
          <span className="text-xs text-slate-500">KI-Sicherheit: {Math.round(confidence * 100)} %</span>
        )}
        {isAdmin && (
          <button
            className="ml-auto flex items-center gap-1.5 text-sm text-slate-400 hover:text-red-600"
            onClick={() => {
              if (confirm("Dokument wirklich löschen?")) run(async () => (await api.remove(id), router.push("/documents")));
            }}
          >
            <Trash2 className="h-4 w-4" /> Löschen
          </button>
        )}
      </div>

      {error && <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Left: the original document, so the reviewer can compare it with the extracted fields */}
        <div className="lg:sticky lg:top-6 lg:self-start">
          {doc.file_kind === "pdf" ? (
            // #page=N is understood by the browsers' PDF viewers; the key forces a reload on jump
            <iframe
              key={pdfPage ?? 0}
              src={`${api.fileUrl(id)}${pdfPage ? `#page=${pdfPage}` : ""}`}
              title={doc.filename}
              className="h-[60vh] w-full rounded-lg border border-slate-200 bg-white lg:h-[85vh]"
            />
          ) : (
            <DocPreview documentId={id} sheet={pdfPage ?? 1} onSheet={setPdfPage} />
          )}
          {doc.file_kind !== "pdf" && (
            <a href={api.fileUrl(id)} className="mt-2 inline-block text-xs text-blue-700 hover:underline">
              Originaldatei herunterladen ({doc.file_kind === "docx" ? "Word" : "Excel"})
            </a>
          )}
        </div>

        {/* Right: agent result + editable fields + actions */}
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-slate-200 bg-white p-3">
            <Shapes className="h-4 w-4 text-slate-500" />
            <label className="flex items-center gap-2 text-sm">
              Dokumenttyp
              <select
                value={doc.doc_type ?? ""}
                disabled={approved || busy || acting}
                onChange={(e) => {
                  const next = e.target.value;
                  if (confirm(`Als „${docTypes.nameOf(next)}“ neu verarbeiten? Die Daten werden mit dem neuen Schema neu extrahiert.`)) {
                    setDirty(false);
                    run(() => api.changeType(id, next), true);
                  }
                }}
                className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm font-medium"
              >
                {!doc.doc_type && <option value="">wird erkannt…</option>}
                {docTypes.types.map((t) => (
                  <option key={t.key} value={t.key}>
                    {t.name}
                  </option>
                ))}
              </select>
            </label>
            <span className="text-xs text-slate-500">
              {doc.type_confidence != null
                ? `von der KI erkannt (${Math.round(doc.type_confidence * 100)} %)`
                : doc.doc_type
                  ? "vorgegeben"
                  : ""}
            </span>
            {classified?.data?.reason != null && (
              <p className="w-full text-xs text-slate-500">„{String(classified.data.reason)}“</p>
            )}
          </div>

          {/* Cross-document links: invoice -> its contract, contract -> invoices referring to it */}
          {doc.related.length > 0 && (
            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <p className="mb-2 flex items-center gap-1.5 text-sm font-semibold">
                <Link2 className="h-4 w-4 text-blue-700" /> Verknüpfte Dokumente
              </p>
              <ul className="space-y-1.5 text-sm">
                {doc.related.map((r) => (
                  <li key={r.document_id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600">{r.relation}</span>
                    <Link href={`/documents/${r.document_id}`} className="text-blue-700 hover:underline">
                      {r.relation === "Vertrag" ? `Vertrag ${r.contract_number ?? r.filename}` : (r.invoice_number ?? r.filename)}
                    </Link>
                    <span className="text-xs text-slate-500">
                      {r.relation === "Vertrag"
                        ? `${formatMoney(r.monthly_fee ?? null)} / Monat · ${formatDate(r.start_date)} – ${formatDate(r.end_date)}`
                        : formatMoney(r.gross_amount ?? null)}
                    </span>
                    {r.status && <StatusBadge status={r.status} />}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {doc.status === "failed" && doc.error && (
            <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
              <p className="font-semibold">Verarbeitung fehlgeschlagen</p>
              <p className="mt-1">{doc.error}</p>
            </div>
          )}

          {doc.review_reasons.length > 0 && !approved && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-4">
              <p className="flex items-center gap-2 text-sm font-semibold text-amber-900">
                <TriangleAlert className="h-4 w-4" /> Bitte prüfen
              </p>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-900">
                {doc.review_reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          )}

          {doc.status === "ready" && !busy && (
            <div className="rounded-lg border border-green-200 bg-green-50 p-4 text-sm text-green-800">
              Keine Auffälligkeiten – bereit zur Freigabe.
            </div>
          )}

          {doc.agent_summary && (
            <div className="rounded-lg border border-blue-200 bg-blue-50 p-4">
              <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-blue-800">
                <Bot className="h-4 w-4" /> {isInvoice ? "Zusammenfassung des Agenten" : "Zusammenfassung"}
              </p>
              <p className="mt-1 text-sm text-slate-800">{doc.agent_summary}</p>
            </div>
          )}

          <div className="rounded-lg border border-slate-200 bg-white p-5">
            {form && isInvoice ? (
              <InvoiceForm
                value={form as InvoiceData}
                onChange={(v) => {
                  setForm(v);
                  setDirty(true);
                }}
                disabled={approved || busy}
              />
            ) : form && typeDef ? (
              <GenericForm
                fields={typeDef.fields}
                value={form as Record<string, FieldValue>}
                onChange={(v) => {
                  setForm(v);
                  setDirty(true);
                }}
                disabled={approved || busy}
                sources={pageLabel ? (doc.extracted as { sources?: Record<string, number> } | null)?.sources : undefined}
                onJump={setPdfPage}
                pageLabel={pageLabel ?? undefined}
              />
            ) : (
              <p className="text-sm text-slate-500">
                {busy ? "KI liest das Dokument…" : "Noch keine extrahierten Daten."}
              </p>
            )}
          </div>

          {!approved && (
            <div className="flex flex-wrap gap-3">
              <button
                className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-50 disabled:opacity-50"
                disabled={!form || !dirty || acting || busy}
                onClick={() => form && run(() => api.correct(id, form), true)}
              >
                <Save className="h-4 w-4" /> Speichern &amp; neu prüfen
              </button>
              <button
                className="flex items-center gap-1.5 rounded-lg bg-blue-800 px-4 py-2 text-sm font-medium text-white hover:bg-blue-900 disabled:opacity-50"
                disabled={!canApprove || acting}
                title={dirty ? "Erst speichern, dann freigeben" : undefined}
                onClick={() => run(() => api.approve(id))}
              >
                <Check className="h-4 w-4" /> Freigeben
              </button>
              <button
                className="ml-auto flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm text-slate-600 hover:bg-slate-100 disabled:opacity-50"
                disabled={acting || busy}
                onClick={() => {
                  setDirty(false);
                  run(() => api.reprocess(id), true);
                }}
              >
                <RotateCw className="h-4 w-4" /> Neu verarbeiten
              </button>
            </div>
          )}
          {/* Questions need the document text – available once the PDF has been read */}
          {doc.events.some((e) => e.type === "text_extracted") && (
            <AskBox documentId={id} docType={doc.doc_type} events={doc.events} onAsked={load} onJump={setPdfPage} pageLabel={pageLabel} />
          )}
          {approved && (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
              ✓ Freigegeben und weitergegeben (CSV-Export{isInvoice ? " für die Buchhaltung" : ""} / Webhook, siehe Verlauf).
            </div>
          )}
        </div>
      </div>

      <details
        className="rounded-lg border border-slate-200 bg-white p-6"
        onToggle={(e) => {
          if ((e.target as HTMLDetailsElement).open) api.costCalls({ documentId: id, limit: 100 }).then(setCalls).catch(() => setCalls([]));
        }}
      >
        <summary className="flex cursor-pointer flex-wrap items-baseline gap-x-6 gap-y-1">
          <span className="text-xl font-normal">KI-Kosten dieses Dokuments</span>
          <span className="text-sm tabular-nums text-slate-600">
            {formatUsd(doc.llm_cost.cost_usd)} · {doc.llm_cost.calls} Aufrufe · {formatCompact(doc.llm_cost.input_tokens)} Eingabe /{" "}
            {formatCompact(doc.llm_cost.reasoning_tokens)} Denken / {formatCompact(doc.llm_cost.output_tokens)} Ausgabe · KI-Zeit{" "}
            {formatMs(doc.llm_cost.latency_ms)}
          </span>
        </summary>
        <div className="mt-4">{calls ? <CallsTable calls={calls} showDocument={false} /> : <p className="text-sm text-slate-400">Lade…</p>}</div>
      </details>

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h2 className="mb-4 text-xl font-normal">Verlauf (Audit-Log)</h2>
        <Timeline events={doc.events} />
      </section>
    </div>
  );
}
