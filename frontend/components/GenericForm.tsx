"use client";

import { Plus, X } from "lucide-react";
import type { FieldDef, FieldValue } from "@/lib/api";

// Review form for every non-invoice type, generated from the type's schema.
// Like InvoiceForm it is controlled: the parent sends exactly this object back with PATCH.

type Props = {
  fields: FieldDef[];
  value: Record<string, FieldValue>;
  onChange: (v: Record<string, FieldValue>) => void;
  disabled?: boolean;
  // field key -> page where the AI found the value; clicking jumps the PDF viewer there
  sources?: Record<string, number>;
  onJump?: (page: number) => void;
  pageLabel?: string; // "S." (PDF) or "Blatt" (Excel)
};

const inputCls =
  "w-full rounded-md border bg-white px-2.5 py-1.5 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500 disabled:bg-slate-50 disabled:text-slate-500";

const isEmpty = (v: FieldValue | undefined) => v == null || v === "" || (Array.isArray(v) && v.length === 0);

export function GenericForm({ fields, value, onChange, disabled, sources, onJump, pageLabel = "S." }: Props) {
  const set = (key: string, v: FieldValue) => onChange({ ...value, [key]: v });

  return (
    <div className="grid grid-cols-2 gap-3">
      {fields.map((f) => {
        const v = value[f.key];
        // Missing required fields are exactly what the backend flags – make them easy to spot.
        const missing = f.required && isEmpty(v);
        const border = missing ? "border-amber-400 bg-amber-50" : "border-slate-300";
        const wide = f.type === "list" || (f.type === "text" && typeof v === "string" && v.length > 40);
        return (
          <div key={f.key} className={wide ? "col-span-2" : ""}>
            <span className="mb-1 flex items-center gap-1.5 text-xs font-medium text-slate-500" title={f.description || undefined}>
              {f.label}
              {f.required && <span className="text-amber-600">*</span>}
              {sources?.[f.key] != null && !isEmpty(v) && (
                <button
                  type="button"
                  onClick={() => onJump?.(sources[f.key])}
                  title="Im PDF anzeigen"
                  className="ml-auto rounded bg-blue-50 px-1.5 py-0.5 text-[11px] font-normal text-blue-700 hover:bg-blue-100"
                >
                  {pageLabel} {sources[f.key]}
                </button>
              )}
            </span>
            {f.type === "list" ? (
              <ListInput items={(v as string[] | null) ?? []} onChange={(items) => set(f.key, items)} disabled={disabled} border={border} />
            ) : f.type === "boolean" ? (
              <select
                className={`${inputCls} ${border}`}
                value={v === true ? "true" : v === false ? "false" : ""}
                onChange={(e) => set(f.key, e.target.value === "" ? null : e.target.value === "true")}
                disabled={disabled}
              >
                <option value="">unbekannt</option>
                <option value="true">ja</option>
                <option value="false">nein</option>
              </select>
            ) : f.type === "text" && wide ? (
              <textarea
                rows={2}
                className={`${inputCls} ${border}`}
                value={(v as string | null) ?? ""}
                onChange={(e) => set(f.key, e.target.value.trim() === "" ? null : e.target.value)}
                disabled={disabled}
              />
            ) : (
              <input
                type={f.type === "number" ? "number" : f.type === "date" ? "date" : "text"}
                step={f.type === "number" ? "0.01" : undefined}
                className={`${inputCls} ${border} ${f.type === "number" ? "text-right tabular-nums" : ""}`}
                value={(v as string | number | null) ?? ""}
                onChange={(e) => {
                  const raw = e.target.value;
                  // Empty means "unknown" (null), never 0 or "" – the checks treat these differently.
                  set(f.key, raw.trim() === "" ? null : f.type === "number" ? Number(raw.replace(",", ".")) : raw);
                }}
                disabled={disabled}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}

function ListInput({
  items,
  onChange,
  disabled,
  border,
}: {
  items: string[];
  onChange: (items: string[]) => void;
  disabled?: boolean;
  border: string;
}) {
  return (
    <div className="space-y-1.5">
      {items.map((item, i) => (
        <div key={i} className="flex gap-1.5">
          <input
            className={`${inputCls} border-slate-300`}
            value={item}
            onChange={(e) => onChange(items.map((x, j) => (j === i ? e.target.value : x)))}
            disabled={disabled}
          />
          {!disabled && (
            <button
              type="button"
              aria-label="Eintrag entfernen"
              onClick={() => onChange(items.filter((_, j) => j !== i))}
              className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      ))}
      {items.length === 0 && <div className={`rounded-md border px-2.5 py-1.5 text-sm text-slate-400 ${border}`}>Keine Einträge</div>}
      {!disabled && (
        <button type="button" onClick={() => onChange([...items, ""])} className="flex items-center gap-1 text-sm text-blue-700 hover:underline">
          <Plus className="h-3.5 w-3.5" /> Eintrag
        </button>
      )}
    </div>
  );
}
