import { Check, CircleAlert, CircleCheck, LoaderCircle, TriangleAlert } from "lucide-react";
import type { DocStatus } from "@/lib/api";

// Outlined pills for calm states, solid ones for states that need attention.
const STYLES: Record<DocStatus, { label: string; className: string }> = {
  uploaded: { label: "Wartet", className: "border-blue-300 bg-blue-50 text-blue-700" },
  processing: { label: "In Arbeit", className: "border-blue-300 bg-blue-50 text-blue-700" },
  ready: { label: "Bereit", className: "border-green-300 bg-green-50 text-green-700" },
  needs_review: { label: "Prüfen", className: "border-amber-400 bg-amber-300 text-amber-950" },
  approved: { label: "Freigegeben", className: "border-slate-300 bg-slate-50 text-slate-600" },
  failed: { label: "Fehler", className: "border-red-600 bg-red-600 text-white" },
};

export const STATUS_LABELS: Record<DocStatus, string> = Object.fromEntries(
  Object.entries(STYLES).map(([k, v]) => [k, v.label]),
) as Record<DocStatus, string>;

const ICONS: Record<DocStatus, React.ReactNode> = {
  uploaded: <LoaderCircle className="h-3.5 w-3.5 animate-spin" />,
  processing: <LoaderCircle className="h-3.5 w-3.5 animate-spin" />,
  ready: <CircleCheck className="h-3.5 w-3.5" />,
  needs_review: <TriangleAlert className="h-3.5 w-3.5" />,
  approved: <Check className="h-3.5 w-3.5" />,
  failed: <CircleAlert className="h-3.5 w-3.5" />,
};

export function StatusBadge({ status }: { status: DocStatus }) {
  const s = STYLES[status] ?? STYLES.failed;
  return (
    <span
      className={`inline-flex min-w-28 items-center justify-center gap-1.5 whitespace-nowrap rounded-md border px-2.5 py-1 text-xs font-medium ${s.className}`}
    >
      {ICONS[status]}
      {s.label}
    </span>
  );
}

// The model's own confidence, bucketed so a reviewer can scan it quickly.
export function ConfidenceChip({ value }: { value: number | null }) {
  if (value == null) return <span className="text-slate-300">–</span>;
  const [label, cls] =
    value >= 0.9
      ? ["Hoch", "bg-green-100 text-green-800"]
      : value >= 0.7
        ? ["Mittel", "bg-yellow-100 text-yellow-800"]
        : ["Niedrig", "bg-red-100 text-red-700"];
  return (
    <span title={`${Math.round(value * 100)} %`} className={`inline-block rounded px-2 py-0.5 text-[11px] font-medium ${cls}`}>
      {label}
    </span>
  );
}
