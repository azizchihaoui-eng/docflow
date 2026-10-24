"use client";

import {
  BadgeCheck,
  Compass,
  Building2,
  CircleDollarSign,
  FileText,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Shapes,
  ShieldCheck,
  UserRound,
  Users,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Trial, type Usage } from "@/lib/api";
import { ROLE_LABELS, useAuth } from "@/lib/auth";
import { formatCompact, formatUsd } from "@/lib/format";
import { useTour } from "./Tour";

const NAV = [
  { href: "/", label: "Übersicht", icon: LayoutDashboard },
  { href: "/documents", label: "Dokumente", icon: FileText },
  { href: "/types", label: "Dokumenttypen", icon: Shapes },
  { href: "/rules", label: "Prüfregeln", icon: ListChecks },
  { href: "/suppliers", label: "Lieferanten", icon: Building2 },
  { href: "/quality", label: "Qualität", icon: BadgeCheck },
  { href: "/costs", label: "KI-Kosten", icon: CircleDollarSign },
  { href: "/users", label: "Benutzer", icon: Users, adminOnly: true },
];

const isActive = (path: string, href: string) => (href === "/" ? path === "/" : path.startsWith(href));

// Left navigation on desktop, a scrollable top bar on small screens.
export function Sidebar() {
  const path = usePathname();
  const { isAdmin } = useAuth();
  const nav = NAV.filter((n) => !n.adminOnly || isAdmin);
  return (
    <>
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-slate-200 bg-white lg:flex">
        <Link href="/" className="px-5 py-5 text-lg font-semibold tracking-tight">
          Doc<span className="text-blue-700">Flow</span>
          <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 align-middle text-[10px] font-medium text-slate-500">
            Demo
          </span>
        </Link>
        <nav className="flex-1 space-y-0.5 px-3">
          {nav.map(({ href, label, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              data-tour={`nav-${href}`}
              className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm ${
                isActive(path, href)
                  ? "bg-blue-50 font-medium text-blue-800"
                  : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
              }`}
            >
              <Icon className="h-4 w-4" />
              {label}
            </Link>
          ))}
        </nav>
        <TrialBox />
        <UsageFooter />
        <UserBox />
      </aside>

      <nav className="flex gap-1 overflow-x-auto border-b border-slate-200 bg-white px-4 py-2 lg:hidden">
        <MobileLogout />
        <MobileTour />
        {nav.map(({ href, label }) => (
          <Link
            key={href}
            href={href}
            className={`shrink-0 rounded-md px-3 py-1.5 text-sm ${
              isActive(path, href) ? "bg-blue-50 font-medium text-blue-800" : "text-slate-600"
            }`}
          >
            {label}
          </Link>
        ))}
      </nav>
    </>
  );
}

// Public demo login only: how many of its AI documents and questions are left.
function TrialBox() {
  const [trial, setTrial] = useState<Trial | null>(null);
  const path = usePathname();
  useEffect(() => {
    api.trial().then(setTrial).catch(() => setTrial(null));
  }, [path]);
  if (!trial?.active) return null;
  return (
    <div data-tour="trial" className="mx-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
      <p className="font-semibold">Testzugang</p>
      <p className="mt-1 tabular-nums">
        {trial.documents_used} von {trial.documents_limit} Dokumenten · {trial.questions_used} von{" "}
        {trial.questions_limit} Fragen
      </p>
    </div>
  );
}

// Which model runs, and how close today's usage is to the cost brake (requests or tokens, whichever is closer).
function UsageFooter() {
  const [usage, setUsage] = useState<Usage | null>(null);
  const path = usePathname();
  useEffect(() => {
    api.usage().then(setUsage).catch(() => setUsage(null));
  }, [path]); // refresh when navigating

  if (!usage) return null;
  const pct = Math.min(100, Math.round(Math.max(usage.requests / usage.limit, usage.tokens / usage.token_limit) * 100));
  const bar = pct >= 90 ? "bg-red-600" : pct >= 70 ? "bg-amber-500" : "bg-blue-700";
  return (
    <div data-tour="usage" className="m-3 space-y-3 rounded-lg border border-slate-200 p-3 text-xs">
      <div>
        <div className="flex justify-between text-slate-500">
          <span>KI-Nutzung heute</span>
          <span className="tabular-nums">{pct} %</span>
        </div>
        <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-blue-100">
          <div className={`h-full ${bar}`} style={{ width: `${pct}%` }} />
        </div>
        <p className="mt-1.5 tabular-nums text-slate-500">
          {usage.requests} Anfragen · {formatCompact(usage.tokens)} Tokens
        </p>
      </div>
      {/* The money cap: DocFlow stops AI calls at this monthly cost (see LLM_MONTHLY_COST_LIMIT_USD) */}
      <div>
        <div className="flex justify-between text-slate-500">
          <span>Kosten diesen Monat</span>
          <span className="tabular-nums">{Math.round((usage.month_cost_usd / usage.month_limit_usd) * 100)} %</span>
        </div>
        <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-blue-100">
          <div
            className={`h-full ${usage.month_cost_usd / usage.month_limit_usd >= 0.9 ? "bg-red-600" : "bg-blue-700"}`}
            style={{ width: `${Math.min(100, (usage.month_cost_usd / usage.month_limit_usd) * 100)}%` }}
          />
        </div>
        <p className="mt-1.5 tabular-nums text-slate-500">
          {formatUsd(usage.month_cost_usd)} von max. {formatUsd(usage.month_limit_usd)}
        </p>
      </div>
      <div className="border-t border-slate-100 pt-2 text-slate-500">
        <p className="truncate font-mono text-[11px] text-slate-700" title={usage.model}>
          {usage.model.replace(/^google\//, "")}
        </p>
        <p>{usage.provider}</p>
      </div>
      <p className="flex items-center gap-1.5 text-green-700">
        <ShieldCheck className="h-3.5 w-3.5" /> Human in the loop
      </p>
    </div>
  );
}

// Who is logged in, link to the account page, logout
function UserBox() {
  const { user, logout } = useAuth();
  const { start } = useTour();
  if (!user) return null;
  return (
    <div className="flex items-center gap-2 border-t border-slate-200 px-4 py-3">
      <Link href="/account" className="flex min-w-0 flex-1 items-center gap-2 rounded-md p-1 hover:bg-slate-50" title="Mein Konto">
        <UserRound className="h-7 w-7 shrink-0 rounded-full bg-blue-50 p-1.5 text-blue-700" />
        <span className="min-w-0">
          <span className="block truncate text-sm font-medium text-slate-900">{user.name}</span>
          <span className="block text-xs text-slate-500">{ROLE_LABELS[user.role]}</span>
        </span>
      </Link>
      <button onClick={start} title="Tour starten" aria-label="Tour starten" className="rounded-md p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-900">
        <Compass className="h-4 w-4" />
      </button>
      <button onClick={logout} title="Abmelden" aria-label="Abmelden" className="rounded-md p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-900">
        <LogOut className="h-4 w-4" />
      </button>
    </div>
  );
}

function MobileTour() {
  const { start } = useTour();
  return (
    <button onClick={start} className="order-last shrink-0 rounded-md px-3 py-1.5 text-sm text-slate-600">
      Tour
    </button>
  );
}

function MobileLogout() {
  const { logout } = useAuth();
  return (
    <button onClick={logout} aria-label="Abmelden" className="order-last ml-auto shrink-0 rounded-md px-3 py-1.5 text-sm text-slate-600">
      Abmelden
    </button>
  );
}
