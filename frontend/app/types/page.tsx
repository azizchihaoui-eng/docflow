"use client";

import { Copy, Download, Lock, Plus, Save, Trash2, X } from "lucide-react";
import { useState } from "react";
import {
  emptyEditing,
  FIELD_TYPE_LABELS,
  ROLE_LABELS,
  SchemaEditor,
  toDocTypeIn,
  type Editing,
} from "@/components/SchemaEditor";
import { api, type DocType } from "@/lib/api";
import { downloadExport } from "@/lib/download";
import { useAuth } from "@/lib/auth";
import { useDocTypes } from "@/lib/useDocTypes";

export default function TypesPage() {
  const docTypes = useDocTypes();
  const { isAdmin } = useAuth(); // admin-only actions are hidden (the API refuses them anyway)
  const [selected, setSelected] = useState<string | null>("invoice");
  const [editing, setEditing] = useState<Editing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const shown = docTypes.byKey(selected);

  function startNew(template?: DocType) {
    setError(null);
    setEditing(
      template
        ? {
            key: null,
            name: `${template.name} (eigene Variante)`,
            description: template.description,
            // A copied built-in becomes a normal custom type – its fields count as new
            fields: template.fields.map((f) => ({ ...f, isNew: true })),
          }
        : emptyEditing(),
    );
  }

  function startEdit(t: DocType) {
    setError(null);
    setEditing({ key: t.key, name: t.name, description: t.description, fields: t.fields.map((f) => ({ ...f, isNew: false })) });
  }

  async function save() {
    if (!editing) return;
    setError(null);
    const body = toDocTypeIn(editing);
    try {
      const saved = editing.key ? await api.updateDocType(editing.key, body) : await api.createDocType(body);
      await docTypes.reload();
      setEditing(null);
      setSelected(saved.key);
      setNotice(`„${saved.name}“ gespeichert – die KI erkennt diesen Typ ab dem nächsten Upload.`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function remove(t: DocType) {
    if (!confirm(`Typ „${t.name}“ und seine Prüfregeln löschen?`)) return;
    try {
      await api.deleteDocType(t.key);
      await docTypes.reload();
      setSelected("invoice");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function exportCsv(t: DocType) {
    if (!(await downloadExport(t.key, `freigegeben_${t.key}.csv`)))
      setNotice(`Noch kein Export für „${t.name}“ – zuerst ein Dokument dieses Typs freigeben.`);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-normal tracking-tight">Dokumenttypen</h1>
          <p className="mt-1 max-w-3xl text-sm text-slate-500">
            Jeder Typ ist ein Schema: welche Felder die KI extrahiert und welche Pflicht sind. Die KI erkennt den Typ
            beim Upload anhand der Beschreibung. Ein neuer Anwendungsfall ist damit Konfiguration – kein Code.
          </p>
        </div>
        {isAdmin && (
          <button
            onClick={() => startNew()}
            className="flex items-center gap-1.5 rounded-lg bg-blue-800 px-4 py-2 text-sm font-medium text-white hover:bg-blue-900"
          >
            <Plus className="h-4 w-4" /> Neuer Typ
          </button>
        )}
      </div>

      {(error || docTypes.error) && (
        <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error ?? docTypes.error}</div>
      )}
      {notice && (
        <div className="flex items-center justify-between rounded-lg bg-slate-100 px-4 py-2.5 text-sm text-slate-700">
          {notice}
          <button onClick={() => setNotice(null)} aria-label="Schließen">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        {/* Left: all types */}
        <nav className="space-y-2">
          {docTypes.types.map((t) => (
            <button
              key={t.key}
              onClick={() => {
                setSelected(t.key);
                setEditing(null);
              }}
              className={`w-full rounded-lg border p-3 text-left transition ${
                selected === t.key && !editing ? "border-blue-700 bg-blue-50" : "border-slate-200 bg-white hover:bg-slate-50"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">{t.name}</span>
                <span
                  className={`rounded px-1.5 py-0.5 text-[11px] ${
                    t.builtin ? "bg-slate-100 text-slate-600" : "bg-violet-100 text-violet-800"
                  }`}
                >
                  {t.builtin ? "Eingebaut" : "Eigener Typ"}
                </span>
              </div>
              <p className="mt-0.5 line-clamp-2 text-xs text-slate-500">{t.description}</p>
              <p className="mt-1 text-xs text-slate-400">{t.fields.length} Felder</p>
            </button>
          ))}
        </nav>

        {/* Right: details or editor */}
        <section className="min-w-0 rounded-lg border border-slate-200 bg-white p-5">
          {editing ? (
            <div className="space-y-3">
              <h2 className="text-xl font-normal">{editing.key ? "Typ bearbeiten" : "Neuer Dokumenttyp"}</h2>
              <SchemaEditor editing={editing} onChange={setEditing} onSave={save} onCancel={() => setEditing(null)} />
            </div>
          ) : shown ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-xl font-normal">{shown.name}</h2>
                  <p className="font-mono text-xs text-slate-400">{shown.key}</p>
                  <p className="mt-1 max-w-2xl text-sm text-slate-600">{shown.description}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <SmallButton onClick={() => exportCsv(shown)} icon={<Download className="h-4 w-4" />}>
                    CSV-Export
                  </SmallButton>
                  {!isAdmin ? null : shown.builtin ? (
                    <SmallButton onClick={() => startNew(shown)} icon={<Copy className="h-4 w-4" />}>
                      Als Vorlage kopieren
                    </SmallButton>
                  ) : (
                    <>
                      <SmallButton onClick={() => startEdit(shown)} icon={<Save className="h-4 w-4" />}>
                        Bearbeiten
                      </SmallButton>
                      <SmallButton onClick={() => remove(shown)} icon={<Trash2 className="h-4 w-4" />} danger>
                        Löschen
                      </SmallButton>
                    </>
                  )}
                </div>
              </div>

              {shown.key === "invoice" && (
                <p className="flex gap-2 rounded-lg bg-blue-50 p-3 text-sm text-blue-900">
                  <Lock className="mt-0.5 h-4 w-4 shrink-0" />
                  Rechnungen haben eine Sonderbehandlung: ein KI-Agent mit Prüfwerkzeugen (Stammdaten, Duplikate, Beträge,
                  IBAN) plus Guardrails. Hier sind die wichtigsten Felder aufgeführt.
                </p>
              )}

              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-slate-200 text-xs text-slate-500">
                    <tr>
                      <th className="py-2 pr-3 font-medium">Feld</th>
                      <th className="py-2 pr-3 font-medium">Typ</th>
                      <th className="py-2 pr-3 font-medium">Pflicht</th>
                      <th className="py-2 pr-3 font-medium">Listen-Spalte</th>
                      <th className="py-2 font-medium">Hinweis für die KI</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {shown.fields.map((f) => (
                      <tr key={f.key}>
                        <td className="py-2 pr-3">
                          {f.label}
                          <div className="font-mono text-[11px] text-slate-400">{f.key}</div>
                        </td>
                        <td className="py-2 pr-3">{FIELD_TYPE_LABELS[f.type]}</td>
                        <td className="py-2 pr-3">{f.required ? "✓" : ""}</td>
                        <td className="py-2 pr-3">{f.role ? ROLE_LABELS[f.role] : ""}</td>
                        <td className="py-2 text-slate-500">{f.description}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <p className="text-sm text-slate-400">Typ auswählen.</p>
          )}
        </section>
      </div>
    </div>
  );
}

function SmallButton({
  onClick,
  icon,
  children,
  danger,
}: {
  onClick: () => void;
  icon: React.ReactNode;
  children: React.ReactNode;
  danger?: boolean;
}) {
  return (
    <button
      onClick={onClick}
      className={`flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm ${
        danger ? "border-red-200 bg-white text-red-700 hover:bg-red-50" : "border-slate-200 bg-white hover:bg-slate-50"
      }`}
    >
      {icon}
      {children}
    </button>
  );
}
