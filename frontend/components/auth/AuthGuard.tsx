"use client";

import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { History, KeyRound, Loader2, LogOut, Search, Shield, User } from "lucide-react";
import { fetchCurrentUser, logoutSession } from "@/lib/api/auth";
import type { AuthUser } from "@/lib/api/auth";

interface AuthGuardProps {
  children: ReactNode | ((user: AuthUser) => ReactNode);
}

export default function AuthGuard({ children }: AuthGuardProps) {
  const router = useRouter();
  const pathname = usePathname();

  const [user, setUser] = useState<AuthUser | null>(null);
  const [checking, setChecking] = useState(true);
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    let active = true;

    fetchCurrentUser()
      .then((current) => {
        if (!active) return;
        setUser(current);
      })
      .catch(() => {
        if (!active) return;
        const search = typeof window !== "undefined" ? window.location.search : "";
        const nextUrl = `${pathname || "/"}${search}`;
        router.replace(`/login?next=${encodeURIComponent(nextUrl)}`);
      })
      .finally(() => {
        if (active) setChecking(false);
      });

    return () => {
      active = false;
    };
  }, [pathname, router]);

  const handleSignOut = async () => {
    setSigningOut(true);
    try {
      await logoutSession();
    } finally {
      router.replace("/login");
    }
  };

  if (checking || !user) {
    return (
      <div className="flex flex-1 flex-col bg-slate-50">
        <div className="h-12 bg-slate-950" />
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-slate-500">
          <Loader2 size={24} className="animate-spin text-blue-600" />
          <p className="text-sm font-medium">Verifying your session...</p>
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="border-b border-white/10 bg-slate-950 text-slate-200">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-2.5 text-xs sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="h-2 w-2 shrink-0 rounded-full bg-emerald-400" />
            <span className="truncate font-medium text-white">
              {user.full_name || user.email}
            </span>
            <span className="hidden truncate text-slate-400 sm:inline">
              ({user.email})
            </span>
            <span className="inline-flex items-center gap-1 rounded-full border border-blue-400/20 bg-blue-400/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-blue-200">
              {user.role === "admin" ? <Shield size={10} /> : <User size={10} />}
              {user.role}
            </span>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <Link
              href="/"
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                pathname === "/"
                  ? "border-blue-400/40 bg-blue-500/20 text-white"
                  : "border-white/10 bg-white/5 text-slate-200 hover:bg-white/10"
              }`}
            >
              <Search size={13} className="text-blue-300" />
              <span className="hidden sm:inline">New search</span>
            </Link>
            <Link
              href="/jobs"
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                pathname.startsWith("/jobs")
                  ? "border-blue-400/40 bg-blue-500/20 text-white"
                  : "border-white/10 bg-white/5 text-slate-200 hover:bg-white/10"
              }`}
            >
              <History size={13} className="text-cyan-300" />
              Scan history
            </Link>
            <Link
              href="/account"
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                pathname.startsWith("/account")
                  ? "border-blue-400/40 bg-blue-500/20 text-white"
                  : "border-white/10 bg-white/5 text-slate-200 hover:bg-white/10"
              }`}
            >
              <KeyRound size={13} className="text-cyan-300" />
              <span className="hidden sm:inline">Account</span>
            </Link>
            {user.role === "admin" && (
              <Link
                href="/admin"
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                  pathname.startsWith("/admin")
                    ? "border-blue-400/40 bg-blue-500/20 text-white"
                    : "border-white/10 bg-white/5 text-slate-200 hover:bg-white/10"
                }`}
              >
                <Shield size={13} className="text-blue-300" />
                <span className="hidden sm:inline">Admin</span>
              </Link>
            )}
            <button
              type="button"
              onClick={handleSignOut}
              disabled={signingOut}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/5 px-2.5 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:bg-red-500/20 hover:text-red-200 disabled:opacity-50"
            >
              {signingOut ? <Loader2 size={13} className="animate-spin" /> : <LogOut size={13} />}
              Sign out
            </button>
          </div>
        </div>
      </div>
      {typeof children === "function" ? children(user) : children}
    </>
  );
}
