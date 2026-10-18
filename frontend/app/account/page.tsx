"use client";

import { useState } from "react";
import { Card, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { ROLE_LABELS, useAuth } from "@/lib/auth";
import { formatDateTime } from "@/lib/format";

export default function AccountPage() {
  const { user } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function change(e: React.FormEvent) {
    e.preventDefault();
    if (next !== repeat) {
      setMessage({ ok: false, text: "Die neuen Passwörter stimmen nicht überein." });
      return;
    }
    try {
      await api.changePassword(current, next);
      setCurrent("");
      setNext("");
      setRepeat("");
      setMessage({ ok: true, text: "Passwort geändert. Andere Geräte wurden abgemeldet." });
    } catch (err) {
      setMessage({ ok: false, text: (err as Error).message.replace(/^\d+: /, "") });
    }
  }

  if (!user) return null;
  const input = "w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none";
  return (
    <div className="max-w-2xl space-y-6">
      <PageHeader title="Mein Konto" />
      <Card title="Angemeldet als">
        <dl className="grid grid-cols-[140px_1fr] gap-y-2 text-sm">
          <dt className="text-slate-500">Name</dt>
          <dd>{user.name}</dd>
          <dt className="text-slate-500">E-Mail</dt>
          <dd>{user.email}</dd>
          <dt className="text-slate-500">Rolle</dt>
          <dd>{ROLE_LABELS[user.role]}</dd>
          <dt className="text-slate-500">Letzte Anmeldung</dt>
          <dd>{user.last_login_at ? formatDateTime(user.last_login_at) : "–"}</dd>
        </dl>
      </Card>
      <Card title="Passwort ändern" description="Mindestens 10 Zeichen. Danach werden alle anderen Geräte abgemeldet.">
        <form onSubmit={change} className="space-y-3">
          <input type="password" autoComplete="current-password" placeholder="Aktuelles Passwort" required
            value={current} onChange={(e) => setCurrent(e.target.value)} className={input} />
          <input type="password" autoComplete="new-password" placeholder="Neues Passwort" required minLength={10}
            value={next} onChange={(e) => setNext(e.target.value)} className={input} />
          <input type="password" autoComplete="new-password" placeholder="Neues Passwort wiederholen" required minLength={10}
            value={repeat} onChange={(e) => setRepeat(e.target.value)} className={input} />
          {message && (
            <p className={`rounded-md px-3 py-2 text-sm ${message.ok ? "bg-green-50 text-green-800" : "bg-red-50 text-red-700"}`}>
              {message.text}
            </p>
          )}
          <button className="rounded-lg bg-blue-800 px-4 py-2 text-sm font-medium text-white hover:bg-blue-900">
            Passwort ändern
          </button>
        </form>
      </Card>
    </div>
  );
}
