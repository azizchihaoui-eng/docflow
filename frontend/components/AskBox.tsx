"use client";

import { CircleCheck, LoaderCircle, MessageSquareText, Send, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { api, type AuditEvent } from "@/lib/api";

// Suggested first questions per document type – just a starting point, any question works.
const SUGGESTIONS: Record<string, string[]> = {
  invoice: ["Bis wann muss bezahlt werden?", "Welche Leistungen werden berechnet?"],
  contract: ["Wie und wann kann der Vertrag gekündigt werden?", "Gibt es Vertragsstrafen oder Haftungsgrenzen?"],
  tender: ["Welche Nachweise muss ein Bieter erbringen?", "Wie wird der Zuschlag entschieden?"],
  customer_request: ["Was genau möchte der Kunde?", "Bis wann wird eine Antwort erwartet?"],
};
const DEFAULT_SUGGESTIONS = ["Worum geht es in diesem Dokument?", "Gibt es Fristen, die wir beachten müssen?"];

type Answer = { found: boolean; answer: string; pages: number[]; quote: string; quote_verified: boolean };

// "Ask the document": answers come only from the document, with page and a verbatim quote
// that the backend checks against the text – an unverifiable quote is shown as a warning.
export function AskBox({
  documentId,
  docType,
  events,
  onAsked,
  onJump,
  pageLabel,
}: {
  documentId: number;
  docType: string | null;
  events: AuditEvent[];
  onAsked: () => void;
  onJump: (page: number) => void;
  pageLabel: string | null; // "S." (PDF), "Blatt" (Excel), null = no page references (Word)
}) {
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const asked = events.filter((e) => e.type === "question");

  async function ask(q: string) {
    if (q.trim().length < 3) return;
    setBusy(true);
    setError(null);
    try {
      await api.ask(documentId, q.trim());
      setQuestion("");
      onAsked();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3 rounded-lg border border-slate-200 bg-white p-5">
      <p className="flex items-center gap-1.5 text-sm font-semibold">
        <MessageSquareText className="h-4 w-4 text-blue-700" /> Frage an das Dokument
      </p>

      {asked.map((e) => {
        const a = e.data as unknown as Answer;
        return (
          <div key={e.id} className="space-y-1.5 border-b border-slate-100 pb-3 text-sm last:border-0">
            <p className="font-medium text-slate-900">{e.message}</p>
            <p className="text-slate-700">{a.answer}</p>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              {pageLabel && a.pages.map((p) => (
                <button key={p} onClick={() => onJump(p)} className="rounded bg-blue-50 px-1.5 py-0.5 text-blue-700 hover:bg-blue-100">
                  {pageLabel} {p}
                </button>
              ))}
              {a.found &&
                (a.quote_verified ? (
                  <span className="flex items-center gap-1 text-green-700">
                    <CircleCheck className="h-3.5 w-3.5" /> Zitat im Dokument belegt
                  </span>
                ) : (
                  <span className="flex items-center gap-1 text-amber-700">
                    <TriangleAlert className="h-3.5 w-3.5" /> Zitat nicht im Dokument gefunden – bitte selbst prüfen
                  </span>
                ))}
            </div>
            {a.quote && <blockquote className="border-l-2 border-slate-200 pl-3 text-xs italic text-slate-500">„{a.quote}“</blockquote>}
          </div>
        );
      })}

      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          ask(question);
        }}
      >
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          disabled={busy}
          placeholder="z. B. Wie lange ist die Kündigungsfrist?"
          className="flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm focus:border-blue-500 focus:outline-none"
        />
        <button
          disabled={busy || question.trim().length < 3}
          className="flex items-center gap-1.5 rounded-md bg-blue-800 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-900 disabled:opacity-50"
        >
          {busy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />} Fragen
        </button>
      </form>
      {asked.length === 0 && !busy && (
        <div className="flex flex-wrap gap-1.5">
          {(SUGGESTIONS[docType ?? ""] ?? DEFAULT_SUGGESTIONS).map((s) => (
            <button key={s} onClick={() => ask(s)} className="rounded-full border border-slate-200 px-2.5 py-1 text-xs text-slate-600 hover:bg-slate-50">
              {s}
            </button>
          ))}
        </div>
      )}
      {error && <p className="text-sm text-red-700">{error}</p>}
    </div>
  );
}
