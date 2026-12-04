"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertCircle,
  Calendar,
  Cpu,
  DollarSign,
  Layers,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { getAdminCosts } from "@/lib/api/admin";
import { getApiErrorMessage } from "@/lib/api/auth";
import type { AdminCostsResponse } from "@/types/admin";

type DatePreset = "all" | "7d" | "30d" | "custom";

function formatUsd(value: number | string): string {
  const num = typeof value === "number" ? value : Number.parseFloat(String(value));
  if (!Number.isFinite(num)) return "$0.00";
  if (num > 0 && num < 0.01) return `$${num.toFixed(4)}`;
  return `$${num.toFixed(2)}`;
}

function toNumeric(value: number | string): number {
  const num = typeof value === "number" ? value : Number.parseFloat(String(value));
  return Number.isFinite(num) ? num : 0;
}

function daysAgoIsoDate(days: number): string {
  const dt = new Date();
  dt.setDate(dt.getDate() - days);
  return dt.toISOString().slice(0, 10);
}

function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export default function CostsDashboardView() {
  const [preset, setPreset] = useState<DatePreset>("all");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [data, setData] = useState<AdminCostsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCosts = useCallback(
    async (start: string, end: string, isRefresh = false) => {
      if (start && end && start > end) {
        setError("Start date must be on or before end date.");
        setLoading(false);
        return;
      }
      setError(null);
      if (isRefresh) setRefreshing(true);
      else setLoading(true);

      try {
        const params: { start_date?: string; end_date?: string } = {};
        if (start) params.start_date = `${start}T00:00:00Z`;
        if (end) params.end_date = `${end}T23:59:59Z`;
        const res = await getAdminCosts(params);
        setData(res);
      } catch (err) {
        setError(getApiErrorMessage(err, "Could not load provider cost metrics."));
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [],
  );

  useEffect(() => {
    let active = true;
    getAdminCosts()
      .then((res) => {
        if (!active) return;
        setData(res);
      })
      .catch((err) => {
        if (!active) return;
        setError(getApiErrorMessage(err, "Could not load provider cost metrics."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const applyPreset = (next: DatePreset) => {
    setPreset(next);
    if (next === "all") {
      setStartDate("");
      setEndDate("");
      void loadCosts("", "", true);
    } else if (next === "7d") {
      const s = daysAgoIsoDate(7);
      const e = todayIsoDate();
      setStartDate(s);
      setEndDate(e);
      void loadCosts(s, e, true);
    } else if (next === "30d") {
      const s = daysAgoIsoDate(30);
      const e = todayIsoDate();
      setStartDate(s);
      setEndDate(e);
      void loadCosts(s, e, true);
    }
  };

  const totalSpend = data ? toNumeric(data.total_cost_usd) : 0;
  const maxDailySpend = data
    ? Math.max(0.0001, ...data.daily_costs.map((d) => toNumeric(d.cost_usd)))
    : 1;

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                { id: "all", label: "All time" },
                { id: "7d", label: "Last 7 days" },
                { id: "30d", label: "Last 30 days" },
              ] as const
            ).map((btn) => (
              <button
                key={btn.id}
                type="button"
                onClick={() => applyPreset(btn.id)}
                className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition-colors ${
                  preset === btn.id
                    ? "bg-slate-900 text-white"
                    : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                }`}
              >
                {btn.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label
                htmlFor="cost-start-date"
                className="block text-[11px] font-semibold uppercase tracking-wide text-slate-500"
              >
                From
              </label>
              <input
                id="cost-start-date"
                type="date"
                value={startDate}
                onChange={(e) => {
                  setPreset("custom");
                  setStartDate(e.target.value);
                }}
                className="mt-1 rounded-xl border border-slate-200 px-3 py-1.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              />
            </div>
            <div>
              <label
                htmlFor="cost-end-date"
                className="block text-[11px] font-semibold uppercase tracking-wide text-slate-500"
              >
                To
              </label>
              <input
                id="cost-end-date"
                type="date"
                value={endDate}
                onChange={(e) => {
                  setPreset("custom");
                  setEndDate(e.target.value);
                }}
                className="mt-1 rounded-xl border border-slate-200 px-3 py-1.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              />
            </div>
            <button
              type="button"
              onClick={() => void loadCosts(startDate, endDate, true)}
              disabled={refreshing || loading}
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-blue-700 disabled:opacity-60"
            >
              {refreshing ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <RefreshCw size={14} />
              )}
              Apply &amp; Refresh
            </button>
          </div>
        </div>
      </section>

      {error && (
        <div className="flex items-start gap-2.5 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          <AlertCircle size={17} className="mt-0.5 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading && !data ? (
        <div className="flex items-center justify-center rounded-2xl border border-slate-200/80 bg-white py-16 text-slate-500 shadow-sm">
          <Loader2 size={22} className="mr-2.5 animate-spin text-blue-600" />
          <span className="text-sm font-medium">Loading cost telemetry...</span>
        </div>
      ) : (
        <>
          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Total Spend
                </span>
                <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
                  <DollarSign size={16} />
                </span>
              </div>
              <p className="mt-3 text-2xl font-semibold tracking-tight text-slate-900">
                {data ? formatUsd(data.total_cost_usd) : "$0.00"}
              </p>
              <p className="mt-1 text-xs text-slate-500">Tracked across provider APIs</p>
            </div>

            <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Total Units
                </span>
                <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
                  <Layers size={16} />
                </span>
              </div>
              <p className="mt-3 text-2xl font-semibold tracking-tight text-slate-900">
                {(data?.total_units ?? 0).toLocaleString()}
              </p>
              <p className="mt-1 text-xs text-slate-500">Billable queries &amp; units</p>
            </div>

            <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Total Operations
                </span>
                <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-amber-50 text-amber-600">
                  <Activity size={16} />
                </span>
              </div>
              <p className="mt-3 text-2xl font-semibold tracking-tight text-slate-900">
                {(data?.total_operations ?? 0).toLocaleString()}
              </p>
              <p className="mt-1 text-xs text-slate-500">Logged provider usage rows</p>
            </div>

            <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Active Providers
                </span>
                <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-slate-100 text-slate-700">
                  <Cpu size={16} />
                </span>
              </div>
              <p className="mt-3 text-2xl font-semibold tracking-tight text-slate-900">
                {data?.providers.length ?? 0}
              </p>
              <p className="mt-1 text-xs text-slate-500">Distinct sources in period</p>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200/80 bg-white shadow-sm">
            <div className="border-b border-slate-100 px-6 py-4">
              <h2 className="text-base font-semibold text-slate-900">Provider Breakdown</h2>
              <p className="text-xs text-slate-500">
                Spend and request volume grouped by upstream data provider.
              </p>
            </div>

            {!data || data.providers.length === 0 ? (
              <div className="px-6 py-12 text-center text-sm text-slate-500">
                No provider usage recorded for the selected date range.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="bg-slate-50/70 text-xs font-semibold uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="px-6 py-3">Provider</th>
                      <th className="px-6 py-3 text-right">Operations</th>
                      <th className="px-6 py-3 text-right">Units</th>
                      <th className="px-6 py-3 text-right">Cost (USD)</th>
                      <th className="w-48 px-6 py-3">Share of Spend</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.providers.map((row) => {
                      const cost = toNumeric(row.total_cost_usd);
                      const share = totalSpend > 0 ? Math.min(100, (cost / totalSpend) * 100) : 0;
                      return (
                        <tr key={row.provider} className="hover:bg-slate-50/60">
                          <td className="px-6 py-3.5 font-medium text-slate-900">
                            <span className="inline-flex items-center rounded-lg bg-slate-100 px-2.5 py-1 font-mono text-xs text-slate-800">
                              {row.provider}
                            </span>
                          </td>
                          <td className="px-6 py-3.5 text-right tabular-nums text-slate-700">
                            {row.operations.toLocaleString()}
                          </td>
                          <td className="px-6 py-3.5 text-right tabular-nums text-slate-700">
                            {row.total_units.toLocaleString()}
                          </td>
                          <td className="px-6 py-3.5 text-right font-semibold tabular-nums text-slate-900">
                            {formatUsd(row.total_cost_usd)}
                          </td>
                          <td className="px-6 py-3.5">
                            <div className="flex items-center gap-2.5">
                              <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100">
                                <div
                                  className="h-full rounded-full bg-blue-600"
                                  style={{ width: `${share}%` }}
                                />
                              </div>
                              <span className="w-11 text-right text-xs tabular-nums text-slate-500">
                                {share.toFixed(0)}%
                              </span>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="rounded-2xl border border-slate-200/80 bg-white shadow-sm">
            <div className="flex items-center justify-between border-b border-slate-100 px-6 py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">Daily Spend</h2>
                <p className="text-xs text-slate-500">
                  Day-by-day API spend and unit consumption.
                </p>
              </div>
              <Calendar size={16} className="text-slate-400" />
            </div>

            {!data || data.daily_costs.length === 0 ? (
              <div className="px-6 py-12 text-center text-sm text-slate-500">
                No daily cost entries available yet.
              </div>
            ) : (
              <div className="divide-y divide-slate-100 px-6 py-2">
                {data.daily_costs.map((day) => {
                  const cost = toNumeric(day.cost_usd);
                  const barPct = Math.max(2, (cost / maxDailySpend) * 100);
                  return (
                    <div
                      key={day.usage_date}
                      className="flex flex-wrap items-center justify-between gap-4 py-3 text-sm"
                    >
                      <span className="w-28 font-mono text-xs font-medium text-slate-700">
                        {day.usage_date}
                      </span>
                      <div className="min-w-[140px] flex-1">
                        <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
                          <div
                            className="h-full rounded-full bg-emerald-500"
                            style={{ width: `${Math.min(100, barPct)}%` }}
                          />
                        </div>
                      </div>
                      <span className="w-24 text-right text-xs tabular-nums text-slate-500">
                        {day.units.toLocaleString()} units
                      </span>
                      <span className="w-24 text-right font-semibold tabular-nums text-slate-900">
                        {formatUsd(day.cost_usd)}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
