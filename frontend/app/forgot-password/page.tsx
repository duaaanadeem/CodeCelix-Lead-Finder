"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import Link from "next/link";
import { AlertCircle, ArrowRight, CheckCircle2, KeyRound, Loader2, Mail } from "lucide-react";
import AuthShell from "@/components/auth/AuthShell";
import GuestGuard from "@/components/auth/GuestGuard";
import { getApiErrorMessage, requestPasswordReset } from "@/lib/api/auth";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [devResetToken, setDevResetToken] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);

    try {
      const result = await requestPasswordReset(email.trim());
      setMessage(result.message);
      setDevResetToken(result.reset_token ?? null);
    } catch (err) {
      setError(getApiErrorMessage(err, "Could not start password reset. Please try again."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <GuestGuard>
      <AuthShell
        eyebrow="Account recovery"
        title="Reset your password"
        description="Enter your account email to generate a password reset token."
        footer={
          <>
            Remembered your password?{" "}
            <Link href="/login" className="font-semibold text-blue-600 hover:text-blue-700 hover:underline">
              Back to sign in
            </Link>
          </>
        }
      >
      {error && (
        <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700">
          <AlertCircle size={18} className="mt-0.5 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      {message && (
        <div className="mb-5 space-y-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
          <div className="flex items-start gap-2.5">
            <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-emerald-600" />
            <span>{message}</span>
          </div>
          {devResetToken && (
            <div className="rounded-lg border border-blue-200 bg-white p-3 text-xs text-slate-700">
              <p className="font-semibold text-slate-900">Development reset link ready</p>
              <p className="mt-1 break-all font-mono text-[11px] text-slate-500">
                Token: {devResetToken}
              </p>
              <Link
                href={`/reset-password?token=${encodeURIComponent(devResetToken)}`}
                className="mt-2.5 inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
              >
                <KeyRound size={13} />
                Set new password
                <ArrowRight size={13} />
              </Link>
            </div>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label htmlFor="forgot-email" className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
            Email address
          </label>
          <div className="relative mt-1.5">
            <Mail size={16} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              id="forgot-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@codecelix.com"
              className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-10 pr-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={busy}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {busy ? (
            <>
              <Loader2 size={16} className="animate-spin" />
              Sending reset link...
            </>
          ) : (
            <>
              Request password reset
              <ArrowRight size={16} />
            </>
          )}
        </button>
      </form>
    </AuthShell>
    </GuestGuard>
  );
}
