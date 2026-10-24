import type { AuditEvent } from "@/lib/api";
import { formatTime } from "@/lib/format";

// The audit log as a vertical timeline. Tool calls show which check the agent chose
// and what the deterministic code answered – this makes the agent's reasoning visible.

const KIND: Record<string, { label: string; dot: string }> = {
  uploaded: { label: "Upload", dot: "bg-slate-400" },
  reprocess: { label: "Neu verarbeiten", dot: "bg-slate-400" },
  text_extracted: { label: "PDF gelesen", dot: "bg-blue-500" },
  classified: { label: "Typ erkannt", dot: "bg-violet-500" },
  type_selected: { label: "Typ vorgegeben", dot: "bg-slate-400" },
  type_changed: { label: "Typ geändert", dot: "bg-sky-500" },
  question: { label: "Frage", dot: "bg-blue-500" },
  ocr: { label: "Texterkennung", dot: "bg-violet-500" },
  llm_extracted: { label: "KI-Extraktion", dot: "bg-violet-500" },
  tool_call: { label: "Agent-Tool", dot: "bg-indigo-500" },
  guardrail: { label: "Guardrail", dot: "bg-amber-500" },
  rule: { label: "Prüfregel", dot: "bg-orange-500" },
  checked: { label: "Prüfung fertig", dot: "bg-green-500" },
  corrected: { label: "Manuelle Korrektur", dot: "bg-sky-500" },
  approved: { label: "Freigegeben", dot: "bg-green-600" },
  exported: { label: "CSV-Export", dot: "bg-teal-500" },
  webhook_sent: { label: "Webhook", dot: "bg-teal-500" },
  webhook_failed: { label: "Webhook", dot: "bg-red-500" },
  retry: { label: "Neuer Versuch", dot: "bg-amber-500" },
  failed: { label: "Fehler", dot: "bg-red-500" },
};

// One-line human summary of a tool result, so the timeline is readable without opening the JSON.
function toolOutcome(e: AuditEvent): { text: string; ok: boolean } | null {
  const r = (e.data?.result ?? null) as Record<string, unknown> | null;
  if (!r) return null;
  if ("error" in r) return { text: `Fehler: ${String(r.error)}`, ok: false };
  switch (e.message) {
    case "find_supplier":
      if (!r.found) return { text: "Lieferant nicht in Stammdaten", ok: false };
      if (r.iban_matches_master_data === false) return { text: "Lieferant gefunden – IBAN weicht ab!", ok: false };
      return { text: "Lieferant in Stammdaten gefunden", ok: true };
    case "check_duplicate":
      return r.is_duplicate ? { text: "Duplikat gefunden", ok: false } : { text: "Kein Duplikat", ok: true };
    case "validate_amounts":
      return r.ok ? { text: "Beträge stimmen", ok: true } : { text: "Beträge stimmen nicht", ok: false };
    case "validate_iban":
      return r.valid ? { text: "IBAN-Prüfsumme gültig", ok: true } : { text: "IBAN-Prüfsumme ungültig", ok: false };
    case "flag_for_review":
      return { text: `Markiert: ${String((e.data?.args as Record<string, unknown>)?.reason ?? "")}`, ok: false };
    default:
      return null;
  }
}

export function Timeline({ events }: { events: AuditEvent[] }) {
  return (
    <ol className="relative space-y-4 border-l border-slate-200 pl-6">
      {events.map((e) => {
        const kind = KIND[e.type] ?? { label: e.type, dot: "bg-slate-400" };
        const outcome = e.type === "tool_call" ? toolOutcome(e) : null;
        const flags = e.type === "checked" ? ((e.data?.flags as string[] | undefined) ?? []) : [];
        return (
          <li key={e.id} className="relative">
            <span className={`absolute -left-[1.95rem] top-1 h-3 w-3 rounded-full ring-4 ring-white ${kind.dot}`} />
            <div className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">{kind.label}</span>
              <span className="text-xs text-slate-400 tabular-nums">{formatTime(e.created_at)}</span>
              {e.actor && <span className="text-xs text-slate-500">· {e.actor}</span>}
            </div>
            {e.type === "tool_call" ? (
              <div className="mt-0.5 text-sm">
                <code className="rounded bg-indigo-50 px-1.5 py-0.5 text-indigo-700">{e.message}()</code>
                {outcome && (
                  <span className={`ml-2 ${outcome.ok ? "text-green-700" : "text-amber-700"}`}>
                    {outcome.ok ? "✓" : "⚠"} {outcome.text}
                  </span>
                )}
              </div>
            ) : (
              <p className={`mt-0.5 text-sm ${e.type === "guardrail" || e.type === "rule" ? "text-amber-800" : "text-slate-800"}`}>
                {e.message}
              </p>
            )}
            {flags.length > 0 && (
              <p className="mt-0.5 text-xs text-amber-700">{flags.length} Problem(e) gefunden</p>
            )}
            {e.data && Object.keys(e.data).length > 0 && (
              <details className="mt-1">
                <summary className="cursor-pointer text-xs text-slate-400 hover:text-slate-600">Details (JSON)</summary>
                <pre className="mt-1 max-h-64 overflow-auto rounded-md bg-slate-900 p-3 text-xs text-slate-100">
                  {JSON.stringify(e.data, null, 2)}
                </pre>
              </details>
            )}
          </li>
        );
      })}
    </ol>
  );
}
