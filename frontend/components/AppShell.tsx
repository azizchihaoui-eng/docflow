"use client";

import { LoaderCircle } from "lucide-react";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import { AuthProvider, useAuth } from "@/lib/auth";
import { Sidebar } from "./Sidebar";
import { TourProvider } from "./Tour";

// Login page: full screen without navigation. Every other page: only after login, with sidebar.
export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <Shell>{children}</Shell>
    </AuthProvider>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { user, loading } = useAuth();
  const isLogin = path === "/login";

  useEffect(() => {
    if (!loading && !user && !isLogin) window.location.href = `/login?next=${encodeURIComponent(path)}`;
  }, [loading, user, isLogin, path]);

  if (isLogin) return <>{children}</>;
  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-slate-400">
        <LoaderCircle className="h-6 w-6 animate-spin" />
      </div>
    );
  }
  return (
    <TourProvider>
      <div className="lg:flex">
        <Sidebar />
        <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <div className="mx-auto max-w-[1400px]">{children}</div>
        </main>
      </div>
    </TourProvider>
  );
}
