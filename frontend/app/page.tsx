"use client";

import { ArrowRight, CircleAlert, TriangleAlert, Upload } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { STATUS_LABELS, StatusBadge } from "@/components/StatusBadge";
import { BarList, Card, ColumnChart, PageHeader, StatTile } from "@/components/ui";
import { api, type DocStatus, type DocumentListItem, type Overview } from "@/lib/api";
import { formatDayShort, formatDuration, formatUsd, formatDateTime } from "@/lib/format";
import { useDocTypes } from "@/lib/useDocTypes";

const STATUS_ORDER: DocStatus[] = ["needs_review", "ready", "approved", "processing", "uploaded", "failed"];

// Übersicht: what happened, what needs attention, what it cost – the first page a manager opens.
export default function OverviewPage() {
  const [data, setData] = useState<Overview | null>(null);
  const [recent, setRecent] = useState<DocumentListItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const docTypes = useDocTypes();

  useEffect(() => {
    Promise.all([api.overview(), api.listDocuments()])
      .then(([o, docs]) => {
        setData(o);
        setRecent(docs.slice(0, 6));
      })
      .catch((e) => setError(`Backend nicht erreichbar (${(e as Error).message})`));
  }, []);

  const attention = recent.filter((d) => d.status === "needs_review" || d.status === "failed");

  return (
    <div className="space-y-6">
      <PageHeader
        title="Übersicht"
        description="Dokumenteingang, offene Prüfungen und KI-Kosten auf einen Blick."
        actions={
          <Link
            href="/documents"
            className="flex items-center gap-1.5 rounded-lg bg-blue-800 px-4 py-2 text-sm font-medium text-white hover:bg-blue-900"
          >
            <Upload className="h-4 w-4" /> Dokumente hochladen
          </Link>
        }
      />

      {error && <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <StatTile label="Dokumente gesamt" value={data.documents} hint={`${data.pages_processed} Seiten gelesen`} />
            <StatTile
              label="Offene Prüfungen"
              value={data.open_reviews}
              hint={data.open_reviews ? <Link href="/documents" className="text-blue-700 hover:underline">Jetzt prüfen →</Link> : "Alles erledigt"}
            />
            <StatTile
              label="Ohne Nacharbeit"
              value={data.straight_through_rate == null ? "–" : `${Math.round(data.straight_through_rate * 100)} %`}
              hint="Dokumente ohne jeden Prüfhinweis"
            />
            <StatTile label="Ø Verarbeitungszeit" value={formatDuration(data.median_processing_s)} hint="Upload bis Prüfergebnis (Median)" />
            <StatTile
              label="KI-Kosten diesen Monat"
              value={formatUsd(data.month_cost_usd)}
              hint={<>Ø {formatUsd(data.avg_cost_per_document)} pro Dokument · <Link href="/costs" className="text-blue-700 hover:underline">Details</Link></>}
            />
          </div>

          <div className="grid gap-6 xl:grid-cols-[2fr_1fr]">
            <Card title="Eingegangene Dokumente" description="Uploads pro Tag, letzte 14 Tage">
              <ColumnChart
                label="Dokumente"
                format={(v) => String(Math.round(v))}
                data={data.per_day.map((d) => ({ key: d.day, label: formatDayShort(d.day), value: d.count }))}
              />
            </Card>
            <Card title="Nach Status">
              <ul className="space-y-2">
                {STATUS_ORDER.filter((s) => data.by_status[s]).map((s) => (
                  <li key={s} className="flex items-center justify-between">
                    <StatusBadge status={s} />
                    <span className="tabular-nums text-sm text-slate-900">
                      {data.by_status[s]} <span className="text-slate-400">{STATUS_LABELS[s]}</span>
                    </span>
                  </li>
                ))}
                {data.documents === 0 && <p className="text-sm text-slate-400">Noch keine Dokumente.</p>}
              </ul>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card title="Nach Dokumenttyp">
              <BarList items={data.by_type.map((t) => ({ key: t.key, label: docTypes.nameOf(t.key), value: t.count }))} />
            </Card>
            <Card title="Häufigste Prüfhinweise" description="Was Menschen am meisten nacharbeiten müssen">
              <BarList items={data.top_reasons.map((r) => ({ key: r.reason, label: r.reason, value: r.count, hint: r.reason }))} />
            </Card>
            <Card
              title="Braucht Aufmerksamkeit"
              actions={
                <Link href="/documents" className="flex items-center gap-1 text-xs text-blue-700 hover:underline">
                  Alle <ArrowRight className="h-3 w-3" />
                </Link>
              }
            >
              <ul className="space-y-2">
                {attention.map((d) => (
                  <li key={d.id}>
                    <Link href={`/documents/${d.id}`} className="flex gap-2.5 rounded-lg p-2 hover:bg-slate-50">
                      {d.status === "failed" ? (
                        <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                      ) : (
                        <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                      )}
                      <div className="min-w-0">
                        <p className="truncate text-sm text-slate-900">{d.filename}</p>
                        <p className="truncate text-xs text-slate-500">
                          {d.review_reasons[0] ?? "Verarbeitung fehlgeschlagen"} · {formatDateTime(d.created_at)}
                        </p>
                      </div>
                    </Link>
                  </li>
                ))}
                {attention.length === 0 && <p className="text-sm text-slate-400">Unter den neuesten Dokumenten ist nichts offen.</p>}
              </ul>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
