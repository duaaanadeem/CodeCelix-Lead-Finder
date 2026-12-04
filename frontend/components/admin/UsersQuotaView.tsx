"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Loader2,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Shield,
  User,
} from "lucide-react";
import { getAdminLimits, getAdminUsers, updateUserDailyCap } from "@/lib/api/admin";
import { getApiErrorMessage } from "@/lib/api/auth";
import type { AdminUser } from "@/types/admin";

const PAGE_SIZE = 50;
const FALLBACK_DEFAULT_CAP = 500;

function formatDate(iso: string): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "—";
  return dt.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default function UsersQuotaView() {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [defaultCap, setDefaultCap] = useState(FALLBACK_DEFAULT_CAP);
  const [capDrafts, setCapDrafts] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [offset, setOffset] = useState(0);
  const [searchTerm, setSearchTerm] = useState("");
  const [savingUserId, setSavingUserId] = useState<string | null>(null);
  const [savedUserId, setSavedUserId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadUsers = useCallback(async (pageOffset: number) => {
    setError(null);
    setLoading(true);
    try {
      const [list, limits] = await Promise.all([
        getAdminUsers({ limit: PAGE_SIZE, offset: pageOffset }),
        getAdminLimits().catch(() => ({}) as Record<string, string>),
      ]);
      const parsedLimit = Number.parseInt(limits.daily_lead_cap_per_user ?? "", 10);
      if (Number.isFinite(parsedLimit) && parsedLimit >= 0) {
        setDefaultCap(parsedLimit);
      }
      setUsers(list);
      const nextDrafts: Record<string, string> = {};
      for (const u of list) {
        nextDrafts[u.id] = u.daily_lead_cap === null ? "" : String(u.daily_lead_cap);
      }
      setCapDrafts(nextDrafts);
    } catch (err) {
      setError(getApiErrorMessage(err, "Could not load users."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      getAdminUsers({ limit: PAGE_SIZE, offset }),
      getAdminLimits().catch(() => ({}) as Record<string, string>),
    ])
      .then(([list, limits]) => {
        if (!active) return;
        const parsedLimit = Number.parseInt(limits.daily_lead_cap_per_user ?? "", 10);
        if (Number.isFinite(parsedLimit) && parsedLimit >= 0) {
          setDefaultCap(parsedLimit);
        }
        setUsers(list);
        const nextDrafts: Record<string, string> = {};
        for (const u of list) {
          nextDrafts[u.id] = u.daily_lead_cap === null ? "" : String(u.daily_lead_cap);
        }
        setCapDrafts(nextDrafts);
      })
      .catch((err) => {
        if (!active) return;
        setError(getApiErrorMessage(err, "Could not load users."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [offset]);

  const filteredUsers = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return users;
    return users.filter(
      (u) =>
        u.email.toLowerCase().includes(q) ||
        (u.full_name ?? "").toLowerCase().includes(q) ||
        u.role.toLowerCase().includes(q),
    );
  }, [searchTerm, users]);

  const handleSaveCap = async (userId: string, nextValue: number | null) => {
    setError(null);
    setSavedUserId(null);
    setSavingUserId(userId);
    try {
      const res = await updateUserDailyCap(userId, nextValue);
      setUsers((prev) =>
        prev.map((u) =>
          u.id === userId ? { ...u, daily_lead_cap: res.daily_lead_cap } : u,
        ),
      );
      setCapDrafts((prev) => ({
        ...prev,
        [userId]: res.daily_lead_cap === null ? "" : String(res.daily_lead_cap),
      }));
      setSavedUserId(userId);
    } catch (err) {
      setError(getApiErrorMessage(err, "Could not update user daily lead cap."));
    } finally {
      setSavingUserId(null);
    }
  };

  const submitDraft = (u: AdminUser) => {
    const raw = (capDrafts[u.id] ?? "").trim();
    if (raw === "") {
      void handleSaveCap(u.id, null);
      return;
    }
    const parsed = Number(raw);
    if (!Number.isInteger(parsed) || parsed < 0) {
      setError(`Daily lead cap for ${u.email} must be a whole number >= 0, or blank for default.`);
      return;
    }
    void handleSaveCap(u.id, parsed);
  };

  return (
    <div className="space-y-6">
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
        <div className="relative min-w-[240px] flex-1 sm:max-w-sm">
          <Search
            size={15}
            className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400"
          />
          <input
            type="search"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Filter by email, name, or role..."
            aria-label="Filter users"
            className="w-full rounded-xl border border-slate-200 py-2 pl-9 pr-3.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
          />
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs text-slate-500">
            Showing {filteredUsers.length} {filteredUsers.length === 1 ? "user" : "users"} (offset{" "}
            {offset})
          </span>
          <button
            type="button"
            onClick={() => void loadUsers(offset)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} />
            Refresh
          </button>
        </div>
      </section>

      {error && (
        <div className="flex items-start gap-2.5 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          <AlertCircle size={17} className="mt-0.5 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <section className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-sm">
        {loading ? (
          <div className="flex items-center justify-center py-16 text-slate-500">
            <Loader2 size={22} className="mr-2.5 animate-spin text-blue-600" />
            <span className="text-sm font-medium">Loading users...</span>
          </div>
        ) : filteredUsers.length === 0 ? (
          <div className="px-6 py-14 text-center text-sm text-slate-500">
            No matching users found on this page.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50/70 text-xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-6 py-3.5">User</th>
                  <th className="px-4 py-3.5">Role</th>
                  <th className="px-4 py-3.5">Status</th>
                  <th className="px-4 py-3.5">Joined</th>
                  <th className="px-4 py-3.5">Daily Lead Cap</th>
                  <th className="px-6 py-3.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredUsers.map((u) => {
                  const draft = capDrafts[u.id] ?? "";
                  const currentStr = u.daily_lead_cap === null ? "" : String(u.daily_lead_cap);
                  const dirty = draft.trim() !== currentStr;
                  const busy = savingUserId === u.id;
                  const justSaved = savedUserId === u.id && !dirty;

                  return (
                    <tr key={u.id} className="hover:bg-slate-50/60">
                      <td className="px-6 py-3.5">
                        <div className="font-medium text-slate-900">
                          {u.full_name || "Unnamed account"}
                        </div>
                        <div className="text-xs text-slate-500">{u.email}</div>
                      </td>
                      <td className="px-4 py-3.5">
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                            u.role === "admin"
                              ? "bg-blue-50 text-blue-700 ring-1 ring-blue-200"
                              : "bg-slate-100 text-slate-700 ring-1 ring-slate-200"
                          }`}
                        >
                          {u.role === "admin" ? <Shield size={11} /> : <User size={11} />}
                          {u.role}
                        </span>
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                              u.is_active
                                ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                                : "bg-red-50 text-red-700 ring-1 ring-red-200"
                            }`}
                          >
                            {u.is_active ? "Active" : "Inactive"}
                          </span>
                          <span
                            className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                              u.email_verified
                                ? "bg-blue-50 text-blue-700 ring-1 ring-blue-200"
                                : "bg-amber-50 text-amber-700 ring-1 ring-amber-200"
                            }`}
                          >
                            {u.email_verified ? "Verified" : "Unverified"}
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-3.5 text-xs text-slate-500">
                        {formatDate(u.created_at)}
                      </td>
                      <td className="px-4 py-3.5">
                        {u.role === "admin" ? (
                          <div>
                            <span className="inline-flex rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 ring-1 ring-emerald-200">
                              Unlimited
                            </span>
                            <div className="mt-1 text-[11px] text-slate-400">
                              Admins have no daily limit
                            </div>
                          </div>
                        ) : (
                          <div>
                            <input
                              type="number"
                              min={0}
                              step={1}
                              value={draft}
                              placeholder={`Default (${defaultCap}/day)`}
                              aria-label={`Daily lead cap for ${u.email}`}
                              onChange={(e) =>
                                setCapDrafts((prev) => ({ ...prev, [u.id]: e.target.value }))
                              }
                              className="w-36 rounded-xl border border-slate-200 px-3 py-1.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                            />
                            {u.daily_lead_cap === null && (
                              <div className="mt-1 text-[11px] text-slate-400">
                                Using default ({defaultCap}/day)
                              </div>
                            )}
                          </div>
                        )}
                      </td>
                      <td className="px-6 py-3.5">
                        {u.role === "admin" ? (
                          <div className="text-right text-xs text-slate-400">No cap</div>
                        ) : (
                          <div className="flex items-center justify-end gap-2">
                            {justSaved && (
                              <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600">
                                <CheckCircle2 size={14} />
                                Saved
                              </span>
                            )}
                            <button
                              type="button"
                              onClick={() => submitDraft(u)}
                              disabled={busy || !dirty}
                              className="inline-flex items-center gap-1 rounded-xl bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400"
                            >
                              {busy ? (
                                <Loader2 size={13} className="animate-spin" />
                              ) : (
                                <Save size={13} />
                              )}
                              Save
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleSaveCap(u.id, defaultCap)}
                              disabled={busy || u.daily_lead_cap === defaultCap}
                              title={`Reset daily cap to ${defaultCap}`}
                              className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
                            >
                              <RotateCcw size={12} />
                              Reset ({defaultCap})
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        <div className="flex items-center justify-between border-t border-slate-100 bg-slate-50/50 px-6 py-3 text-xs text-slate-500">
          <span>Page {Math.floor(offset / PAGE_SIZE) + 1}</span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_SIZE))}
              disabled={loading || offset === 0}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
            >
              <ChevronLeft size={14} />
              Previous
            </button>
            <button
              type="button"
              onClick={() => setOffset((prev) => prev + PAGE_SIZE)}
              disabled={loading || users.length < PAGE_SIZE}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
            >
              Next
              <ChevronRight size={14} />
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
