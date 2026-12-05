"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  ArrowLeft,
  Cpu,
  DollarSign,
  Globe,
  ShieldAlert,
  Sliders,
  Users,
} from "lucide-react";
import AuthGuard from "@/components/auth/AuthGuard";

interface AdminShellProps {
  title: string;
  description: string;
  children: ReactNode;
}

const ADMIN_TABS = [
  { href: "/admin", label: "Costs", icon: DollarSign, exact: true },
  { href: "/admin/users", label: "Users & Quotas", icon: Users, exact: false },
  { href: "/admin/limits", label: "System Limits", icon: Sliders, exact: false },
  { href: "/admin/markets", label: "Markets & Districts", icon: Globe, exact: false },
  { href: "/admin/signatures", label: "Chatbot Signatures", icon: Cpu, exact: false },
];

export default function AdminShell({ title, description, children }: AdminShellProps) {
  const pathname = usePathname();

  return (
    <AuthGuard>
      {(user) => {
        if (user.role !== "admin") {
          return (
            <div className="flex flex-1 items-center justify-center bg-slate-50 px-4 py-16">
              <div className="max-w-md rounded-2xl border border-red-200 bg-white p-8 text-center shadow-sm">
                <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-red-50 text-red-600 ring-1 ring-red-100">
                  <ShieldAlert size={22} />
                </span>
                <h1 className="mt-4 text-lg font-semibold text-slate-900">
                  Admin access required
                </h1>
                <p className="mt-2 text-sm text-slate-500">
                  Your account ({user.email}) has role{" "}
                  <span className="font-semibold uppercase text-slate-700">{user.role}</span> and
                  cannot access administration controls.
                </p>
                <Link
                  href="/"
                  className="mt-6 inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-slate-800"
                >
                  <ArrowLeft size={15} />
                  Back to search
                </Link>
              </div>
            </div>
          );
        }

        return (
          <div className="flex flex-1 flex-col bg-slate-50">
            <header className="bg-gradient-to-br from-slate-950 via-slate-900 to-blue-950 text-white">
              <div className="mx-auto max-w-6xl px-4 py-7 sm:px-6">
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-blue-300">
                      Administration Console
                    </p>
                    <h1 className="mt-1 text-2xl font-semibold tracking-tight text-white">
                      {title}
                    </h1>
                    <p className="mt-1 max-w-2xl text-sm text-slate-300">{description}</p>
                  </div>
                  <Link
                    href="/"
                    className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/10 px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-white/15"
                  >
                    <ArrowLeft size={14} />
                    Back to search
                  </Link>
                </div>
              </div>
            </header>

            <nav
              aria-label="Admin sections"
              className="border-b border-slate-200/80 bg-white shadow-2xs"
            >
              <div className="mx-auto flex max-w-6xl gap-1 overflow-x-auto px-4 sm:px-6">
                {ADMIN_TABS.map((tab) => {
                  const Icon = tab.icon;
                  const active = tab.exact
                    ? pathname === tab.href
                    : pathname.startsWith(tab.href);
                  return (
                    <Link
                      key={tab.href}
                      href={tab.href}
                      className={`inline-flex shrink-0 items-center gap-2 border-b-2 px-3.5 py-3 text-sm font-medium transition-colors ${
                        active
                          ? "border-blue-600 text-blue-600"
                          : "border-transparent text-slate-600 hover:border-slate-300 hover:text-slate-900"
                      }`}
                    >
                      <Icon size={15} />
                      {tab.label}
                    </Link>
                  );
                })}
              </div>
            </nav>

            <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6">
              {children}
            </main>
          </div>
        );
      }}
    </AuthGuard>
  );
}
