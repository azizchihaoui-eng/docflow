// German number/date formatting and labels for the UI.

import type { InvoiceData } from "./api";

export const TYPE_LABELS: Record<InvoiceData["document_type"], string> = {
  invoice: "Rechnung",
  credit_note: "Gutschrift",
  delivery_note: "Lieferschein",
  other: "Sonstiges",
};

export function formatMoney(amount: number | null | undefined, currency?: string | null): string {
  if (amount == null) return "–";
  try {
    return new Intl.NumberFormat("de-DE", { style: "currency", currency: currency || "EUR" }).format(amount);
  } catch {
    // The LLM might return an unknown currency code – don't crash the table for that.
    return `${amount.toFixed(2)} ${currency ?? ""}`.trim();
  }
}

// LLM costs are tiny per call – show enough decimals to be meaningful.
export function formatUsd(v: number | null | undefined): string {
  if (v == null) return "–";
  const digits = v === 0 ? 2 : v < 0.01 ? 4 : v < 1 ? 3 : 2;
  return new Intl.NumberFormat("de-DE", { style: "currency", currency: "USD", minimumFractionDigits: digits, maximumFractionDigits: digits }).format(v);
}

// Axis ticks: 0,1 $ / 0,05 $ / 0 $ – no padded decimals
export function formatUsdTick(v: number): string {
  const max = v === 0 ? 0 : v < 0.01 ? 4 : v < 1 ? 2 : 0;
  return new Intl.NumberFormat("de-DE", { style: "currency", currency: "USD", maximumFractionDigits: max }).format(v);
}

// 1234 -> "1.234", 1234567 -> "1,2 Mio."
export function formatCompact(v: number): string {
  return new Intl.NumberFormat("de-DE", { notation: v >= 100_000 ? "compact" : "standard", maximumFractionDigits: 1 }).format(v);
}

// 13200 ms -> "13,2 s"
export function formatMs(ms: number): string {
  return `${(ms / 1000).toLocaleString("de-DE", { maximumFractionDigits: 1, minimumFractionDigits: 1 })} s`;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return "–";
  return seconds < 60 ? `${Math.round(seconds)} s` : `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s`;
}

// "2026-10-18" -> "18.10."
export function formatDayShort(isoDate: string): string {
  const [, m, d] = isoDate.split("-");
  return `${d}.${m}.`;
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" });
}

// "2026-10-12" -> "12.10.2026". Parsed by hand so the timezone can't shift the day.
export function formatDate(isoDate: string | null | undefined): string {
  const m = isoDate?.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}.${m[2]}.${m[1]}` : "–";
}

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
