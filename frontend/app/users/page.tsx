"use client";

import { Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Card, PageHeader } from "@/components/ui";
import { api, type Role, type User } from "@/lib/api";
import { ROLE_LABELS, useAuth } from "@/lib/auth";
import { formatDateTime } from "@/lib/format";

const EMPTY = { email: "", name: "", role: "reviewer" as Role, password: "", document_limit: "", question_limit: "" };

// "" in an input = unlimited (null for the API)
const toLimit = (v: string) => (v.trim() === "" ? null : Math.max(0, Math.floor(Number(v))));

// Benutzerverwaltung (admins only – the API refuses everyone else with 403).
// Invite-only: nobody can sign up; the admin creates users and can limit test accounts.
export default function UsersPage() {
  const { user: me, isAdmin } = useAuth();
  const [users, setUsers] = useState<User[]>([]);
  const [form, setForm] = useState(EMPTY);
  const [editing, setEditing] = useState<{ id: number; document_limit: string; question_limit: string } | null>(null);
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
      return true;
    } catch (e) {
      setError((e as Error).message.replace(/^\d+: /, ""));
      return false;
    }
  }

  if (!isAdmin) return <p className="text-sm text-slate-500">Nur für Administratoren.</p>;
  const input = "rounded-md border border-slate-300 px-2.5 py-1.5 text-sm focus:border-blue-500 focus:outline-none";
  const limitText = (used: number, limit: number | null) => (limit === null ? "unbegrenzt" : `${used} / ${limit}`);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Benutzer"
        description="Nur eingeladene Benutzer: Es gibt keine Registrierung, Konten legt ein Administrator an. Administratoren verwalten Benutzer, Schemas, Regeln und Stammdaten und dürfen Dokumente löschen. Sachbearbeiter laden hoch, prüfen, korrigieren und geben frei. Testzugänge lassen sich auf eine Anzahl Dokumente und Fragen begrenzen."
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
                <th className="py-2 pr-3 font-medium">Dokumente</th>
                <th className="py-2 pr-3 font-medium">Fragen</th>
                <th className="py-2 pr-3 font-medium">Letzte Anmeldung</th>
                <th className="py-2 font-medium" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => {
                const isEditing = editing?.id === u.id;
                return (
                  <tr key={u.id} className={u.active ? "" : "text-slate-400"}>
                    <td className="py-2.5 pr-3 font-medium">
                      {u.name} {u.id === me?.id && <span className="text-xs font-normal text-slate-400">(Sie)</span>}
                      {!u.active && <span className="ml-1 text-xs font-normal">(deaktiviert)</span>}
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
                    {isEditing ? (
                      <>
                        <td className="py-2.5 pr-3">
                          <input className={`${input} w-24`} type="number" min={0} placeholder="unbegrenzt" value={editing.document_limit}
                            onChange={(e) => setEditing({ ...editing, document_limit: e.target.value })} />
                        </td>
                        <td className="py-2.5 pr-3">
                          <input className={`${input} w-24`} type="number" min={0} placeholder="unbegrenzt" value={editing.question_limit}
                            onChange={(e) => setEditing({ ...editing, question_limit: e.target.value })} />
                        </td>
                      </>
                    ) : (
                      <>
                        <td className="py-2.5 pr-3 tabular-nums">{limitText(u.documents_used, u.document_limit)}</td>
                        <td className="py-2.5 pr-3 tabular-nums">{limitText(u.questions_used, u.question_limit)}</td>
                      </>
                    )}
                    <td className="py-2.5 pr-3 text-slate-500">{u.last_login_at ? formatDateTime(u.last_login_at) : "–"}</td>
                    <td className="space-x-3 whitespace-nowrap py-2.5 text-right text-sm">
                      {isEditing ? (
                        <>
                          <button
                            className="text-blue-700 hover:underline"
                            onClick={async () => {
                              const ok = await act(
                                api.updateUser(u.id, {
                                  document_limit: toLimit(editing.document_limit),
                                  question_limit: toLimit(editing.question_limit),
                                }),
                                "Limits gespeichert.",
                              );
                              if (ok) setEditing(null);
                            }}
                          >
                            Speichern
                          </button>
                          <button className="text-slate-500 hover:underline" onClick={() => setEditing(null)}>
                            Abbrechen
                          </button>
                        </>
                      ) : (
                        <>
                          {u.id !== me?.id && (
                            <button
                              className="text-blue-700 hover:underline"
                              onClick={() =>
                                setEditing({
                                  id: u.id,
                                  document_limit: u.document_limit?.toString() ?? "",
                                  question_limit: u.question_limit?.toString() ?? "",
                                })
                              }
                            >
                              Limits
                            </button>
                          )}
                          {(u.document_limit !== null || u.question_limit !== null) && (
                            <button
                              className="text-blue-700 hover:underline"
                              onClick={() => act(api.updateUser(u.id, { reset_usage: true }), "Zähler zurückgesetzt.")}
                            >
                              Zähler zurücksetzen
                            </button>
                          )}
                          <button
                            className="text-blue-700 hover:underline"
                            onClick={() => {
                              const pw = prompt(`Neues Passwort für ${u.name} (mind. 10 Zeichen):`);
                              if (pw) act(api.updateUser(u.id, { password: pw }), "Passwort zurückgesetzt – der Benutzer wurde überall abgemeldet.");
                            }}
                          >
                            Passwort
                          </button>
                          {u.id !== me?.id && (
                            <button
                              className={u.active ? "text-red-700 hover:underline" : "text-green-700 hover:underline"}
                              onClick={() => act(api.updateUser(u.id, { active: !u.active }), u.active ? "Deaktiviert und abgemeldet." : "Aktiviert.")}
                            >
                              {u.active ? "Deaktivieren" : "Aktivieren"}
                            </button>
                          )}
                        </>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <Card
        title="Benutzer einladen"
        description="Das Startpasswort bitte sicher übermitteln. Leere Limits = unbegrenzt. Konten mit Limit sind Testzugänge: Sie können ihr Passwort nicht selbst ändern."
      >
        <form
          className="flex flex-wrap gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            const ok = await act(
              api.createUser({
                email: form.email,
                name: form.name,
                role: form.role,
                password: form.password,
                document_limit: toLimit(form.document_limit),
                question_limit: toLimit(form.question_limit),
              }),
              `${form.name} angelegt.`,
            );
            if (ok) setForm(EMPTY);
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
          <input className={`${input} w-48`} type="password" autoComplete="new-password" placeholder="Startpasswort (mind. 10)"
            required minLength={10} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          <input className={`${input} w-36`} type="number" min={0} placeholder="Max. Dokumente" value={form.document_limit}
            onChange={(e) => setForm({ ...form, document_limit: e.target.value })} />
          <input className={`${input} w-32`} type="number" min={0} placeholder="Max. Fragen" value={form.question_limit}
            onChange={(e) => setForm({ ...form, question_limit: e.target.value })} />
          <button className="flex items-center gap-1.5 rounded-lg bg-blue-800 px-4 py-2 text-sm font-medium text-white hover:bg-blue-900">
            <Plus className="h-4 w-4" /> Anlegen
          </button>
        </form>
      </Card>
    </div>
  );
}
