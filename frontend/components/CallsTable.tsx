import { CircleAlert } from "lucide-react";
import Link from "next/link";
import type { LlmCallRow } from "@/lib/api";
import { formatCompact, formatDateTime, formatMs, formatUsd } from "@/lib/format";

// One row per LLM call: step, model, input / thinking / output tokens, duration, estimated cost.
export function CallsTable({ calls, showDocument = true }: { calls: LlmCallRow[]; showDocument?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-200 text-xs text-slate-500">
          <tr>
            <th className="py-2 pr-3 font-medium">Zeit</th>
            {showDocument && <th className="py-2 pr-3 font-medium">Dokument</th>}
            <th className="py-2 pr-3 font-medium">Schritt</th>
            <th className="py-2 pr-3 font-medium">Modell</th>
            <th className="py-2 pr-3 text-right font-medium">Eingabe</th>
            <th className="py-2 pr-3 text-right font-medium">Denken</th>
            <th className="py-2 pr-3 text-right font-medium">Ausgabe</th>
            <th className="py-2 pr-3 text-right font-medium">Dauer</th>
            <th className="py-2 text-right font-medium">Kosten</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 tabular-nums">
          {calls.map((c) => (
            <tr key={c.id} className={c.error ? "bg-red-50/50" : ""}>
              <td className="whitespace-nowrap py-2 pr-3 text-slate-500">{formatDateTime(c.created_at)}</td>
              {showDocument && (
                <td className="max-w-56 truncate py-2 pr-3">
                  {c.document_id && c.filename ? (
                    <Link href={`/documents/${c.document_id}`} className="hover:underline">
                      {c.filename}
                    </Link>
                  ) : (
                    <span className="text-slate-400">{c.document_id ? "gelöscht" : "–"}</span>
                  )}
                </td>
              )}
              <td className="whitespace-nowrap py-2 pr-3">
                {c.error && <CircleAlert className="mr-1 inline h-3.5 w-3.5 text-red-600" aria-label="Fehler" />}
                <span title={c.error ?? undefined}>{c.purpose_label}</span>
              </td>
              <td className="py-2 pr-3 font-mono text-xs text-slate-500">{c.model.replace(/^google\//, "")}</td>
              <td className="py-2 pr-3 text-right">{formatCompact(c.input_tokens)}</td>
              <td className="py-2 pr-3 text-right">{formatCompact(c.reasoning_tokens)}</td>
              <td className="py-2 pr-3 text-right">{formatCompact(c.output_tokens)}</td>
              <td className="py-2 pr-3 text-right">{formatMs(c.latency_ms)}</td>
              <td className="py-2 text-right">{formatUsd(c.cost_usd)}</td>
            </tr>
          ))}
          {calls.length === 0 && (
            <tr>
              <td colSpan={showDocument ? 9 : 8} className="py-6 text-center text-slate-400">
                Noch keine KI-Aufrufe protokolliert.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
