"use client";

import { useEffect, useState } from "react";
import { api, type Supplier } from "@/lib/api";
import { useAuth } from "@/lib/auth";

// Master data the agent compares invoices against (name, VAT ID, IBAN).
export default function SuppliersPage() {
  const { isAdmin } = useAuth(); // admin-only actions are hidden (the API refuses them anyway)
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [form, setForm] = useState({ name: "", vat_id: "", iban: "" });
  const [error, setError] = useState<string | null>(null);

  const load = () =>
    api
      .listSuppliers()
      .then(setSuppliers)
      .catch((e) => setError((e as Error).message));

  useEffect(() => {
    load();
  }, []);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api.createSupplier({
        name: form.name.trim(),
        vat_id: form.vat_id.trim() || null,
        // IBANs are compared without spaces in the backend, store them compact too
        iban: form.iban.replace(/\s/g, "").toUpperCase() || null,
      });
      setForm({ name: "", vat_id: "", iban: "" });
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const input = "rounded-md border border-slate-300 px-2.5 py-1.5 text-sm focus:border-blue-500 focus:outline-none";

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-normal tracking-tight">Lieferanten (Stammdaten)</h1>
        <p className="mt-1 text-sm text-slate-500">
          Der Agent gleicht Lieferant und IBAN jeder Rechnung mit diesen Daten ab.
        </p>
      </div>

      {error && <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}

      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">Name</th>
              <th className="px-4 py-3">USt-IdNr.</th>
              <th className="px-4 py-3">IBAN</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {suppliers.map((s) => (
              <tr key={s.id}>
                <td className="px-4 py-3 font-medium">{s.name}</td>
                <td className="px-4 py-3 font-mono text-xs">{s.vat_id ?? "–"}</td>
                <td className="px-4 py-3 font-mono text-xs">{s.iban ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {isAdmin && (
      <form onSubmit={add} className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-4">
        <input className={`${input} min-w-56 flex-1`} placeholder="Name *" required value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <input className={`${input} w-40 font-mono`} placeholder="USt-IdNr." value={form.vat_id}
          onChange={(e) => setForm({ ...form, vat_id: e.target.value })} />
        <input className={`${input} w-72 font-mono`} placeholder="IBAN" value={form.iban}
          onChange={(e) => setForm({ ...form, iban: e.target.value })} />
        <button className="rounded-lg bg-blue-800 px-4 py-2 text-sm font-medium text-white hover:bg-blue-900">
          Hinzufügen
        </button>
      </form>
      )}
    </div>
  );
}
