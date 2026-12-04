"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  KeyRound,
  Loader2,
  Lock,
  LogOut,
  ShieldAlert,
} from "lucide-react";
import AuthGuard from "@/components/auth/AuthGuard";
import type { AuthUser } from "@/lib/api/auth";
import {
  changeAccountPassword,
  getApiErrorMessage,
  logoutAllSessions,
  logoutSession,
} from "@/lib/api/auth";

function AccountSettings({ user }: { user: AuthUser }) {
  const router = useRouter();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [savingPassword, setSavingPassword] = useState(false);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [passwordSuccess, setPasswordSuccess] = useState<string | null>(null);
  const [sessionBusy, setSessionBusy] = useState<"one" | "all" | null>(null);

  const handlePasswordSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setPasswordError(null);
    setPasswordSuccess(null);

    if (newPassword.length < 8) {
      setPasswordError("New password must be at least 8 characters long.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError("New passwords do not match.");
      return;
    }

    setSavingPassword(true);
    try {
      const res = await changeAccountPassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setPasswordSuccess(res.message);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (err) {
      setPasswordError(getApiErrorMessage(err, "Could not update password."));
    } finally {
      setSavingPassword(false);
    }
  };

  const handleLogoutOne = async () => {
    setSessionBusy("one");
    try {
      await logoutSession();
    } finally {
      router.replace("/login");
    }
  };

  const handleLogoutAll = async () => {
    setSessionBusy("all");
    try {
      await logoutAllSessions();
    } finally {
      router.replace("/login");
    }
  };

  return (
    <div className="flex-1 bg-slate-50 px-4 py-10 sm:px-6">
      <div className="mx-auto max-w-2xl space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-blue-600">
              Account &amp; security
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
              {user.full_name || user.email}
            </h1>
            <p className="mt-0.5 text-sm text-slate-500">
              {user.email} &middot; Role: <span className="font-medium uppercase">{user.role}</span>
              {" · "}Daily cap:{" "}
              <span className="font-medium text-slate-700">
                {user.role === "admin" ? "Unlimited" : `${user.daily_lead_cap ?? 500} leads/day`}
              </span>
            </p>
          </div>

          <Link
            href="/"
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 shadow-xs transition-colors hover:bg-slate-100"
          >
            <ArrowLeft size={14} />
            Back to Search
          </Link>
        </div>

        <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-50 text-blue-600 ring-1 ring-blue-100">
              <KeyRound size={18} />
            </span>
            <div>
              <h2 className="text-base font-semibold text-slate-900">Change password</h2>
              <p className="text-xs text-slate-500">
                Updating your password revokes other devices and rotates your current session cookies.
              </p>
            </div>
          </div>

          {passwordError && (
            <div className="mt-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-700">
              <AlertCircle size={16} className="mt-0.5 shrink-0" />
              <span>{passwordError}</span>
            </div>
          )}

          {passwordSuccess && (
            <div className="mt-4 flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-800">
              <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-emerald-600" />
              <span>{passwordSuccess}</span>
            </div>
          )}

          <form onSubmit={handlePasswordSubmit} className="mt-5 space-y-4">
            <div>
              <label htmlFor="curr-pw" className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                Current password
              </label>
              <div className="relative mt-1.5">
                <Lock size={15} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
                <input
                  id="curr-pw"
                  type="password"
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 py-2 pl-10 pr-3.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                />
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="acc-new-pw" className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                  New password
                </label>
                <input
                  id="acc-new-pw"
                  type="password"
                  required
                  minLength={8}
                  maxLength={128}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                />
              </div>
              <div>
                <label htmlFor="acc-conf-pw" className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                  Confirm new password
                </label>
                <input
                  id="acc-conf-pw"
                  type="password"
                  required
                  minLength={8}
                  maxLength={128}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={savingPassword}
              className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-slate-800 disabled:opacity-60"
            >
              {savingPassword && <Loader2 size={15} className="animate-spin" />}
              Save new password
            </button>
          </form>
        </section>

        <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-amber-50 text-amber-600 ring-1 ring-amber-100">
              <ShieldAlert size={18} />
            </span>
            <div>
              <h2 className="text-base font-semibold text-slate-900">Active sessions</h2>
              <p className="text-xs text-slate-500">
                Manage cookies and refresh tokens for this browser or across all devices.
              </p>
            </div>
          </div>

          <div className="mt-5 flex flex-wrap gap-3">
            <button
              type="button"
              onClick={handleLogoutOne}
              disabled={sessionBusy !== null}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 transition-colors hover:bg-slate-50 disabled:opacity-50"
            >
              {sessionBusy === "one" ? <Loader2 size={15} className="animate-spin" /> : <LogOut size={15} />}
              Sign out this device
            </button>

            <button
              type="button"
              onClick={handleLogoutAll}
              disabled={sessionBusy !== null}
              className="inline-flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-sm font-semibold text-red-700 transition-colors hover:bg-red-100 disabled:opacity-50"
            >
              {sessionBusy === "all" ? <Loader2 size={15} className="animate-spin" /> : <ShieldAlert size={15} />}
              Revoke all sessions
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}

export default function AccountPage() {
  return (
    <AuthGuard>
      {(user) => <AccountSettings user={user} />}
    </AuthGuard>
  );
}
