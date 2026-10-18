"use client";

import type { InvoiceData, LineItem } from "@/lib/api";
import { TYPE_LABELS } from "@/lib/format";

// Editable form for all InvoiceData fields. It is "controlled": the parent owns the
// state, so it can send exactly this object back to the API with PATCH.

type Props = {
  value: InvoiceData;
  onChange: (v: InvoiceData) => void;
  disabled?: boolean;
};

const inputCls =
  "w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500 disabled:bg-slate-50 disabled:text-slate-500";

// Empty input means "unknown" (null), not 0 – the guardrails treat these differently.
const toNumber = (s: string) => (s.trim() === "" ? null : Number(s.replace(",", ".")));
const toText = (s: string) => (s.trim() === "" ? null : s);

export function InvoiceForm({ value, onChange, disabled }: Props) {
  const set = <K extends keyof InvoiceData>(key: K, v: InvoiceData[K]) => onChange({ ...value, [key]: v });

  const text = (key: keyof InvoiceData, label: string, opts: { mono?: boolean; type?: string } = {}) => (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-500">{label}</span>
      <input
        type={opts.type ?? "text"}
        className={`${inputCls} ${opts.mono ? "font-mono" : ""}`}
        value={(value[key] as string | null) ?? ""}
        onChange={(e) => set(key, toText(e.target.value) as never)}
        disabled={disabled}
      />
    </label>
  );

  const num = (key: keyof InvoiceData, label: string) => (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-500">{label}</span>
      <input
        type="number"
        step="0.01"
        className={`${inputCls} text-right tabular-nums`}
        value={(value[key] as number | null) ?? ""}
        onChange={(e) => set(key, toNumber(e.target.value) as never)}
        disabled={disabled}
      />
    </label>
  );

  const setItem = (i: number, patch: Partial<LineItem>) =>
    set(
      "line_items",
      value.line_items.map((li, j) => (j === i ? { ...li, ...patch } : li)),
    );

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3">
        <div className="col-span-2">{text("supplier_name", "Lieferant")}</div>
        {text("supplier_vat_id", "USt-IdNr.", { mono: true })}
        {text("invoice_number", "Rechnungsnummer", { mono: true })}
        <div className="col-span-2">{text("supplier_iban", "IBAN", { mono: true })}</div>
        {text("invoice_date", "Rechnungsdatum", { type: "date" })}
        {text("due_date", "Fällig am", { type: "date" })}
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-slate-500">Dokumenttyp</span>
          <select
            className={inputCls}
            value={value.document_type}
            onChange={(e) => set("document_type", e.target.value as InvoiceData["document_type"])}
            disabled={disabled}
          >
            {Object.entries(TYPE_LABELS).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-slate-500">Währung</span>
          <input
            className={`${inputCls} font-mono uppercase`}
            maxLength={3}
            value={value.currency}
            onChange={(e) => set("currency", e.target.value.toUpperCase())}
            disabled={disabled}
          />
        </label>
      </div>

      <div className="grid grid-cols-4 gap-3 rounded-lg bg-slate-50 p-3">
        {num("net_amount", "Netto")}
        {num("vat_rate", "USt-Satz %")}
        {num("vat_amount", "USt-Betrag")}
        {num("gross_amount", "Brutto")}
      </div>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-semibold">Positionen</h3>
          {!disabled && (
            <button
              type="button"
              className="text-sm text-blue-600 hover:underline"
              onClick={() =>
                set("line_items", [...value.line_items, { description: "", quantity: null, unit_price: null, total: null }])
              }
            >
              + Position
            </button>
          )}
        </div>
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-slate-500">
            <tr>
              <th className="pb-1 font-medium">Beschreibung</th>
              <th className="w-20 pb-1 text-right font-medium">Menge</th>
              <th className="w-28 pb-1 text-right font-medium">Einzelpreis</th>
              <th className="w-28 pb-1 text-right font-medium">Gesamt</th>
              <th className="w-6" />
            </tr>
          </thead>
          <tbody>
            {value.line_items.map((li, i) => (
              <tr key={i}>
                <td className="py-0.5 pr-1">
                  <input
                    className={inputCls}
                    value={li.description}
                    onChange={(e) => setItem(i, { description: e.target.value })}
                    disabled={disabled}
                  />
                </td>
                {(["quantity", "unit_price", "total"] as const).map((k) => (
                  <td key={k} className="py-0.5 pr-1">
                    <input
                      type="number"
                      step="0.01"
                      className={`${inputCls} text-right tabular-nums`}
                      value={li[k] ?? ""}
                      onChange={(e) => setItem(i, { [k]: toNumber(e.target.value) })}
                      disabled={disabled}
                    />
                  </td>
                ))}
                <td className="text-center">
                  {!disabled && (
                    <button
                      type="button"
                      title="Position entfernen"
                      className="text-slate-400 hover:text-red-600"
                      onClick={() => set("line_items", value.line_items.filter((_, j) => j !== i))}
                    >
                      ×
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {value.line_items.length === 0 && (
              <tr>
                <td colSpan={5} className="py-2 text-slate-400">
                  Keine Positionen erkannt.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
