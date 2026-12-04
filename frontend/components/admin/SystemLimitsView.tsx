"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
} from "lucide-react";
import { getAdminLimits, updateAdminLimits } from "@/lib/api/admin";
import { getApiErrorMessage } from "@/lib/api/auth";
import type { AppLimitsMap } from "@/types/admin";

const LIMIT_DESCRIPTIONS: Record<string, string> = {
  max_leads_per_job: "Maximum target leads allowed on a single scan (DB enforces <= 200).",
  min_leads_per_job: "Minimum accepted lead count bound on search creation.",
  default_lead_count: "Default target lead count shown in the search builder.",
  daily_lead_cap_per_user: "Global daily lead quota per user when no per-user override is set.",
  candidate_multiplier: "Maximum candidates discovered per job = multiplier x requested leads.",
  oversampling_factor: "Keep inspection queue filled at ~factor x remaining needed leads.",
  max_cost_usd_per_job: "Per-job upstream API spend safety ceiling (USD).",
  inspection_timeout_seconds: "Hard timeout in seconds per website inspection.",
  inspection_max_retries: "Maximum inspection retry attempts before marking UNKNOWN.",
  max_pages_per_site: "Maximum internal pages inspected per business domain (homepage, contact, etc.).",
  per_domain_request_interval_seconds: "Minimum delay in seconds between requests to the same domain.",
  per_domain_max_concurrent: "Maximum concurrent HTTP requests per domain.",
  inspector_pool_min: "Minimum inspector worker pool size.",
  inspector_pool_max: "Maximum inspector worker pool size.",
  inspection_cache_days: "Days before an OK inspection cache entry expires.",
  lead_retention_months: "Lead retention window in months for compliance.",
  many_cities_warning_threshold: "City count threshold showing a long-scan warning in UI.",
  places_max_results_per_query: "Upstream Google Places results ceiling per query.",
};

export default function SystemLimitsView() {
  const [savedLimits, setSavedLimits] = useState<AppLimitsMap>({});
  const [draftLimits, setDraftLimits] = useState<AppLimitsMap>({});
  const [filterText, setFilterText] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [newKey, setNewKey] = useState("");
  const [newVal, setNewVal] = useState("");
  const [addingCustom, setAddingCustom] = useState(false);

  const loadLimits = useCallback(async () => {
    setError(null);
    setLoading(true);
    try {
      const data = await getAdminLimits();
      setSavedLimits(data);
      setDraftLimits(data);
    } catch (err) {
      setError(getApiErrorMessage(err, "Could not load system limits."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    getAdminLimits()
      .then((data) => {
        if (!active) return;
        setSavedLimits(data);
        setDraftLimits(data);
      })
      .catch((err) => {
        if (!active) return;
        setError(getApiErrorMessage(err, "Could not load system limits."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const sortedKeys = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    return Object.keys(draftLimits)
      .sort()
      .filter((k) => !q || k.toLowerCase().includes(q) || (LIMIT_DESCRIPTIONS[k] ?? "").toLowerCase().includes(q));
  }, [draftLimits, filterText]);

  const dirtyEntries = useMemo(() => {
    const dirty: AppLimitsMap = {};
    for (const [k, v] of Object.entries(draftLimits)) {
      if (savedLimits[k] !== v) {
        dirty[k] = v;
      }
    }
    return dirty;
  }, [draftLimits, savedLimits]);

  const dirtyCount = Object.keys(dirtyEntries).length;

  const handleSaveDirty = async () => {
    if (dirtyCount === 0) return;
    setError(null);
    setSuccessMsg(null);
    setSaving(true);
    try {
      const res = await updateAdminLimits(dirtyEntries);
      setSavedLimits(res.limits);
      setDraftLimits(res.limits);
      setSuccessMsg(`Updated ${dirtyCount} limit ${dirtyCount === 1 ? "key" : "keys"} and cleared limits cache.`);
    } catch (err) {
      setError(getApiErrorMessage(err, "Failed to update system limits."));
    } finally {
      setSaving(false);
    }
  };

  const handleAddCustom = async (e: FormEvent) => {
    e.preventDefault();
    const k = newKey.trim();
    const v = newVal.trim();
    if (!k || !v) {
      setError("Both limit key and value are required.");
      return;
    }
    setError(null);
    setSuccessMsg(null);
    setAddingCustom(true);
    try {
      const res = await updateAdminLimits({ [k]: v });
      setSavedLimits(res.limits);
      setDraftLimits(res.limits);
      setNewKey("");
      setNewVal("");
      setSuccessMsg(`Saved limit '${k}'.`);
    } catch (err) {
      setError(getApiErrorMessage(err, `Failed to save limit '${k}'.`));
    } finally {
      setAddingCustom(false);
    }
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
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
            placeholder="Search limit keys..."
            aria-label="Search limit keys"
            className="w-full rounded-xl border border-slate-200 py-2 pl-9 pr-3.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void loadLimits()}
            disabled={loading || saving}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => {
              setDraftLimits(savedLimits);
              setError(null);
            }}
            disabled={dirtyCount === 0 || saving}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
          >
            <RotateCcw size={13} />
            Discard
          </button>
          <button
            type="button"
            onClick={() => void handleSaveDirty()}
            disabled={dirtyCount === 0 || saving}
            className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400"
          >
            {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
            Save {dirtyCount > 0 ? `${dirtyCount} ` : ""}changes
          </button>
        </div>
      </section>

      {error && (
        <div className="flex items-start gap-2.5 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          <AlertCircle size={17} className="mt-0.5 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {successMsg && (
        <div className="flex items-start gap-2.5 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          <CheckCircle2 size={17} className="mt-0.5 shrink-0 text-emerald-600" />
          <span>{successMsg}</span>
        </div>
      )}

      <section className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-sm">
        {loading ? (
          <div className="flex items-center justify-center py-16 text-slate-500">
            <Loader2 size={22} className="mr-2.5 animate-spin text-blue-600" />
            <span className="text-sm font-medium">Loading limits configuration...</span>
          </div>
        ) : sortedKeys.length === 0 ? (
          <div className="px-6 py-14 text-center text-sm text-slate-500">
            No matching configuration keys found.
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {sortedKeys.map((key) => {
              const val = draftLimits[key] ?? "";
              const isDirty = savedLimits[key] !== val;
              return (
                <div
                  key={key}
                  className={`flex flex-col justify-between gap-3 px-6 py-4 sm:flex-row sm:items-center ${
                    isDirty ? "bg-amber-50/40" : "hover:bg-slate-50/60"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-semibold text-slate-900">{key}</span>
                      {isDirty && (
                        <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold uppercase text-amber-800">
                          Modified
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-slate-500">
                      {LIMIT_DESCRIPTIONS[key] ?? "Custom runtime limit stored in app_limits."}
                    </p>
                  </div>

                  <div className="flex items-center gap-2 sm:w-56">
                    <input
                      type="text"
                      value={val}
                      aria-label={`Value for ${key}`}
                      onChange={(e) => {
                        setSuccessMsg(null);
                        setDraftLimits((prev) => ({ ...prev, [key]: e.target.value }));
                      }}
                      className="w-full rounded-xl border border-slate-200 px-3 py-1.5 font-mono text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                    />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-sm">
        <h2 className="text-base font-semibold text-slate-900">Add or Upsert Limit Key</h2>
        <p className="mt-0.5 text-xs text-slate-500">
          Inserts a new key or overwrites an existing key in <code className="font-mono">app_limits</code>.
        </p>

        <form onSubmit={handleAddCustom} className="mt-4 flex flex-wrap items-end gap-3">
          <div className="min-w-[200px] flex-1">
            <label
              htmlFor="new-limit-key"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
            >
              Key
            </label>
            <input
              id="new-limit-key"
              type="text"
              required
              value={newKey}
              onChange={(e) => setNewKey(e.target.value)}
              placeholder="e.g. max_retries_override"
              className="mt-1.5 w-full rounded-xl border border-slate-200 px-3.5 py-2 font-mono text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
            />
          </div>
          <div className="w-48">
            <label
              htmlFor="new-limit-val"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
            >
              Value
            </label>
            <input
              id="new-limit-val"
              type="text"
              required
              value={newVal}
              onChange={(e) => setNewVal(e.target.value)}
              placeholder="e.g. 10"
              className="mt-1.5 w-full rounded-xl border border-slate-200 px-3.5 py-2 font-mono text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
            />
          </div>
          <button
            type="submit"
            disabled={addingCustom}
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-slate-800 disabled:opacity-60"
          >
            {addingCustom ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />}
            Upsert Key
          </button>
        </form>
      </section>
    </div>
  );
}
