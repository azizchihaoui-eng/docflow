"use client";

import { Download, Info, RotateCw, Search, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ConfidenceChip, STATUS_LABELS, StatusBadge } from "@/components/StatusBadge";
import { UploadZone } from "@/components/UploadZone";
import { PageHeader } from "@/components/ui";
import { api, BUSY_STATUSES, type DocStatus, type DocumentListItem } from "@/lib/api";
import { downloadExport } from "@/lib/download";
import { useAuth } from "@/lib/auth";
import { formatDate, formatMoney } from "@/lib/format";
import { useDocTypes } from "@/lib/useDocTypes";

const POLL_MS = 2000;
const STATUS_TABS: (DocStatus | "all")[] = ["all", "processing", "needs_review", "ready", "approved", "failed"];
const PERIODS = { today: "Heute", week: "Diese Woche", month: "Dieser Monat", all: "Alle" } as const;
type Period = keyof typeof PERIODS;

function inPeriod(iso: string, period: Period): boolean {
  if (period === "all") return true;
  const d = new Date(iso);
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  if (period === "week") start.setDate(start.getDate() - ((start.getDay() + 6) % 7)); // Monday
  if (period === "month") start.setDate(1);
  return d >= start;
}

const matchesStatus = (d: DocumentListItem, tab: DocStatus | "all") =>
  tab === "all" ? true : tab === "processing" ? BUSY_STATUSES.includes(d.status) : d.status === tab;

const SAMPLES: [string, string][] = [
  ["01_ok_buero_schmidt.pdf", "Rechnung korrekt"],
  ["02_rechenfehler_cloudhost.pdf", "Rechenfehler"],
  ["03_iban_geaendert_weber.pdf", "IBAN geändert"],
  ["04_unbekannter_lieferant.pdf", "Unbekannter Lieferant"],
  ["06_vertrag_wartung_cloudhost.pdf", "Vertrag"],
  ["11_rechnung_wartung_cloudhost.pdf", "Rechnung zu Vertrag"],
  ["10_scan_rechnung_weber.pdf", "Scan"],
  ["12_angebot_rhein_neckar.docx", "Angebot (Word)"],
  ["13_bestellung_hardware.xlsx", "Bestellung (Excel)"],
];

export default function DocumentsPage() {
  const router = useRouter();
  const fileInput = useRef<HTMLInputElement>(null);
  const [docs, setDocs] = useState<DocumentListItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Filters (all applied in the browser – the list is small and the counts stay correct)
  const [tab, setTab] = useState<DocStatus | "all">("all");
  const [period, setPeriod] = useState<Period>("all");
  const [type, setType] = useState<string>("all");
  const docTypes = useDocTypes();
  const { isAdmin } = useAuth(); // admin-only actions are hidden (the API refuses them anyway)
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Set<number>>(new Set());

  const load = useCallback(async () => {
    try {
      setDocs(await api.listDocuments());
      setError(null);
    } catch (e) {
      setError(`Backend nicht erreichbar (${(e as Error).message})`);
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // Poll only while the worker is busy – no constant traffic when nothing changes.
  const busy = docs.some((d) => BUSY_STATUSES.includes(d.status));
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, POLL_MS);
    return () => clearInterval(t);
  }, [busy, load]);

  const q = query.trim().toLowerCase();
  const base = docs.filter(
    (d) =>
      inPeriod(d.created_at, period) &&
      (type === "all" || d.doc_type === type) &&
      (!q || [d.filename, d.partner, d.reference].some((v) => v?.toLowerCase().includes(q))),
  );
  const visible = base.filter((d) => matchesStatus(d, tab));

  const selectedDocs = docs.filter((d) => selected.has(d.id));
  // Bulk approval only for "ready" docs: anything the agent flagged needs an individual look.
  const approvable = selectedDocs.filter((d) => d.status === "ready");
  const allVisibleSelected = visible.length > 0 && visible.every((d) => selected.has(d.id));

  const toggle = (id: number) =>
    setSelected((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  async function bulk(label: string, items: DocumentListItem[], action: (id: number) => Promise<unknown>) {
    const results = await Promise.allSettled(items.map((d) => action(d.id)));
    const failed = results.filter((r) => r.status === "rejected").length;
    setNotice(`${label}: ${items.length - failed} erfolgreich${failed ? `, ${failed} fehlgeschlagen` : ""}.`);
    setSelected(new Set());
    load();
  }

  async function exportInvoices() {
    if (!(await downloadExport("invoice", "freigegebene_rechnungen.csv")))
      setNotice("Noch kein Export vorhanden – zuerst eine Rechnung freigeben.");
  }

  return (
    <div className="space-y-6 pb-24">
      {/* Page header + global filters */}
      <div className="space-y-4">
        <PageHeader
          title="Dokumente"
          description="Hochladen, von der KI auslesen und prüfen lassen, freigeben."
          actions={
            <button
              onClick={exportInvoices}
              className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm hover:bg-slate-50"
            >
              <Download className="h-4 w-4" /> CSV-Export Rechnungen
            </button>
          }
        />
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex rounded-lg border border-slate-200 bg-slate-50 p-1">
            {(Object.keys(PERIODS) as Period[]).map((p) => (
              <button
                key={p}
                onClick={() => setPeriod(p)}
                className={`rounded-md px-3 py-1.5 text-sm ${
                  period === p ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {PERIODS[p]}
              </button>
            ))}
          </div>
          <select
            value={type}
            onChange={(e) => setType(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
          >
            <option value="all">Alle Typen</option>
            {docTypes.types.map((t) => (
              <option key={t.key} value={t.key}>
                {t.name}
              </option>
            ))}
          </select>
          <label className="flex min-w-72 flex-1 items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 lg:max-w-md">
            <Search className="h-4 w-4 text-slate-400" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Dateien, Partner, Nummern suchen"
              className="w-full text-sm outline-none placeholder:text-slate-400"
            />
          </label>
        </div>
      </div>

      <div>
        <div className="min-w-0 space-y-4">
          <div className="flex items-center gap-2 rounded-lg border border-blue-200 bg-blue-50 px-4 py-2.5 text-sm text-blue-800">
            <Info className="h-4 w-4 shrink-0" />
            Tipp: Mehrere Dokumente auswählen, um sie gesammelt freizugeben, neu zu verarbeiten oder zu löschen.
          </div>
          {/* Test files for visitors of the online demo (frontend/public/samples) */}
          <div data-tour="samples" className="rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-sm text-slate-600">
            Beispieldateien zum Ausprobieren:{" "}
            {SAMPLES.map(([file, label], i) => (
              <span key={file}>
                {i > 0 && " · "}
                <a href={`/samples/${file}`} download className="text-blue-700 hover:underline">
                  {label}
                </a>
              </span>
            ))}
          </div>

          <div data-tour="upload">
            <UploadZone onUploaded={load} inputRef={fileInput} docTypes={docTypes.types} onTypesChanged={docTypes.reload} canCreateSchema={isAdmin} />
          </div>

          {error && <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
          {notice && (
            <div className="flex items-center justify-between rounded-lg bg-slate-100 px-4 py-2.5 text-sm text-slate-700">
              {notice}
              <button onClick={() => setNotice(null)} aria-label="Schließen">
                <X className="h-4 w-4" />
              </button>
            </div>
          )}

          <div data-tour="status" className="flex w-fit flex-wrap rounded-lg border border-slate-200 bg-slate-50 p-1">
            {STATUS_TABS.map((t) => (
              <button
                key={t}
                onClick={() => setTab(t)}
                className={`rounded-md px-3 py-1.5 text-sm ${
                  tab === t ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {t === "all" ? "Alle" : STATUS_LABELS[t]}{" "}
                <span className="text-slate-400">{base.filter((d) => matchesStatus(d, t)).length}</span>
              </button>
            ))}
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500">
                <tr>
                  <th className="w-10 px-4 py-3">
                    <input
                      type="checkbox"
                      aria-label="Alle auswählen"
                      checked={allVisibleSelected}
                      onChange={() => setSelected(allVisibleSelected ? new Set() : new Set(visible.map((d) => d.id)))}
                      className="h-4 w-4 accent-blue-700"
                    />
                  </th>
                  <th className="px-3 py-3 font-medium">Dokument</th>
                  <th className="px-3 py-3 font-medium">Typ</th>
                  <th className="px-3 py-3 font-medium">Partner</th>
                  <th className="px-3 py-3 font-medium">Datum</th>
                  <th className="px-3 py-3 text-right font-medium">Betrag</th>
                  <th className="px-3 py-3 font-medium">Status</th>
                  <th className="px-3 py-3 font-medium">Sicherheit</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {visible.map((d) => (
                  <tr
                    key={d.id}
                    onClick={() => router.push(`/documents/${d.id}`)}
                    className={`cursor-pointer ${selected.has(d.id) ? "bg-blue-50/60" : "hover:bg-slate-50"}`}
                  >
                    <td className="px-4 py-4" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        aria-label={`${d.filename} auswählen`}
                        checked={selected.has(d.id)}
                        onChange={() => toggle(d.id)}
                        className="h-4 w-4 accent-blue-700"
                      />
                    </td>
                    <td className="max-w-64 px-3 py-4">
                      <div className="flex items-center gap-2">
                        {d.file_kind !== "pdf" && (
                          <span
                            className={`shrink-0 rounded px-1 py-0.5 text-[10px] font-semibold ${
                              d.file_kind === "docx" ? "bg-blue-100 text-blue-800" : "bg-green-100 text-green-800"
                            }`}
                          >
                            {d.file_kind === "docx" ? "WORD" : "EXCEL"}
                          </span>
                        )}
                        <Link
                          href={`/documents/${d.id}`}
                          className="block truncate text-[15px] text-slate-900 hover:underline"
                          title={d.filename}
                        >
                          {d.filename}
                        </Link>
                      </div>
                      {d.reference && (
                        <div className="max-w-64 truncate text-xs text-slate-500" title={d.reference}>
                          {d.reference}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-4">
                      {d.doc_type ? (
                        <span
                          className="whitespace-nowrap rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-700"
                          title={d.type_confidence != null ? `KI-Erkennung: ${Math.round(d.type_confidence * 100)} %` : "vorgegeben"}
                        >
                          {docTypes.nameOf(d.doc_type)}
                        </span>
                      ) : (
                        <span className="text-slate-300">–</span>
                      )}
                    </td>
                    <td className="max-w-48 truncate px-3 py-4 text-slate-700" title={d.partner ?? undefined}>
                      {d.partner ?? "–"}
                    </td>
                    <td className="whitespace-nowrap px-3 py-4 text-slate-700">{formatDate(d.doc_date)}</td>
                    <td className="whitespace-nowrap px-3 py-4 text-right tabular-nums">
                      {formatMoney(d.amount, d.currency)}
                    </td>
                    <td className="px-3 py-4">
                      <StatusBadge status={d.status} />
                    </td>
                    <td className="px-3 py-4">
                      <ConfidenceChip value={d.confidence} />
                    </td>
                  </tr>
                ))}
                {loaded && visible.length === 0 && (
                  <tr>
                    <td colSpan={8} className="px-4 py-12 text-center text-slate-400">
                      Keine Dokumente{docs.length > 0 && " für diese Filter"}.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

      </div>

      {/* Floating bulk action bar */}
      {selected.size > 0 && (
        <div className="fixed bottom-6 left-1/2 z-10 flex -translate-x-1/2 items-center gap-1 rounded-full bg-blue-800 py-2 pl-2 pr-3 text-sm text-white shadow-xl">
          <span className="mr-2 flex items-center gap-2 pl-2">
            <span className="rounded-md bg-white/20 px-2 py-0.5 text-xs">{selected.size}</span>
            ausgewählt
          </span>
          <span className="mx-1 h-6 w-px bg-white/25" />
          <button
            disabled={approvable.length === 0}
            onClick={() => bulk("Freigegeben", approvable, api.approve)}
            title="Nur Dokumente mit Status „Bereit“ – markierte Dokumente bitte einzeln prüfen"
            className="rounded-full bg-white px-4 py-1.5 font-medium text-blue-800 hover:bg-blue-50 disabled:opacity-50"
          >
            Freigeben ({approvable.length} bereit)
          </button>
          <button
            onClick={() => bulk("Neu verarbeitet", selectedDocs, api.reprocess)}
            className="flex items-center gap-1.5 rounded-full px-3 py-1.5 hover:bg-white/10"
          >
            <RotateCw className="h-4 w-4" /> Neu verarbeiten
          </button>
          {isAdmin && (
            <button
              onClick={() => {
                if (confirm(`${selectedDocs.length} Dokument(e) wirklich löschen?`)) bulk("Gelöscht", selectedDocs, api.remove);
              }}
              className="flex items-center gap-1.5 rounded-full px-3 py-1.5 hover:bg-white/10"
            >
              <Trash2 className="h-4 w-4" /> Löschen
            </button>
          )}
          <button onClick={() => setSelected(new Set())} aria-label="Auswahl aufheben" className="ml-1 rounded-full p-1.5 hover:bg-white/10">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}
    </div>
  );
}
