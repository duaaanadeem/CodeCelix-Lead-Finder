"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Eye,
  Loader2,
  Play,
  Plus,
  Radar,
  RefreshCw,
  Trash2,
  Users,
  XCircle,
} from "lucide-react";
import type { JobStatus } from "@/types/lead";
import type { SearchJob } from "@/types/search";
import {
  cancelSearchJob,
  deleteSearchJob,
  getSearchJobs,
  resumeSearchJob,
} from "@/lib/api/search";
import { COUNTRY_LABELS, NICHE_LABELS } from "@/lib/search-data";
import { clearLastSearch, readLastSearch } from "@/lib/use-last-search";

const ACTIVE_STATUSES = new Set<JobStatus>(["QUEUED", "RUNNING"]);

const STATUS_BADGE: Record<JobStatus, string> = {
  QUEUED: "bg-slate-100 text-slate-700 ring-1 ring-slate-200",
  RUNNING: "bg-blue-50 text-blue-700 ring-1 ring-blue-200",
  COMPLETED: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200",
  PARTIAL: "bg-amber-50 text-amber-700 ring-1 ring-amber-200",
  FAILED: "bg-red-50 text-red-700 ring-1 ring-red-200",
  CANCELLED: "bg-slate-200 text-slate-700 ring-1 ring-slate-300",
};

const STATUS_LABEL: Record<JobStatus, string> = {
  QUEUED: "Queued",
  RUNNING: "Running",
  COMPLETED: "Completed",
  PARTIAL: "Partial",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
};

type FilterTab = "ALL" | "ACTIVE" | "COMPLETED" | "PARTIAL" | "FAILED" | "CANCELLED";

function formatDate(iso?: string | null): string {
  if (!iso) return "—";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return "—";
  return parsed.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function stageLabel(job: SearchJob): string {
  if (job.status === "QUEUED") return "Waiting for orchestrator";
  if (job.status === "RUNNING") {
    if (job.discovery_status === "COMPLETED") {
      const active = job.inspecting_count ?? 0;
      const queued = (job.queued_count ?? 0) + active;
      if (active > 0) {
        return `Inspecting (${active} active · ${job.queued_count ?? 0} queued)`;
      }
      if (queued > 0 && (job.inspected_count ?? 0) === 0) {
        return `${queued} waiting in inspection queue`;
      }
      return "Inspecting websites";
    }
    if (job.discovery_status === "SAVING_CANDIDATES") {
      return `Saving ${(job.candidates_seen ?? 0).toLocaleString()} businesses`;
    }
    const done = job.discovery_queries_done ?? 0;
    const total = job.discovery_queries_total ?? 0;
    if (total > 0) {
      return `Discovering (${done}/${total}${job.current_city ? ` · ${job.current_city}` : ""})`;
    }
    return "Discovering businesses";
  }
  if (job.status === "COMPLETED") return "Target reached";
  if (job.status === "PARTIAL") return "Finished with shortfall";
  if (job.status === "FAILED") return job.stop_reason?.replaceAll("_", " ").toLowerCase() ?? "Error";
  return "Stopped by user";
}

export default function JobHistoryView() {
  const [jobs, setJobs] = useState<SearchJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<FilterTab>("ALL");
  const [busyJobId, setBusyJobId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const loadJobs = useCallback(async (isBackground = false) => {
    if (!isBackground) setRefreshing(true);
    try {
      const list = await getSearchJobs(50, 0);
      setJobs(list);
      setError(null);
    } catch (err) {
      console.warn("Could not load scan history:", err);
      if (!isBackground) {
        setError("Could not load scan history. Please check the backend connection.");
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    getSearchJobs(50, 0)
      .then((list) => {
        if (!active) return;
        setJobs(list);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        console.warn("Could not load scan history:", err);
        setError("Could not load scan history. Please check the backend connection.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const hasActiveJob = useMemo(
    () => jobs.some((job) => ACTIVE_STATUSES.has(job.status)),
    [jobs],
  );

  useEffect(() => {
    if (!hasActiveJob) return;
    const timer = setInterval(() => {
      void loadJobs(true);
    }, 3000);
    return () => clearInterval(timer);
  }, [hasActiveJob, loadJobs]);

  const handleRowCancel = async (jobId: string) => {
    setBusyJobId(jobId);
    setConfirmDeleteId(null);
    try {
      const updated = await cancelSearchJob(jobId);
      setJobs((prev) => prev.map((item) => (item.id === jobId ? { ...item, ...updated } : item)));
    } catch (err) {
      console.warn("Could not cancel search:", err);
      setError("Could not cancel search. Please try again.");
    } finally {
      setBusyJobId(null);
    }
  };

  const handleRowResume = async (jobId: string) => {
    setBusyJobId(jobId);
    setConfirmDeleteId(null);
    try {
      const updated = await resumeSearchJob(jobId);
      setJobs((prev) => prev.map((item) => (item.id === jobId ? updated : item)));
    } catch (err) {
      console.warn("Could not resume search:", err);
      setError("Could not resume search. Please check Redis and workers.");
    } finally {
      setBusyJobId(null);
    }
  };

  const handleRowDelete = async (jobId: string) => {
    setBusyJobId(jobId);
    try {
      await deleteSearchJob(jobId);
      setJobs((prev) => prev.filter((item) => item.id !== jobId));
      if (readLastSearch()?.id === jobId) {
        clearLastSearch();
      }
      setConfirmDeleteId(null);
    } catch (err) {
      console.warn("Could not delete search:", err);
      setError("Could not delete search. Cancel active scans first.");
    } finally {
      setBusyJobId(null);
    }
  };

  const stats = useMemo(() => {
    let active = 0;
    let totalDiscovered = 0;
    let totalAccepted = 0;
    for (const job of jobs) {
      if (ACTIVE_STATUSES.has(job.status)) active += 1;
      totalDiscovered += job.candidates_seen ?? 0;
      totalAccepted += job.accepted_count ?? 0;
    }
    return { total: jobs.length, active, totalDiscovered, totalAccepted };
  }, [jobs]);

  const filteredJobs = useMemo(() => {
    if (filter === "ALL") return jobs;
    if (filter === "ACTIVE") return jobs.filter((job) => ACTIVE_STATUSES.has(job.status));
    return jobs.filter((job) => job.status === filter);
  }, [jobs, filter]);

  const tabs: { key: FilterTab; label: string }[] = [
    { key: "ALL", label: `All (${jobs.length})` },
    { key: "ACTIVE", label: `Active (${stats.active})` },
    { key: "COMPLETED", label: "Completed" },
    { key: "PARTIAL", label: "Partial" },
    { key: "FAILED", label: "Failed" },
    { key: "CANCELLED", label: "Cancelled" },
  ];

  return (
    <div className="min-h-screen bg-slate-50">
      <div className="relative overflow-hidden bg-slate-950">
        <div className="pointer-events-none absolute inset-0">
          <div className="absolute -left-24 top-0 h-72 w-72 rounded-full bg-blue-500/20 blur-3xl" />
          <div className="absolute right-0 top-0 h-80 w-80 rounded-full bg-cyan-400/10 blur-3xl" />
        </div>

        <div className="relative mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 pb-20 pt-8 sm:px-6">
          <div className="flex items-start gap-3.5">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-linear-to-br from-blue-500 to-cyan-400 shadow-lg shadow-blue-500/30 ring-1 ring-white/20">
              <Radar size={22} className="text-white" />
            </span>
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-blue-300/90">
                Pipeline monitor
              </p>
              <h1 className="mt-0.5 text-2xl font-semibold tracking-tight text-white sm:text-3xl">
                Scan history
              </h1>
              <p className="mt-1 text-sm text-slate-300">
                Track active queues, scanned websites, qualified leads, and failures across every run.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => void loadJobs(false)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3.5 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-white/10 disabled:opacity-60"
            >
              <RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />
              Refresh
            </button>
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white shadow-lg shadow-blue-600/30 transition-colors hover:bg-blue-500"
            >
              <Plus size={15} />
              New search
            </Link>
          </div>
        </div>
      </div>

      <main className="relative z-10 mx-auto -mt-12 max-w-6xl space-y-6 px-4 pb-16 sm:px-6">
        <section className="grid grid-cols-2 gap-3 sm:grid-cols-4 sm:gap-4">
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xl shadow-slate-900/5">
            <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
              <Clock size={14} className="text-blue-600" /> Total scans
            </div>
            <p className="mt-2 text-2xl font-bold text-slate-900">{stats.total}</p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xl shadow-slate-900/5">
            <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
              <Loader2 size={14} className={stats.active > 0 ? "animate-spin text-blue-600" : "text-slate-400"} />
              Active queues
            </div>
            <p className="mt-2 text-2xl font-bold text-slate-900">{stats.active}</p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xl shadow-slate-900/5">
            <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
              <Users size={14} className="text-cyan-600" /> Businesses found
            </div>
            <p className="mt-2 text-2xl font-bold text-slate-900">
              {stats.totalDiscovered.toLocaleString()}
            </p>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xl shadow-slate-900/5">
            <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
              <CheckCircle2 size={14} className="text-emerald-600" /> Qualified leads
            </div>
            <p className="mt-2 text-2xl font-bold text-slate-900">
              {stats.totalAccepted.toLocaleString()}
            </p>
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200/80 bg-white shadow-xl shadow-slate-900/5">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
            <div className="flex flex-wrap gap-1.5">
              {tabs.map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setFilter(tab.key)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                    filter === tab.key
                      ? "bg-blue-600 text-white"
                      : "bg-slate-100 text-slate-600 hover:bg-slate-200/70"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
            {hasActiveJob && (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-blue-600">
                <span className="h-2 w-2 animate-pulse rounded-full bg-blue-500" /> Auto-updating every 3s
              </span>
            )}
          </div>

          {loading ? (
            <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500">
              <Loader2 size={18} className="animate-spin text-blue-600" /> Loading scans...
            </div>
          ) : error ? (
            <div className="m-5 flex items-center gap-2.5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
              <XCircle size={18} className="shrink-0" />
              <span>{error}</span>
            </div>
          ) : filteredJobs.length === 0 ? (
            <div className="px-6 py-16 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-blue-50 text-blue-600">
                <Eye size={22} />
              </div>
              <h2 className="mt-4 text-base font-semibold text-slate-900">No scans in this view</h2>
              <p className="mt-1 text-xs text-slate-500">
                Start a search to discover businesses and inspect their websites for WhatsApp and chatbots.
              </p>
              <Link
                href="/"
                className="mt-5 inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
              >
                Start a search <ArrowRight size={14} />
              </Link>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-100 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="px-5 py-3">Market &amp; Niche</th>
                    <th className="px-4 py-3">Status &amp; Stage</th>
                    <th className="px-4 py-3 text-right">Found</th>
                    <th className="px-4 py-3 text-right">In Queue</th>
                    <th className="px-4 py-3 text-right">Inspected</th>
                    <th className="px-4 py-3 text-right">Leads</th>
                    <th className="px-4 py-3 text-right">Failed</th>
                    <th className="px-4 py-3">Created</th>
                    <th className="px-5 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredJobs.map((job) => {
                    const countryName = job.country
                      ? COUNTRY_LABELS[job.country] ?? job.country
                      : "Unknown market";
                    const nicheName = job.niche
                      ? NICHE_LABELS[job.niche] ?? job.niche
                      : "Search";
                    const inQueue = (job.queued_count ?? 0) + (job.inspecting_count ?? 0);
                    const inspected = job.inspected_count ?? 0;
                    const failed = job.failed_count ?? 0;
                    const canOpenResults =
                      job.status === "COMPLETED" ||
                      job.status === "PARTIAL" ||
                      job.accepted_count > 0;
                    const isActive = ACTIVE_STATUSES.has(job.status);
                    const isResumable = job.status === "CANCELLED" || job.status === "FAILED";
                    const isStopped = !isActive;
                    const rowBusy = busyJobId === job.id;

                    return (
                      <tr key={job.id} className="transition-colors hover:bg-slate-50/80">
                        <td className="px-5 py-4">
                          <p className="font-semibold text-slate-900">
                            {nicheName} &middot; {countryName}
                          </p>
                          <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                            {job.id.slice(0, 8)}...
                          </p>
                        </td>
                        <td className="px-4 py-4">
                          <span
                            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${STATUS_BADGE[job.status]}`}
                          >
                            {job.status === "PARTIAL" && <AlertTriangle size={11} />}
                            {STATUS_LABEL[job.status]}
                          </span>
                          <p className="mt-1 text-xs text-slate-500">{stageLabel(job)}</p>
                        </td>
                        <td className="px-4 py-4 text-right font-medium text-slate-800">
                          {(job.candidates_seen ?? 0).toLocaleString()}
                        </td>
                        <td className="px-4 py-4 text-right font-medium text-blue-700">
                          {inQueue.toLocaleString()}
                        </td>
                        <td className="px-4 py-4 text-right font-medium text-slate-800">
                          {inspected.toLocaleString()}
                        </td>
                        <td className="px-4 py-4 text-right">
                          <span className="font-semibold text-slate-900">{job.accepted_count}</span>
                          <span className="text-xs text-slate-400"> / {job.lead_count}</span>
                        </td>
                        <td className="px-4 py-4 text-right font-medium text-red-600">
                          {failed}
                        </td>
                        <td className="whitespace-nowrap px-4 py-4 text-xs text-slate-500">
                          {formatDate(job.created_at)}
                        </td>
                        <td className="whitespace-nowrap px-5 py-4 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <Link
                              href={`/search/${job.id}`}
                              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                            >
                              Progress
                            </Link>
                            {canOpenResults && (
                              <Link
                                href={`/results/${job.id}`}
                                className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
                              >
                                Results <ArrowRight size={12} />
                              </Link>
                            )}
                            {isActive && (
                              <button
                                type="button"
                                onClick={() => void handleRowCancel(job.id)}
                                disabled={rowBusy}
                                className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:opacity-50"
                              >
                                {rowBusy ? <Loader2 size={12} className="animate-spin" /> : <XCircle size={12} />}
                                Cancel
                              </button>
                            )}
                            {isResumable && confirmDeleteId !== job.id && (
                              <button
                                type="button"
                                onClick={() => void handleRowResume(job.id)}
                                disabled={rowBusy}
                                className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-2.5 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-100 disabled:opacity-50"
                              >
                                {rowBusy ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />}
                                Resume
                              </button>
                            )}
                            {isStopped && confirmDeleteId !== job.id && (
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteId(job.id)}
                                disabled={rowBusy}
                                aria-label="Delete scan"
                                className="inline-flex items-center rounded-lg border border-slate-200 bg-white p-1.5 text-slate-500 hover:border-red-200 hover:bg-red-50 hover:text-red-600 disabled:opacity-50"
                              >
                                <Trash2 size={13} />
                              </button>
                            )}
                            {isStopped && confirmDeleteId === job.id && (
                              <div className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-red-50 px-1.5 py-1">
                                <button
                                  type="button"
                                  onClick={() => void handleRowDelete(job.id)}
                                  disabled={rowBusy}
                                  className="rounded bg-red-600 px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-red-700 disabled:opacity-50"
                                >
                                  {rowBusy ? "..." : "Delete"}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteId(null)}
                                  disabled={rowBusy}
                                  className="rounded bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600 hover:bg-slate-100"
                                >
                                  Keep
                                </button>
                              </div>
                            )}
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
      </main>
    </div>
  );
}
