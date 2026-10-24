"use client";

import { useState } from "react";

// Small shared building blocks so every page has the same structure and look.
// Chart colours come from a validated categorical palette (slot order matters for colour-blind safety):
export const SERIES = ["#2a78d6", "#eb6834", "#1baf7a"] as const; // blue, orange, aqua

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-slate-500">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function Card({
  title,
  description,
  actions,
  children,
  className = "",
}: {
  title?: string;
  description?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    // min-w-0: as a grid item the card may shrink, so long text truncates instead of widening the page
    <section className={`min-w-0 rounded-xl border border-slate-200 bg-white p-5 shadow-sm shadow-slate-900/[0.03] ${className}`}>
      {(title || actions) && (
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            {title && <h2 className="text-sm font-semibold text-slate-900">{title}</h2>}
            {description && <p className="mt-0.5 text-xs text-slate-500">{description}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

// label · value · hint – the number is the chart (no bar chart for a single figure)
export function StatTile({ label, value, hint }: { label: string; value: React.ReactNode; hint?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03]">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-900">{value}</p>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  );
}

// Horizontal bars, one colour (the categories are not ordered, so no colour ramp), value at the tip.
export function BarList({
  items,
  format = String,
  color = SERIES[0],
}: {
  items: { key: string; label: React.ReactNode; value: number; hint?: string }[];
  format?: (v: number) => string;
  color?: string;
}) {
  const max = Math.max(...items.map((i) => i.value), 0) || 1;
  if (items.length === 0) return <p className="text-sm text-slate-400">Noch keine Daten.</p>;
  return (
    <ul className="space-y-2.5">
      {items.map((i) => (
        <li key={i.key} title={i.hint}>
          <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
            <span className="truncate text-slate-700">{i.label}</span>
            <span className="shrink-0 tabular-nums text-slate-900">{format(i.value)}</span>
          </div>
          <div className="h-2 rounded-full bg-slate-100">
            <div className="h-2 rounded-full" style={{ width: `${(i.value / max) * 100}%`, background: color }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

// Column chart for one series over time: thin columns, hairline grid, tooltip on hover,
// and a table view for exact values (accessibility + "what was it on the 14th?").
export function ColumnChart({
  data,
  format,
  tickFormat = format,
  label,
}: {
  data: { key: string; label: string; value: number; detail?: string }[];
  format: (v: number) => string;
  tickFormat?: (v: number) => string; // axis ticks are round numbers and need less precision
  label: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);
  const max = niceMax(Math.max(...data.map((d) => d.value), 0));
  const every = Math.ceil(data.length / 7); // ~7 x-axis labels, never crowded

  return (
    <div>
      <div className="mb-2 flex justify-end">
        <button onClick={() => setAsTable(!asTable)} className="text-xs text-slate-500 hover:text-slate-900 hover:underline">
          {asTable ? "Als Diagramm" : "Als Tabelle"}
        </button>
      </div>
      {asTable ? (
        <div className="max-h-64 overflow-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-slate-500">
              <tr>
                <th className="pb-1 font-medium">Tag</th>
                <th className="pb-1 text-right font-medium">{label}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {data.map((d) => (
                <tr key={d.key}>
                  <td className="py-1">{d.label}</td>
                  <td className="py-1 text-right">{format(d.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="relative flex gap-2">
          {/* y axis: 0, half, max – clean rounded ticks */}
          <div className="flex h-44 flex-col justify-between pb-5 text-right text-[11px] tabular-nums text-slate-400">
            <span>{tickFormat(max)}</span>
            <span>{tickFormat(max / 2)}</span>
            <span>{tickFormat(0)}</span>
          </div>
          <div className="relative flex-1">
            <div className="pointer-events-none absolute inset-x-0 top-0 h-39 border-t border-slate-100" />
            <div className="pointer-events-none absolute inset-x-0 top-[4.875rem] border-t border-slate-100" />
            <div className="flex h-39 items-end border-b border-slate-200" onMouseLeave={() => setHover(null)}>
              {data.map((d, i) => (
                // The whole slot is the hover target – bigger than the (thin) mark
                <div key={d.key} className="flex h-full flex-1 items-end justify-center" onMouseEnter={() => setHover(i)}>
                  <div
                    className="w-full max-w-6 rounded-t"
                    style={{
                      height: `${max ? (d.value / max) * 100 : 0}%`,
                      minHeight: d.value > 0 ? 2 : 0,
                      margin: "0 1px",
                      background: SERIES[0],
                      opacity: hover === null || hover === i ? 1 : 0.45,
                    }}
                  />
                </div>
              ))}
            </div>
            <div className="mt-1 flex h-4 text-[11px] text-slate-400">
              {data.map((d, i) => (
                <div key={d.key} className="flex-1 text-center">
                  {i % every === 0 ? d.label : ""}
                </div>
              ))}
            </div>
            {hover !== null && (
              <div
                className="pointer-events-none absolute top-0 z-10 -translate-x-1/2 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs shadow-md"
                style={{ left: `${((hover + 0.5) / data.length) * 100}%` }}
              >
                <p className="font-medium text-slate-900">{data[hover].label}</p>
                <p className="tabular-nums text-slate-600">
                  {label}: {format(data[hover].value)}
                </p>
                {data[hover].detail && <p className="text-slate-500">{data[hover].detail}</p>}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// One bar split into parts (e.g. input / thinking / output tokens) with a legend that carries the values.
export function StackedBar({ parts, format }: { parts: { label: string; value: number }[]; format: (v: number) => string }) {
  const total = parts.reduce((s, p) => s + p.value, 0);
  return (
    <div>
      <div className="flex h-3 gap-0.5 overflow-hidden rounded-full bg-slate-100">
        {total > 0 &&
          parts.map((p, i) =>
            p.value > 0 ? (
              <div key={p.label} title={`${p.label}: ${format(p.value)}`} style={{ width: `${(p.value / total) * 100}%`, background: SERIES[i] }} />
            ) : null,
          )}
      </div>
      <ul className="mt-3 space-y-1.5 text-sm">
        {parts.map((p, i) => (
          <li key={p.label} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: SERIES[i] }} />
            <span className="text-slate-600">{p.label}</span>
            <span className="ml-auto tabular-nums text-slate-900">
              {format(p.value)}
              {total > 0 && <span className="text-slate-400"> · {Math.round((p.value / total) * 100)} %</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// Round the axis maximum up to 1/2/5 × 10^n so ticks are clean numbers.
function niceMax(v: number): number {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}
