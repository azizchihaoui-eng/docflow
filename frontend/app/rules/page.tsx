"use client";

import { Lock, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, type Rule, type RuleOptions } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useDocTypes } from "@/lib/useDocTypes";

// Mirrors the built-in checks in backend/app/agent.py and pipeline.py – shown so the user sees what is always checked.
const BUILT_IN = {
  Rechnungen: [
    "Netto + USt = Brutto, Positionen = Netto",
    "Rechnungsnummer vorhanden, kein Duplikat",
    "IBAN-Prüfsumme (mod 97)",
    "IBAN stimmt mit Stammdaten überein (Betrugsschutz)",
    "Lieferant ist in den Stammdaten",
  ],
  "Alle Dokumenttypen": [
    "Pflichtfelder des Schemas sind gefüllt",
    "KI-Sicherheit mindestens 0,7",
    "Dokumenttyp sicher erkannt (mindestens 70 %)",
  ],
};

const ALL = ""; // select value for "all document types"
const EMPTY = { name: "", doc_type: "invoice", field: "gross_amount", operator: "gt", value: "" };
type RuleForm = typeof EMPTY;

// Select a field (default: the type's first) and keep operator and value valid for its kind,
// e.g. switching from an amount to a text field turns ">" into "enthält".
function withField(f: RuleForm, o: RuleOptions | undefined, field?: string): RuleForm {
  const def = o?.fields.find((x) => x.key === field) ?? o?.fields[0];
  const kind = def?.kind ?? "text";
  const operatorOk = o?.operators.find((x) => x.key === f.operator)?.kinds.includes(kind);
  return {
    ...f,
    field: def?.key ?? "raw_text",
    operator: operatorOk ? f.operator : kind === "text" ? "contains" : kind === "boolean" ? "eq" : "gt",
    value: kind === "boolean" ? "ja" : def?.key === f.field ? f.value : "",
  };
}

export default function RulesPage() {
  const docTypes = useDocTypes();
  const { isAdmin } = useAuth(); // admin-only actions are hidden (the API refuses them anyway)
  const [rules, setRules] = useState<Rule[]>([]);
  // Field catalogue per document type ("" = all types), loaded on demand from the backend
  const [options, setOptions] = useState<Record<string, RuleOptions>>({});
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState<string | null>(null);

  const loadOptions = useCallback(async (docType: string) => {
    try {
      const o = await api.ruleOptions(docType || null);
      setOptions((prev) => ({ ...prev, [docType]: o }));
      return o;
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  const load = useCallback(async () => {
    try {
      const r = await api.listRules();
      setRules(r);
      // Labels for the table: one catalogue per type that has rules
      [...new Set(r.map((x) => x.doc_type ?? ALL))].forEach(loadOptions);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [loadOptions]);

  useEffect(() => {
    load();
  }, [load]);

  const current = options[form.doc_type];
  useEffect(() => {
    if (!current) loadOptions(form.doc_type);
  }, [form.doc_type, current, loadOptions]);

  const fieldLabel = (r: Rule) => options[r.doc_type ?? ALL]?.fields.find((f) => f.key === r.field)?.label ?? r.field;
  const opLabel = (key: string) => Object.values(options)[0]?.operators.find((o) => o.key === key)?.label ?? key;
  const kind = current?.fields.find((f) => f.key === form.field)?.kind ?? "number";
  // Only offer operators that make sense for the chosen field (e.g. no "enthält" for amounts).
  const operators = current?.operators.filter((o) => o.kinds.includes(kind)) ?? [];

  async function changeType(docType: string) {
    const o = options[docType] ?? (await loadOptions(docType));
    setForm((f) => withField({ ...f, doc_type: docType }, o));
  }

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.createRule({
        ...form,
        doc_type: form.doc_type || null,
        name: form.name.trim(),
        value: form.value.trim(),
        enabled: true,
      });
      setForm({ ...form, name: "", value: kind === "boolean" ? "ja" : "" });
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function act(p: Promise<unknown>) {
    try {
      await p;
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const input = "rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm focus:border-blue-500 focus:outline-none";

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-normal tracking-tight">Prüfregeln</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-500">
          Eigene Regeln je Dokumenttyp, die nach der KI deterministisch im Code geprüft werden. Trifft eine Regel zu,
          landet das Dokument mit Begründung in „Prüfen“. Datumsfelder werden als „Tage bis“ verglichen, z. B.
          Angebotsfrist &lt; 14. Neue Regeln gelten für neue Prüfungen – bestehende Dokumente über „Neu verarbeiten“
          erneut prüfen.
        </p>
      </div>

      {(error || docTypes.error) && (
        <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error ?? docTypes.error}</div>
      )}

      <div className="grid gap-8 xl:grid-cols-[1fr_340px]">
        <div className="space-y-4">
          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500">
                <tr>
                  <th className="px-4 py-3 font-medium">Aktiv</th>
                  <th className="px-3 py-3 font-medium">Name</th>
                  <th className="px-3 py-3 font-medium">Dokumenttyp</th>
                  <th className="px-3 py-3 font-medium">Bedingung</th>
                  <th className="w-12" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {rules.map((r) => (
                  <tr key={r.id} className={r.enabled ? "" : "text-slate-400"}>
                    <td className="px-4 py-3.5">
                      <button
                        role="switch"
                        aria-checked={r.enabled}
                        aria-label={`${r.name} ${r.enabled ? "deaktivieren" : "aktivieren"}`}
                        disabled={!isAdmin}
                        onClick={() => act(api.toggleRule(r.id, !r.enabled))}
                        className={`relative h-5 w-9 rounded-full transition ${r.enabled ? "bg-blue-700" : "bg-slate-300"}`}
                      >
                        <span
                          className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all ${
                            r.enabled ? "left-[18px]" : "left-0.5"
                          }`}
                        />
                      </button>
                    </td>
                    <td className="px-3 py-3.5 font-medium">{r.name}</td>
                    <td className="px-3 py-3.5">{r.doc_type ? docTypes.nameOf(r.doc_type) : "Alle"}</td>
                    <td className="px-3 py-3.5">
                      <span className="rounded bg-slate-100 px-2 py-1 font-mono text-xs text-slate-700">
                        {fieldLabel(r)} {opLabel(r.operator)} {r.value}
                      </span>
                    </td>
                    <td className="px-3 text-right">
                      {isAdmin && (
                        <button
                          aria-label={`${r.name} löschen`}
                          onClick={() => confirm(`Regel „${r.name}“ löschen?`) && act(api.deleteRule(r.id))}
                          className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
                {rules.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-10 text-center text-slate-400">
                      Noch keine eigenen Regeln.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          {isAdmin && (
          <form onSubmit={add} className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
            <h2 className="text-sm font-semibold">Neue Regel</h2>
            <div className="flex flex-wrap items-center gap-2">
              <input
                className={`${input} min-w-48 flex-1`}
                placeholder="Name, z. B. Hoher Betrag"
                required
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
              />
              <select className={input} value={form.doc_type} onChange={(e) => changeType(e.target.value)}>
                {docTypes.types.map((t) => (
                  <option key={t.key} value={t.key}>
                    {t.name}
                  </option>
                ))}
                <option value={ALL}>Alle Typen (nur Text)</option>
              </select>
              <select className={input} value={form.field} onChange={(e) => setForm(withField(form, current, e.target.value))}>
                {current?.fields.map((f) => (
                  <option key={f.key} value={f.key}>
                    {f.label}
                  </option>
                ))}
              </select>
              <select className={input} value={form.operator} onChange={(e) => setForm({ ...form, operator: e.target.value })}>
                {operators.map((o) => (
                  <option key={o.key} value={o.key}>
                    {o.label}
                  </option>
                ))}
              </select>
              {kind === "boolean" ? (
                <select className={input} value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })}>
                  <option value="ja">ja</option>
                  <option value="nein">nein</option>
                </select>
              ) : (
                <input
                  className={`${input} w-40`}
                  placeholder={kind === "number" ? "z. B. 5000" : "z. B. Mahnung"}
                  inputMode={kind === "number" ? "decimal" : "text"}
                  required
                  value={form.value}
                  onChange={(e) => setForm({ ...form, value: e.target.value })}
                />
              )}
              <button className="flex items-center gap-1.5 rounded-lg bg-blue-800 px-4 py-2 text-sm font-medium text-white hover:bg-blue-900">
                <Plus className="h-4 w-4" /> Hinzufügen
              </button>
            </div>
          </form>
          )}
        </div>

        <aside>
          <h2 className="mb-3 text-xl font-normal">Immer aktiv</h2>
          <div className="space-y-4 rounded-lg border border-slate-200 bg-white p-4">
            <p className="text-xs text-slate-500">
              Eingebaute Prüfungen – laufen im Code nach jeder KI-Verarbeitung, auch wenn das Modell sie vergisst.
            </p>
            {Object.entries(BUILT_IN).map(([group, checks]) => (
              <div key={group}>
                <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">{group}</p>
                <ul className="space-y-2 text-sm">
                  {checks.map((b) => (
                    <li key={b} className="flex gap-2">
                      <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                      {b}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </aside>
      </div>
    </div>
  );
}
