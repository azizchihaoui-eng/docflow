"use client";

import { Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Card, PageHeader } from "@/components/ui";
import { api, type Role, type User } from "@/lib/api";
import { ROLE_LABELS, useAuth } from "@/lib/auth";
import { formatDateTime } from "@/lib/format";

const EMPTY = { email: "", name: "", role: "reviewer" as Role, password: "" };

// Benutzerverwaltung (admins only – the API refuses everyone else with 403).
export default function UsersPage() {
  const { user: me, isAdmin } = useAuth();
  const [users, setUsers] = useState<User[]>([]);
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(
    () => api.listUsers().then(setUsers).catch((e) => setError((e as Error).message)),
    [],
  );
  useEffect(() => {
    if (isAdmin) load();
  }, [isAdmin, load]);

  async function act(p: Promise<unknown>, done?: string) {
    setError(null);
    setNotice(null);
    try {
      await p;
      if (done) setNotice(done);
      load();
    } catch (e) {
      setError((e as Error).message.replace(/^\d+: /, ""));
    }
  }

  if (!isAdmin) return <p className="text-sm text-slate-500">Nur für Administratoren.</p>;
  const input = "rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Benutzer"
        description="Administratoren verwalten Benutzer, Schemas, Regeln und Stammdaten und dürfen Dokumente löschen. Sachbearbeiter laden hoch, prüfen, korrigieren und geben frei."
      />
      {error && <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
      {notice && <div className="rounded-lg bg-green-50 px-4 py-3 text-sm text-green-800">{notice}</div>}

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs text-slate-500">
              <tr>
                <th className="py-2 pr-3 font-medium">Name</th>
                <th className="py-2 pr-3 font-medium">E-Mail</th>
                <th className="py-2 pr-3 font-medium">Rolle</th>
                <th className="py-2 pr-3 font-medium">Letzte Anmeldung</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 font-medium" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => (
                <tr key={u.id} className={u.active ? "" : "text-slate-400"}>
                  <td className="py-2.5 pr-3 font-medium">
                    {u.name} {u.id === me?.id && <span className="text-xs font-normal text-slate-400">(Sie)</span>}
                  </td>
                  <td className="py-2.5 pr-3">{u.email}</td>
                  <td className="py-2.5 pr-3">
                    <select
                      value={u.role}
                      disabled={u.id === me?.id}
                      onChange={(e) => act(api.updateUser(u.id, { role: e.target.value as Role }), "Rolle geändert.")}
                      className="rounded-md border border-slate-200 bg-white px-2 py-1 text-sm"
                    >
                      {Object.entries(ROLE_LABELS).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="py-2.5 pr-3 text-slate-500">{u.last_login_at ? formatDateTime(u.last_login_at) : "–"}</td>
                  <td className="py-2.5 pr-3">{u.active ? "aktiv" : "deaktiviert"}</td>
                  <td className="space-x-3 py-2.5 text-right text-sm">
                    <button
                      className="text-blue-700 hover:underline"
                      onClick={() => {
                        const pw = prompt(`Neues Passwort für ${u.name} (mind. 10 Zeichen):`);
                        if (pw) act(api.updateUser(u.id, { password: pw }), "Passwort zurückgesetzt – der Benutzer wurde überall abgemeldet.");
                      }}
                    >
                      Passwort zurücksetzen
                    </button>
                    {u.id !== me?.id && (
                      <button
                        className={u.active ? "text-red-700 hover:underline" : "text-green-700 hover:underline"}
                        onClick={() => act(api.updateUser(u.id, { active: !u.active }), u.active ? "Deaktiviert und abgemeldet." : "Aktiviert.")}
                      >
                        {u.active ? "Deaktivieren" : "Aktivieren"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Neuer Benutzer" description="Das Startpasswort bitte sicher übermitteln; der Benutzer kann es unter „Mein Konto“ ändern.">
        <form
          className="flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            act(api.createUser(form), `${form.name} angelegt.`).then(() => setForm(EMPTY));
          }}
        >
          <input className={`${input} min-w-40 flex-1`} placeholder="Name" required value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <input className={`${input} min-w-56 flex-1`} type="email" placeholder="E-Mail" required value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })} />
          <select className={input} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
            {Object.entries(ROLE_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <input className={`${input} w-56`} type="password" autoComplete="new-password" placeholder="Startpasswort (mind. 10)"
            required minLength={10} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          <button className="flex items-center gap-1.5 rounded-lg bg-blue-800 px-4 py-2 text-sm font-medium text-white hover:bg-blue-900">
            <Plus className="h-4 w-4" /> Anlegen
          </button>
        </form>
      </Card>
    </div>
  );
}
