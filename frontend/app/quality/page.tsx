"use client";

import { Check, ChevronDown, ChevronRight, LoaderCircle, Play, X } from "lucide-react";
import Link from "next/link";
import { Fragment, useCallback, useEffect, useState } from "react";
import { Card, PageHeader, StatTile } from "@/components/ui";
import { api, type EvalCaseResult, type EvalRunRow, type EvalSetup, type EvalSummary } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDateTime, formatUsd } from "@/lib/format";
import { useDocTypes } from "@/lib/useDocTypes";

const POLL_MS = 2000;
const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)} %`);
const shortModel = (m: string) => m.replace(/^google\//, "");
const EFFORT_LABELS: Record<string, string> = { low: "wenig", medium: "mittel", high: "viel" };
// A run is identified by model + thinking level ("Denken"): both change accuracy, speed and cost.
const variant = (r: { model: string; reasoning_effort: string | null }) =>
  `${shortModel(r.model)} · Denken: ${r.reasoning_effort ? EFFORT_LABELS[r.reasoning_effort] ?? r.reasoning_effort : "Standard"}`;
const show = (v: unknown) => (v == null || v === "" ? "–" : Array.isArray(v) ? v.join(" · ") : String(v));

// Qualität: a golden set of sample PDFs with known correct values runs through the real
// pipeline; every answer is scored in code. Answers "how do you know the AI is right?" with numbers.
export default function QualityPage() {
  const { isAdmin } = useAuth(); // admin-only actions are hidden (the API refuses them anyway)
  const [setup, setSetup] = useState<EvalSetup | null>(null);
  const [runs, setRuns] = useState<EvalRunRow[]>([]);
  const [model, setModel] = useState("");
  const [effort, setEffort] = useState(""); // "" = the model's default thinking
  const [selected, setSelected] = useState<number | null>(null);
  const [detail, setDetail] = useState<(EvalRunRow & { results: EvalCaseResult[] }) | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadRuns = useCallback(async () => {
    try {
      const r = await api.evalRuns();
      setRuns(r);
      setSelected((s) => s ?? r[0]?.id ?? null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    api.evalSetup().then((s) => {
      setSetup(s);
      setModel(s.models[0]?.model ?? "");
    });
    loadRuns();
  }, [loadRuns]);

  const running = runs.some((r) => r.status === "running");
  useEffect(() => {
    if (!running) return;
    const t = setInterval(loadRuns, POLL_MS);
    return () => clearInterval(t);
  }, [running, loadRuns]);

  // Reload the selected run's details whenever the run list changes (progress while running)
  useEffect(() => {
    if (selected == null) return;
    api.evalRun(selected).then(setDetail).catch((e) => setError((e as Error).message));
  }, [selected, runs]);

  async function start() {
    setError(null);
    try {
      const { id } = await api.startEval(model, effort || null);
      setSelected(id);
      await loadRuns();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  // Latest finished run per model + thinking level = the comparison
  const latest = new Map<string, EvalRunRow>();
  for (const r of runs) if (r.status === "done" && !latest.has(variant(r))) latest.set(variant(r), r);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Qualität"
        description={
          <>
            Wie oft liegt die KI richtig? Ein Testsatz aus {setup?.cases.length ?? "…"} Beispieldokumenten (PDF, Scan, Word, Excel) mit bekannten
            richtigen Werten läuft durch die echte Verarbeitung; jedes Ergebnis wird im Code bewertet. So lassen sich
            auch Modelle nach Genauigkeit und Kosten vergleichen.
          </>
        }
        actions={
          isAdmin && (
          <>
            <select
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
            >
              {setup?.models.map((m) => (
                <option key={m.model} value={m.model}>
                  {shortModel(m.model)}
                  {m.price ? ` · ${m.price[0]} / ${m.price[1]} $ pro 1 Mio.` : ""}
                </option>
              ))}
            </select>
            <select
              value={effort}
              onChange={(e) => setEffort(e.target.value)}
              title="Wie viel das Modell vor der Antwort „nachdenken“ darf"
              className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
            >
              <option value="">Denken: Standard</option>
              {setup?.reasoning_efforts.map((e) => (
                <option key={e} value={e}>
                  Denken: {EFFORT_LABELS[e] ?? e}
                </option>
              ))}
            </select>
            <button
              onClick={start}
              disabled={running || !model}
              className="flex items-center gap-1.5 rounded-lg bg-blue-800 px-4 py-2 text-sm font-medium text-white hover:bg-blue-900 disabled:opacity-50"
            >
              {running ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              {running ? "Evaluation läuft…" : "Evaluation starten"}
            </button>
          </>
          )
        }
      />

      {error && <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}

      <Card title="Modellvergleich" description="Jeweils der letzte abgeschlossene Lauf pro Modell">
        {latest.size === 0 ? (
          <p className="text-sm text-slate-400">Noch kein abgeschlossener Lauf – oben eine Evaluation starten.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs text-slate-500">
                <tr>
                  <th className="py-2 pr-3 font-medium">Modell · Denken</th>
                  <th className="py-2 pr-3 text-right font-medium">Felder richtig</th>
                  <th className="py-2 pr-3 text-right font-medium">Typ erkannt</th>
                  <th className="py-2 pr-3 text-right font-medium">Status richtig</th>
                  <th className="py-2 pr-3 text-right font-medium">Befunde gefunden</th>
                  <th className="py-2 pr-3 text-right font-medium">Seitenangabe</th>
                  <th className="py-2 pr-3 text-right font-medium">Ø Kosten / Dok.</th>
                  <th className="py-2 text-right font-medium">Ø Zeit / Dok.</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 tabular-nums">
                {[...latest.entries()].map(([key, r]) => (
                  <tr key={key} className="cursor-pointer hover:bg-slate-50" onClick={() => setSelected(r.id)}>
                    <td className="py-2.5 pr-3 font-mono text-xs">{key}</td>
                    <td className="py-2.5 pr-3 text-right font-semibold">{pct(r.summary?.fields)}</td>
                    <td className="py-2.5 pr-3 text-right">{pct(r.summary?.doc_type)}</td>
                    <td className="py-2.5 pr-3 text-right">{pct(r.summary?.status)}</td>
                    <td className="py-2.5 pr-3 text-right">{pct(r.summary?.findings)}</td>
                    <td className="py-2.5 pr-3 text-right">{pct(r.summary?.pages)}</td>
                    <td className="py-2.5 pr-3 text-right">{formatUsd(r.summary?.avg_cost_per_document)}</td>
                    <td className="py-2.5 text-right">{r.summary?.avg_seconds.toLocaleString("de-DE")} s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {detail && <RunDetail run={detail} />}

      <Card title="Alle Läufe">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs text-slate-500">
              <tr>
                <th className="py-2 pr-3 font-medium">#</th>
                <th className="py-2 pr-3 font-medium">Gestartet</th>
                <th className="py-2 pr-3 font-medium">Modell</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 pr-3 text-right font-medium">Felder</th>
                <th className="py-2 pr-3 text-right font-medium">Fehlerfrei</th>
                <th className="py-2 text-right font-medium">Kosten</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {runs.map((r) => (
                <tr
                  key={r.id}
                  onClick={() => setSelected(r.id)}
                  className={`cursor-pointer ${selected === r.id ? "bg-blue-50/60" : "hover:bg-slate-50"}`}
                >
                  <td className="py-2 pr-3 text-slate-500">{r.id}</td>
                  <td className="py-2 pr-3">{formatDateTime(r.created_at)}</td>
                  <td className="py-2 pr-3 font-mono text-xs">{variant(r)}</td>
                  <td className="py-2 pr-3" title={r.error ?? undefined}>
                    {r.status === "running" ? `läuft ${r.done_cases}/${r.total_cases}` : r.status === "done" ? "fertig" : "fehlgeschlagen"}
                  </td>
                  <td className="py-2 pr-3 text-right">{pct(r.summary?.fields)}</td>
                  <td className="py-2 pr-3 text-right">{r.summary ? `${r.summary.cases_perfect}/${r.total_cases}` : "–"}</td>
                  <td className="py-2 text-right">{formatUsd(r.summary?.cost_usd)}</td>
                </tr>
              ))}
              {runs.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-slate-400">Noch keine Läufe.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function RunDetail({ run }: { run: EvalRunRow & { results: EvalCaseResult[] } }) {
  const [open, setOpen] = useState<string | null>(null);
  const docTypes = useDocTypes();
  const s: EvalSummary | null = run.summary;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline gap-x-3">
        <h2 className="text-lg font-semibold">Lauf #{run.id}</h2>
        <span className="font-mono text-xs text-slate-500">{variant(run)}</span>
        {run.status === "running" && (
          <span className="flex items-center gap-1.5 text-sm text-blue-700">
            <LoaderCircle className="h-4 w-4 animate-spin" /> {run.done_cases} von {run.total_cases} Dokumenten
          </span>
        )}
        {run.error && <span className="text-sm text-red-700">{run.error}</span>}
      </div>
      {s && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
          <StatTile label="Felder richtig" value={pct(s.fields)} hint="Werte exakt bzw. sinngleich" />
          <StatTile label="Typ / Status richtig" value={`${pct(s.doc_type)} / ${pct(s.status)}`} hint="Klassifikation und Ergebnis" />
          <StatTile label="Befunde gefunden" value={pct(s.findings)} hint="z. B. IBAN-Betrug, Duplikat, Regeln" />
          <StatTile label="Fehlerfreie Dokumente" value={`${s.cases_perfect} / ${run.results.length}`} hint="alles richtig" />
          <StatTile label="Kosten des Laufs" value={formatUsd(s.cost_usd)} hint={`Ø ${formatUsd(s.avg_cost_per_document)} pro Dokument`} />
        </div>
      )}
      <Card title="Ergebnisse je Dokument" description="Zeile anklicken für die Abweichungen">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs text-slate-500">
              <tr>
                <th className="w-6" />
                <th className="py-2 pr-3 font-medium">Fall</th>
                <th className="py-2 pr-3 font-medium">Typ</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 pr-3 text-right font-medium">Felder</th>
                <th className="py-2 pr-3 text-right font-medium">Befunde</th>
                <th className="py-2 pr-3 text-right font-medium">Seiten</th>
                <th className="py-2 pr-3 text-right font-medium">Kosten</th>
                <th className="py-2 text-right font-medium">Zeit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {run.results.map((r) => {
                const sc = r.scores;
                const okFields = sc.fields.filter((f) => f.ok).length;
                const okFindings = sc.findings.filter((f) => f.ok).length;
                const okPages = sc.pages.filter((p) => p.ok).length;
                const isOpen = open === r.case_id;
                return (
                  <Fragment key={r.case_id}>
                    <tr className="cursor-pointer hover:bg-slate-50" onClick={() => setOpen(isOpen ? null : r.case_id)}>
                      <td className="py-2 text-slate-400">{isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}</td>
                      <td className="py-2 pr-3">
                        <span className="text-slate-900">{r.case_id}</span>
                        <div className="text-xs text-slate-500">{r.filename}</div>
                      </td>
                      <td className="py-2 pr-3"><Mark ok={sc.type_ok} label={docTypes.nameOf(sc.actual_type)} /></td>
                      <td className="py-2 pr-3"><Mark ok={sc.status_ok} label={sc.actual_status === "needs_review" ? "Prüfen" : sc.actual_status === "ready" ? "Bereit" : sc.actual_status} /></td>
                      <td className={`py-2 pr-3 text-right ${okFields < sc.fields.length ? "text-red-700" : ""}`}>{okFields}/{sc.fields.length}</td>
                      <td className={`py-2 pr-3 text-right ${okFindings < sc.findings.length ? "text-red-700" : ""}`}>{sc.findings.length ? `${okFindings}/${sc.findings.length}` : "–"}</td>
                      <td className={`py-2 pr-3 text-right ${okPages < sc.pages.length ? "text-red-700" : ""}`}>{sc.pages.length ? `${okPages}/${sc.pages.length}` : "–"}</td>
                      <td className="py-2 pr-3 text-right">{formatUsd(r.cost_usd)}</td>
                      <td className="py-2 text-right">{r.duration_s.toLocaleString("de-DE")} s</td>
                    </tr>
                    {isOpen && (
                      <tr>
                        <td />
                        <td colSpan={8} className="pb-4">
                          <table className="w-full text-xs">
                            <thead className="text-left text-slate-500">
                              <tr>
                                <th className="py-1 pr-3 font-medium">Feld</th>
                                <th className="py-1 pr-3 font-medium">Erwartet</th>
                                <th className="py-1 pr-3 font-medium">Erkannt</th>
                                <th className="py-1 font-medium" />
                              </tr>
                            </thead>
                            <tbody>
                              {[...sc.fields, ...sc.pages.map((p) => ({ ...p, field: `${p.field} (Seite)` }))].map((f) => (
                                <tr key={f.field} className={f.ok ? "" : "bg-red-50"}>
                                  <td className="py-1 pr-3 font-mono">{f.field}</td>
                                  <td className="py-1 pr-3">{show(f.expected)}</td>
                                  <td className="py-1 pr-3">{show(f.actual)}</td>
                                  <td className="py-1"><Mark ok={f.ok} /></td>
                                </tr>
                              ))}
                              {sc.findings.map((f) => (
                                <tr key={f.expected.join()} className={f.ok ? "" : "bg-red-50"}>
                                  <td className="py-1 pr-3">Befund</td>
                                  <td className="py-1 pr-3">enthält „{f.expected.join("“ oder „")}“</td>
                                  <td className="py-1 pr-3 text-slate-500">{sc.reasons.join(" | ") || "–"}</td>
                                  <td className="py-1"><Mark ok={f.ok} /></td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                          <Link href={`/documents/${r.document_id}`} className="mt-2 inline-block text-xs text-blue-700 hover:underline">
                            Dokument dieses Laufs öffnen →
                          </Link>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

// ✓/✗ always with a text label for screen readers – never colour alone
function Mark({ ok, label }: { ok: boolean; label?: string }) {
  return (
    <span className={`inline-flex items-center gap-1 ${ok ? "text-green-700" : "text-red-700"}`}>
      {ok ? <Check className="h-3.5 w-3.5" aria-label="richtig" /> : <X className="h-3.5 w-3.5" aria-label="falsch" />}
      {label && <span className="text-slate-700">{label}</span>}
    </span>
  );
}
