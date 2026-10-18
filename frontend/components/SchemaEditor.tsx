"use client";

import { FileText, Plus, Save, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { ACCEPTED_FILES, api, type DocTypeIn, type FieldDef, type FieldRole, type FieldType } from "@/lib/api";

// Editor for a document type's schema, with an AI assistant that drafts the fields from a
// plain-language description (+ optional sample PDF). Used on the upload page and on /types.

export const FIELD_TYPE_LABELS: Record<FieldType, string> = {
  text: "Text",
  number: "Zahl",
  date: "Datum",
  boolean: "Ja/Nein",
  list: "Liste",
};
export const ROLE_LABELS: Record<FieldRole, string> = {
  partner: "Partner",
  reference: "Referenz",
  amount: "Betrag",
  date: "Datum",
};

// Same rule as backend/app/doctypes.py: field keys are snake_case ASCII starting with a letter.
export function slugify(s: string): string {
  const ascii = s.toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss");
  const slug = ascii.replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 50);
  return /^[a-z]/.test(slug) ? slug : `feld_${slug}`.slice(0, 50);
}

// A field remembers whether it is new: new fields get their key from the label,
// existing ones keep it (rules and CSV exports refer to it).
export type EditField = FieldDef & { isNew: boolean };
export type Editing = { key: string | null; name: string; description: string; fields: EditField[] };

export const newField = (): EditField => ({
  key: "",
  label: "",
  type: "text",
  description: "",
  required: false,
  role: null,
  isNew: true,
});

export const emptyEditing = (): Editing => ({ key: null, name: "", description: "", fields: [newField()] });

export function toDocTypeIn(e: Editing): DocTypeIn {
  return {
    name: e.name.trim(),
    description: e.description.trim(),
    fields: e.fields.map(({ isNew, ...f }) => ({ ...f, key: isNew ? slugify(f.label) : f.key })),
  };
}

export function SchemaEditor({
  editing,
  onChange,
  onSave,
  onCancel,
  saveLabel = "Speichern",
}: {
  editing: Editing;
  onChange: (e: Editing) => void;
  onSave: () => void;
  onCancel?: () => void;
  saveLabel?: string;
}) {
  const input = "w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm focus:border-blue-500 focus:outline-none";
  const setField = (i: number, patch: Partial<EditField>) =>
    onChange({ ...editing, fields: editing.fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) });
  // Each list column can come from one field only – picking it here frees it elsewhere.
  const setRole = (i: number, role: FieldRole | null) =>
    onChange({
      ...editing,
      fields: editing.fields.map((f, j) => (j === i ? { ...f, role } : role && f.role === role ? { ...f, role: null } : f)),
    });

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSave();
      }}
    >
      {editing.key === null && <Assistant onSuggested={(s) => onChange({ key: null, ...s, fields: s.fields.map((f) => ({ ...f, isNew: true })) })} />}

      <div className="grid gap-3 md:grid-cols-[1fr_2fr]">
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-slate-500">Name des Dokumenttyps *</span>
          <input className={input} required value={editing.name} onChange={(e) => onChange({ ...editing, name: e.target.value })} />
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-slate-500">
            Beschreibung * <span className="font-normal">(daran erkennt die KI den Typ)</span>
          </span>
          <input
            className={input}
            required
            placeholder="z. B. Gewerbemietvertrag für Büro- oder Lagerflächen"
            value={editing.description}
            onChange={(e) => onChange({ ...editing, description: e.target.value })}
          />
        </label>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-left text-sm">
          <thead className="text-xs text-slate-500">
            <tr>
              <th className="pb-1 pr-2 font-medium">Feldname *</th>
              <th className="w-28 pb-1 pr-2 font-medium">Typ</th>
              <th className="w-16 pb-1 pr-2 font-medium">Pflicht</th>
              <th className="w-28 pb-1 pr-2 font-medium">Listen-Spalte</th>
              <th className="pb-1 pr-2 font-medium">Hinweis für die KI</th>
              <th className="w-8" />
            </tr>
          </thead>
          <tbody>
            {editing.fields.map((f, i) => (
              <tr key={i} className="align-top">
                <td className="py-1 pr-2">
                  <input className={input} required value={f.label} onChange={(e) => setField(i, { label: e.target.value })} />
                  <div className="mt-0.5 font-mono text-[11px] text-slate-400">{f.isNew ? slugify(f.label || "…") : f.key}</div>
                </td>
                <td className="py-1 pr-2">
                  <select className={input} value={f.type} onChange={(e) => setField(i, { type: e.target.value as FieldType })}>
                    {Object.entries(FIELD_TYPE_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="py-1 pr-2 text-center">
                  <input
                    type="checkbox"
                    aria-label="Pflichtfeld"
                    className="mt-2 h-4 w-4 accent-blue-700"
                    checked={f.required}
                    onChange={(e) => setField(i, { required: e.target.checked })}
                  />
                </td>
                <td className="py-1 pr-2">
                  <select
                    className={input}
                    value={f.role ?? ""}
                    onChange={(e) => setRole(i, (e.target.value || null) as FieldRole | null)}
                  >
                    <option value="">–</option>
                    {Object.entries(ROLE_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="py-1 pr-2">
                  <input
                    className={input}
                    placeholder="optional, z. B. „Netto pro Monat“"
                    value={f.description}
                    onChange={(e) => setField(i, { description: e.target.value })}
                  />
                </td>
                <td className="py-1">
                  <button
                    type="button"
                    aria-label="Feld entfernen"
                    disabled={editing.fields.length === 1}
                    onClick={() => onChange({ ...editing, fields: editing.fields.filter((_, j) => j !== i) })}
                    className="mt-1 rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600 disabled:opacity-30"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button
        type="button"
        onClick={() => onChange({ ...editing, fields: [...editing.fields, newField()] })}
        className="flex items-center gap-1 text-sm text-blue-700 hover:underline"
      >
        <Plus className="h-4 w-4" /> Feld hinzufügen
      </button>

      <div className="flex gap-3 border-t border-slate-100 pt-4">
        <button className="flex items-center gap-1.5 rounded-lg bg-blue-800 px-4 py-2 text-sm font-medium text-white hover:bg-blue-900">
          <Save className="h-4 w-4" /> {saveLabel}
        </button>
        {onCancel && (
          <button type="button" onClick={onCancel} className="rounded-lg px-4 py-2 text-sm text-slate-600 hover:bg-slate-100">
            Abbrechen
          </button>
        )}
      </div>
    </form>
  );
}

// "Describe what you need" → the AI drafts name, description and fields. Nothing is saved yet:
// the draft lands in the editor below, where the user checks and adjusts it.
function Assistant({ onSuggested }: { onSuggested: (s: DocTypeIn) => void }) {
  const [text, setText] = useState("");
  const [sample, setSample] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function suggest() {
    setBusy(true);
    setError(null);
    try {
      onSuggested(await api.suggestDocType(text.trim(), sample));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2 rounded-lg border border-violet-200 bg-violet-50/60 p-4">
      <p className="flex items-center gap-1.5 text-sm font-medium text-violet-900">
        <Sparkles className="h-4 w-4" /> Schema-Assistent: Was soll aus den Dokumenten extrahiert werden?
      </p>
      <textarea
        rows={3}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="z. B. „Aus unseren Mietverträgen brauchen wir Vermieter, Objekt, Fläche in m², Monatsmiete, Nebenkosten, Mietbeginn, Laufzeit, alle Kündigungsfristen und ob es eine Indexmiete gibt.“"
        className="w-full rounded-md border border-violet-200 bg-white px-3 py-2 text-sm focus:border-violet-500 focus:outline-none"
      />
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex cursor-pointer items-center gap-1.5 rounded-md border border-violet-200 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-violet-50">
          <FileText className="h-4 w-4 text-violet-700" />
          {sample ? sample.name : "Beispieldatei (optional)"}
          <input type="file" accept={ACCEPTED_FILES} hidden onChange={(e) => setSample(e.target.files?.[0] ?? null)} />
        </label>
        {sample && (
          <button type="button" onClick={() => setSample(null)} className="text-xs text-slate-500 hover:underline">
            entfernen
          </button>
        )}
        <button
          type="button"
          disabled={text.trim().length < 3 || busy}
          onClick={suggest}
          className="ml-auto flex items-center gap-1.5 rounded-lg bg-violet-700 px-4 py-2 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-50"
        >
          <Sparkles className="h-4 w-4" /> {busy ? "KI entwirft Schema…" : "Schema vorschlagen"}
        </button>
      </div>
      {error && <p className="text-sm text-red-700">{error}</p>}
      <p className="text-xs text-violet-900/70">Der Vorschlag wird unten eingetragen – bitte prüfen und anpassen, dann speichern.</p>
    </div>
  );
}
