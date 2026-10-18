"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CallsTable } from "@/components/CallsTable";
import { BarList, Card, ColumnChart, PageHeader, StackedBar, StatTile } from "@/components/ui";
import { api, type CostSummary, type LlmCallRow } from "@/lib/api";
import { formatCompact, formatDayShort, formatMs, formatUsd, formatUsdTick } from "@/lib/format";
import { useDocTypes } from "@/lib/useDocTypes";

const PERIODS = [7, 30, 90] as const;

// KI-Kosten: every LLM call is logged with tokens, latency and an estimated price – this page
// answers "what does the AI cost us, for what, and which documents are expensive?".
export default function CostsPage() {
  const [days, setDays] = useState<number>(30);
  const [summary, setSummary] = useState<CostSummary | null>(null);
  const [calls, setCalls] = useState<LlmCallRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const docTypes = useDocTypes();

  useEffect(() => {
    Promise.all([api.costSummary(days), api.costCalls({ limit: 30 })])
      .then(([s, c]) => {
        setSummary(s);
        setCalls(c);
        setError(null);
      })
      .catch((e) => setError((e as Error).message));
  }, [days]);

  const typeName = (key: string) => (key === "ohne Dokument" ? "Ohne Dokument (Schema-Assistent)" : docTypes.nameOf(key));

  return (
    <div className="space-y-6">
      <PageHeader
        title="KI-Kosten"
        description={
          summary && (
            <>
              Jeder KI-Aufruf wird mit Tokens, Dauer und Kosten protokolliert. Kosten sind geschätzt aus den Preisen pro
              1 Mio. Tokens: Eingabe {formatUsd(summary.prices.input_per_m)}, Ausgabe und „Denken“{" "}
              {formatUsd(summary.prices.output_per_m)} (anpassbar in der .env).
            </>
          )
        }
        actions={
          <div className="flex rounded-lg border border-slate-200 bg-white p-1">
            {PERIODS.map((p) => (
              <button
                key={p}
                onClick={() => setDays(p)}
                className={`rounded-md px-3 py-1.5 text-sm ${days === p ? "bg-slate-900 text-white" : "text-slate-600 hover:text-slate-900"}`}
              >
                {p} Tage
              </button>
            ))}
          </div>
        }
      />

      {error && <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}

      {summary && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <StatTile label="Kosten diesen Monat" value={formatUsd(summary.month_cost_usd)} hint={`heute ${formatUsd(summary.today_cost_usd)}`} />
            <StatTile label={`Kosten ${days} Tage`} value={formatUsd(summary.total.cost_usd)} hint={`${summary.total.documents} Dokumente`} />
            <StatTile label="Ø pro Dokument" value={formatUsd(summary.total.avg_cost_per_document)} hint="alle KI-Schritte zusammen" />
            <StatTile
              label="KI-Aufrufe"
              value={summary.total.calls}
              hint={summary.total.errors ? `${summary.total.errors} fehlgeschlagen` : "keine Fehler"}
            />
            <StatTile label="Ø Antwortzeit" value={formatMs(summary.total.avg_latency_ms)} hint="pro erfolgreichem Aufruf" />
          </div>

          <div className="grid gap-6 xl:grid-cols-[2fr_1fr]">
            <Card title="Kosten pro Tag" description={`Letzte ${days} Tage, geschätzt in USD`}>
              <ColumnChart
                label="Kosten"
                format={formatUsd}
                tickFormat={formatUsdTick}
                data={summary.per_day.map((d) => ({
                  key: d.day,
                  label: formatDayShort(d.day),
                  value: d.cost_usd,
                  detail: `${d.calls} Aufrufe · ${formatCompact(d.tokens)} Tokens`,
                }))}
              />
            </Card>
            <Card title="Wofür die Tokens anfallen" description={`${formatCompact(summary.total.tokens)} Tokens gesamt`}>
              <StackedBar
                format={formatCompact}
                parts={[
                  { label: "Eingabe", value: summary.total.input_tokens },
                  { label: "Denken", value: summary.total.reasoning_tokens },
                  { label: "Ausgabe", value: summary.total.output_tokens },
                ]}
              />
              <p className="mt-4 text-xs text-slate-500">
                „Denken“ sind die internen Überlegungen des Modells vor der Antwort – unsichtbar, aber wie Ausgabe
                bezahlt. Bei kurzen Dokumenten oft der größte Kostenblock.
              </p>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card title="Nach Arbeitsschritt">
              <BarList format={formatUsd} items={summary.by_purpose.map((r) => ({ key: r.key, label: r.label, value: r.cost_usd, hint: `${r.calls} Aufrufe` }))} />
            </Card>
            <Card title="Nach Dokumenttyp">
              <BarList format={formatUsd} items={summary.by_doc_type.map((r) => ({ key: r.key, label: typeName(r.key), value: r.cost_usd, hint: `${r.calls} Aufrufe` }))} />
            </Card>
            <Card title="Nach Modell">
              <BarList format={formatUsd} items={summary.by_model.map((r) => ({ key: r.key, label: <span className="font-mono text-xs">{r.key}</span>, value: r.cost_usd, hint: `${r.calls} Aufrufe` }))} />
            </Card>
          </div>

          <Card title="Teuerste Dokumente" description={`Letzte ${days} Tage`}>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs text-slate-500">
                  <tr>
                    <th className="py-2 pr-3 font-medium">Dokument</th>
                    <th className="py-2 pr-3 font-medium">Typ</th>
                    <th className="py-2 pr-3 text-right font-medium">Seiten</th>
                    <th className="py-2 pr-3 text-right font-medium">Aufrufe</th>
                    <th className="py-2 pr-3 text-right font-medium">Tokens</th>
                    <th className="py-2 text-right font-medium">Kosten</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 tabular-nums">
                  {summary.top_documents.map((d) => (
                    <tr key={d.id}>
                      <td className="max-w-72 truncate py-2 pr-3">
                        <Link href={`/documents/${d.id}`} className="text-slate-900 hover:underline">
                          {d.filename}
                        </Link>
                      </td>
                      <td className="py-2 pr-3 text-slate-600">{docTypes.nameOf(d.doc_type)}</td>
                      <td className="py-2 pr-3 text-right">{d.page_count ?? "–"}</td>
                      <td className="py-2 pr-3 text-right">{d.calls}</td>
                      <td className="py-2 pr-3 text-right">{formatCompact(d.tokens)}</td>
                      <td className="py-2 text-right font-medium">{formatUsd(d.cost_usd)}</td>
                    </tr>
                  ))}
                  {summary.top_documents.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-6 text-center text-slate-400">Noch keine KI-Aufrufe protokolliert.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Card>

          <Card title="Letzte KI-Aufrufe" description="Einzelne Anfragen an das Modell">
            <CallsTable calls={calls} />
          </Card>
        </>
      )}
    </div>
  );
}
