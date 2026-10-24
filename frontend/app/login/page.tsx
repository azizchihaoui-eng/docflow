"use client";

import { LoaderCircle, LockKeyhole, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Wake the backend as soon as the page opens: on free hosting it sleeps when idle and needs up to a
  // minute. Reads are retried automatically, the login itself (a POST) is not – so we wait for this first.
  const [server, setServer] = useState<"waking" | "ready" | "down">("waking");
  useEffect(() => {
    api.health().then(() => setServer("ready")).catch(() => setServer("down"));
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(email.trim(), password);
      // Full reload: the app shell then loads the user with the new session cookie
      const next = new URLSearchParams(window.location.search).get("next");
      window.location.href = next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
    } catch (err) {
      // "401: E-Mail oder Passwort falsch." -> show the text only
      setError((err as Error).message.replace(/^\d+: /, ""));
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <div className="w-full max-w-sm space-y-6">
        <div className="text-center">
          <p className="text-2xl font-semibold tracking-tight">
            Doc<span className="text-blue-700">Flow</span>
          </p>
          <p className="mt-1 text-sm text-slate-500">KI-gestützte Dokumentenverarbeitung</p>
        </div>
        <form onSubmit={submit} className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h1 className="flex items-center gap-2 text-lg font-semibold">
            <LockKeyhole className="h-5 w-5 text-blue-700" /> Anmelden
          </h1>
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-500">E-Mail</span>
            <input
              type="email"
              autoComplete="username"
              required
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-500">Passwort</span>
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
          </label>
          {error && <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
          {server === "waking" && (
            <p className="flex items-center gap-2 rounded-md bg-blue-50 px-3 py-2 text-sm text-blue-800">
              <LoaderCircle className="h-4 w-4 shrink-0 animate-spin" /> Server wird gestartet – das kann beim ersten
              Aufruf bis zu einer Minute dauern.
            </p>
          )}
          {server === "down" && (
            <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
              Server antwortet gerade nicht. Bitte die Seite in einer Minute neu laden.
            </p>
          )}
          <button
            disabled={busy || server !== "ready"}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-blue-800 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-900 disabled:opacity-60"
          >
            {busy && <LoaderCircle className="h-4 w-4 animate-spin" />} Anmelden
          </button>
        </form>
        <p className="flex items-center justify-center gap-1.5 text-xs text-slate-400">
          <ShieldCheck className="h-3.5 w-3.5" /> KI-Verarbeitung ausschließlich in der EU
        </p>
      </div>
    </div>
  );
}
