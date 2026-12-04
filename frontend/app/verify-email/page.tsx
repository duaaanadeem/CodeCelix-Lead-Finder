"use client";

import { Suspense, useEffect, useState } from "react";
import type { FormEvent } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  KeyRound,
  Loader2,
  Mail,
  RefreshCw,
} from "lucide-react";
import AuthShell from "@/components/auth/AuthShell";
import GuestGuard from "@/components/auth/GuestGuard";
import {
  getApiErrorMessage,
  resendVerificationEmail,
  verifyEmailWithToken,
} from "@/lib/api/auth";

function VerifyEmailForm() {
  const searchParams = useSearchParams();
  const initialToken = searchParams.get("token") ?? "";

  const [token, setToken] = useState(initialToken);
  const [status, setStatus] = useState<"idle" | "verifying" | "verified" | "error">(
    initialToken.trim().length >= 16 ? "verifying" : "idle",
  );
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [resendEmail, setResendEmail] = useState("");
  const [resending, setResending] = useState(false);
  const [resendMsg, setResendMsg] = useState<string | null>(null);

  useEffect(() => {
    const trimmed = initialToken.trim();
    if (trimmed.length < 16) return;

    let active = true;
    verifyEmailWithToken(trimmed)
      .then((res) => {
        if (!active) return;
        setStatus("verified");
        setMessage(res.message);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        setStatus("error");
        setError(
          getApiErrorMessage(err, "Verification link is invalid or has expired."),
        );
      });

    return () => {
      active = false;
    };
  }, [initialToken]);

  const handleManualVerify = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setMessage(null);
    setStatus("verifying");

    try {
      const res = await verifyEmailWithToken(token.trim());
      setStatus("verified");
      setMessage(res.message);
    } catch (err) {
      setStatus("error");
      setError(
        getApiErrorMessage(err, "Verification token is invalid or has expired."),
      );
    }
  };

  const handleResend = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setResendMsg(null);
    setResending(true);

    try {
      const res = await resendVerificationEmail(resendEmail.trim());
      setResendMsg(res.message);
    } catch (err) {
      setError(getApiErrorMessage(err, "Could not resend verification email."));
    } finally {
      setResending(false);
    }
  };

  return (
    <GuestGuard>
      <AuthShell
        eyebrow="Email confirmation"
        title="Verify your email address"
        description="Confirm that you own this inbox to activate sign-in for your workspace account."
        footer={
          <>
            Already verified?{" "}
            <Link
              href="/login"
              className="font-semibold text-blue-600 hover:text-blue-700 hover:underline"
            >
              Sign in
            </Link>
          </>
        }
      >
        {status === "verifying" && (
          <div className="mb-5 flex items-center gap-3 rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800">
            <Loader2 size={18} className="shrink-0 animate-spin text-blue-600" />
            <span>Verifying your email address...</span>
          </div>
        )}

        {status === "verified" && (
          <div className="mb-5 space-y-4 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
            <div className="flex items-start gap-2.5">
              <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-emerald-600" />
              <span>{message ?? "Email verified successfully. You can sign in now."}</span>
            </div>
            <Link
              href="/login?verified=1"
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-slate-800"
            >
              Continue to Sign in
              <ArrowRight size={15} />
            </Link>
          </div>
        )}

        {error && (
          <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700">
            <AlertCircle size={18} className="mt-0.5 shrink-0 text-red-600" />
            <span>{error}</span>
          </div>
        )}

        {resendMsg && (
          <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-sm text-emerald-800">
            <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-emerald-600" />
            <span>{resendMsg}</span>
          </div>
        )}

        {status !== "verified" && (
          <div className="space-y-6">
            <form onSubmit={handleManualVerify} className="space-y-3">
              <div>
                <label
                  htmlFor="verify-token"
                  className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Verification token
                </label>
                <div className="relative mt-1.5">
                  <KeyRound
                    size={16}
                    className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400"
                  />
                  <input
                    id="verify-token"
                    type="text"
                    required
                    minLength={16}
                    value={token}
                    onChange={(e) => setToken(e.target.value)}
                    placeholder="Paste token from your verification email"
                    className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-10 pr-3.5 font-mono text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                  />
                </div>
              </div>
              <button
                type="submit"
                disabled={status === "verifying"}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-slate-800 disabled:opacity-60"
              >
                Verify token
                <ArrowRight size={15} />
              </button>
            </form>

            <div className="border-t border-slate-200 pt-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Need a new link?
              </p>
              <form onSubmit={handleResend} className="mt-2.5 flex gap-2">
                <div className="relative flex-1">
                  <Mail
                    size={15}
                    className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                  />
                  <input
                    type="email"
                    required
                    value={resendEmail}
                    onChange={(e) => setResendEmail(e.target.value)}
                    placeholder="you@example.com"
                    aria-label="Email for verification resend"
                    className="w-full rounded-xl border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm text-slate-900 focus:border-blue-500 focus:outline-none"
                  />
                </div>
                <button
                  type="submit"
                  disabled={resending}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                >
                  {resending ? (
                    <Loader2 size={14} className="animate-spin" />
                  ) : (
                    <RefreshCw size={14} />
                  )}
                  Resend
                </button>
              </form>
            </div>
          </div>
        )}
      </AuthShell>
    </GuestGuard>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense
      fallback={
        <div className="flex flex-1 items-center justify-center bg-slate-50 text-sm text-slate-500">
          Loading email verification...
        </div>
      }
    >
      <VerifyEmailForm />
    </Suspense>
  );
}
