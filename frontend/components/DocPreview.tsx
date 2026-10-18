"use client";

import { useEffect, useState } from "react";
import { api, type DocPreviewData } from "@/lib/api";

// Left panel of the review page for Word and Excel files: browsers can display PDFs in an
// <iframe>, but not Office files – so the backend sends their content as structured data.
export function DocPreview({ documentId, sheet, onSheet }: { documentId: number; sheet: number; onSheet: (n: number) => void }) {
  const [data, setData] = useState<DocPreviewData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.preview(documentId).then(setData).catch((e) => setError((e as Error).message));
  }, [documentId]);

  const frame = "h-[60vh] overflow-auto rounded-lg border border-slate-200 bg-white lg:h-[85vh]";
  if (error) return <div className={`${frame} p-6 text-sm text-red-700`}>Vorschau nicht verfügbar: {error}</div>;
  if (!data) return <div className={`${frame} p-6 text-sm text-slate-400`}>Lade Vorschau…</div>;

  if (data.kind === "docx") {
    return (
      <div className={`${frame} space-y-3 p-8 text-sm leading-relaxed text-slate-800`}>
        {data.blocks.map((b, i) =>
          b.type === "table" ? (
            <Table key={i} rows={b.rows} header />
          ) : b.type === "heading" ? (
            <h3 key={i} className="pt-2 text-lg font-semibold">{b.text}</h3>
          ) : (
            <p key={i} className="whitespace-pre-line">{b.text}</p>
          ),
        )}
      </div>
    );
  }

  if (data.kind === "xlsx") {
    const current = data.sheets[Math.min(sheet, data.sheets.length) - 1] ?? data.sheets[0];
    return (
      <div className={`${frame} flex flex-col`}>
        {/* One tab per worksheet – "Blatt 2" references in the form switch here */}
        <div className="flex gap-1 border-b border-slate-200 bg-slate-50 px-2 pt-2">
          {data.sheets.map((s, i) => (
            <button
              key={s.name}
              onClick={() => onSheet(i + 1)}
              className={`rounded-t-md px-3 py-1.5 text-sm ${
                s === current ? "border border-b-white border-slate-200 bg-white font-medium" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              {s.name}
            </button>
          ))}
        </div>
        <div className="flex-1 overflow-auto p-3">
          {current && <Table rows={current.rows} rowNumbers />}
          {current && current.total_rows > current.rows.length && (
            <p className="mt-2 text-xs text-slate-500">Vorschau zeigt {current.rows.length} von {current.total_rows} Zeilen.</p>
          )}
        </div>
      </div>
    );
  }
  return null;
}

function Table({ rows, header, rowNumbers }: { rows: string[][]; header?: boolean; rowNumbers?: boolean }) {
  const width = Math.max(...rows.map((r) => r.length), 0);
  return (
    <table className="w-full border-collapse text-xs">
      <tbody>
        {rows.map((r, i) => (
          <tr key={i} className={header && i === 0 ? "bg-slate-50 font-semibold" : ""}>
            {rowNumbers && <td className="border border-slate-200 bg-slate-50 px-1.5 text-right text-slate-400">{i + 1}</td>}
            {Array.from({ length: width }, (_, j) => (
              <td key={j} className="border border-slate-200 px-2 py-1 align-top">{r[j] ?? ""}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
