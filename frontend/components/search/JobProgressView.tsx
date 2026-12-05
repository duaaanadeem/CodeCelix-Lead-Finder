"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock,
  Eye,
  History,
  Info,
  Loader2,
  Play,
  Radar,
  Trash2,
  Users,
  XCircle,
} from "lucide-react";
import type { JobStatus } from "@/types/lead";
import type { LastSearchRecord, SearchJob } from "@/types/search";
import {
  applyJobEvent,
  cancelSearchJob,
  deleteSearchJob,
  getSearchJob,
  resumeSearchJob,
  streamSearchJobEvents,
} from "@/lib/api/search";
import { COUNTRY_LABELS, NICHE_LABELS } from "@/lib/search-data";
import { clearLastSearch, readLastSearch, saveLastSearch } from "@/lib/use-last-search";
import LiveMonitorDrawer from "@/components/search/LiveMonitorDrawer";

const TERMINAL_STATUSES = new Set<JobStatus>(["COMPLETED", "PARTIAL", "FAILED", "CANCELLED"]);

const STATUS_LABELS: Record<JobStatus, string> = {
  QUEUED: "Queued",
  RUNNING: "Running",
  COMPLETED: "Completed",
  PARTIAL: "Partial result",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
};

interface Props {
  jobId: string;
}

function statusBadgeClasses(status: JobStatus): string {
  if (status === "COMPLETED") return "bg-emerald-500/20 text-emerald-200 ring-1 ring-emerald-400/30";
  if (status === "PARTIAL") return "bg-amber-500/20 text-amber-200 ring-1 ring-amber-400/30";
  if (status === "FAILED") return "bg-red-500/20 text-red-200 ring-1 ring-red-400/30";
  if (status === "CANCELLED") return "bg-slate-500/25 text-slate-200 ring-1 ring-white/15";
  if (status === "RUNNING") return "bg-blue-500/25 text-blue-200 ring-1 ring-blue-400/30";
  return "bg-white/10 text-slate-200 ring-1 ring-white/20";
}

function formatDateTime(iso?: string | null): string {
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

type StepState = "done" | "active" | "pending" | "failed";

function stepClasses(state: StepState): { card: string; icon: string; badge: string } {
  if (state === "done") {
    return {
      card: "border-emerald-200 bg-emerald-50/70",
      icon: "bg-emerald-600 text-white",
      badge: "text-emerald-700",
    };
  }
  if (state === "active") {
    return {
      card: "border-blue-300 bg-blue-50/80 ring-1 ring-blue-500/20",
      icon: "bg-blue-600 text-white",
      badge: "text-blue-700",
    };
  }
  if (state === "failed") {
    return {
      card: "border-red-200 bg-red-50/70",
      icon: "bg-red-600 text-white",
      badge: "text-red-700",
    };
  }
  return {
    card: "border-slate-200 bg-slate-50/70",
    icon: "bg-slate-200 text-slate-500",
    badge: "text-slate-500",
  };
}

export default function JobProgressView({ jobId }: Props) {
  const router = useRouter();
  const [job, setJob] = useState<SearchJob | null>(null);
  const [loading, setLoading] = useState(true);
  const [live, setLive] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [cancelBusy, setCancelBusy] = useState(false);
  const [resumeBusy, setResumeBusy] = useState(false);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const persistedStatus = useRef<JobStatus | null>(null);

  useEffect(() => {
    let active = true;

    getSearchJob(jobId)
      .then((loaded) => {
        if (!active) return;
        setJob(loaded);
        setLoadError(null);
      })
      .catch((error) => {
        if (!active) return;
        console.warn("Failed to load search job:", error);
        setLoadError(
          "Could not load this search job. It may not exist, or you may need to sign in.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [jobId]);

  const jobStatus = job?.status;
  const jobIsTerminal = jobStatus ? TERMINAL_STATUSES.has(jobStatus) : false;

  useEffect(() => {
    if (loading || jobIsTerminal) return;

    const controller = new AbortController();
    let active = true;

    streamSearchJobEvents(jobId, {
      signal: controller.signal,
      onOpen: () => {
        if (active) setLive(true);
      },
      onEvent: (event) => {
        if (active) setJob((previous) => applyJobEvent(previous, event, jobId));
      },
      onError: (error) => {
        console.warn("Live progress stream interrupted:", error);
        if (active) setLive(false);
      },
    }).catch((error: unknown) => {
      const name = (error as { name?: string } | null)?.name;
      if (active && name !== "AbortError") setLive(false);
    });

    return () => {
      active = false;
      controller.abort();
    };
  }, [jobId, loading, jobIsTerminal]);

  useEffect(() => {
    if (!jobStatus || TERMINAL_STATUSES.has(jobStatus)) return;

    const timer = setInterval(async () => {
      try {
        const next = await getSearchJob(jobId);
        setJob((previous) =>
          previous
            ? { ...previous, ...next, lead_count: next.lead_count || previous.lead_count }
            : next,
        );
      } catch (error) {
        console.warn("Could not refresh the search job status:", error);
      }
    }, 3000);

    return () => clearInterval(timer);
  }, [jobId, jobStatus]);

  useEffect(() => {
    if (!job) return;

    const record = readLastSearch();
    if (!record || record.id !== jobId) return;
    if (persistedStatus.current === job.status) return;
    persistedStatus.current = job.status;

    const nextRecord: LastSearchRecord = {
      ...record,
      status: job.status,
      lead_count: job.lead_count || record.lead_count,
    };
    saveLastSearch(nextRecord);
  }, [job, jobId]);

  useEffect(() => {
    if (!job) return;
    const nicheLabel = job.niche ? (NICHE_LABELS[job.niche] ?? job.niche) : "Scan";
    const countryLabel = job.country ? (COUNTRY_LABELS[job.country] ?? job.country) : "";
    const scope = countryLabel ? `${nicheLabel} · ${countryLabel}` : nicheLabel;
    document.title = `${scope} (${job.accepted_count}/${job.lead_count}) | CodeCelix Lead Finder`;
  }, [job]);

  const handleCancel = async () => {
    setCancelBusy(true);
    setActionError(null);
    setConfirmDelete(false);
    try {
      const updated = await cancelSearchJob(jobId);
      setJob((previous) => (previous ? { ...previous, ...updated } : updated));
    } catch (error) {
      console.warn("Cancel request failed:", error);
      setActionError("Could not cancel this search right now. Please try again.");
    } finally {
      setCancelBusy(false);
    }
  };

  const handleResume = async () => {
    setResumeBusy(true);
    setActionError(null);
    setConfirmDelete(false);
    try {
      const resumed = await resumeSearchJob(jobId);
      setJob(resumed);
    } catch (error) {
      console.warn("Resume request failed:", error);
      setActionError("Could not resume this search. Make sure workers and Redis are running.");
    } finally {
      setResumeBusy(false);
    }
  };

  const handleDelete = async () => {
    setDeleteBusy(true);
    setActionError(null);
    try {
      await deleteSearchJob(jobId);
      if (readLastSearch()?.id === jobId) {
        clearLastSearch();
      }
      router.replace("/jobs");
    } catch (error) {
      console.warn("Delete request failed:", error);
      setActionError("Could not delete this search.");
      setDeleteBusy(false);
      setConfirmDelete(false);
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50">
        <div className="flex items-center gap-2 text-sm text-slate-500">
          <Loader2 size={18} className="animate-spin text-blue-600" /> Loading search job...
        </div>
      </div>
    );
  }

  if (loadError && !job) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md rounded-2xl border border-red-200 bg-white p-6 text-center shadow-xl shadow-slate-900/5">
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-red-50 text-red-600">
            <XCircle size={22} />
          </div>
          <h1 className="mt-4 text-lg font-semibold text-slate-900">Search job unavailable</h1>
          <p className="mt-1 text-sm text-slate-500">{loadError}</p>
          <div className="mt-5 flex items-center justify-center gap-2">
            <Link
              href="/jobs"
              className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
            >
              Scan history
            </Link>
            <Link
              href="/"
              className="inline-flex items-center gap-1 rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
            >
              Start a new search <ArrowRight size={14} />
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const status = job?.status ?? "QUEUED";
  const leadCount = job?.lead_count ?? 0;
  const accepted = job?.accepted_count ?? 0;
  const candidates = job?.candidates_seen ?? 0;
  const queued = job?.queued_count ?? 0;
  const inspecting = job?.inspecting_count ?? 0;
  const inQueue = queued + inspecting;
  const inspected = job?.inspected_count ?? 0;
  const rejected = job?.rejected_count ?? 0;
  const failed = job?.failed_count ?? 0;
  const discoveryStatus = job?.discovery_status;
  const discoveryDone = discoveryStatus === "COMPLETED";
  const queriesDone = job?.discovery_queries_done ?? 0;
  const queriesTotal = job?.discovery_queries_total ?? 0;
  const currentCity = job?.current_city;

  const discoveryDetail =
    discoveryStatus === "SAVING_CANDIDATES"
      ? `Saving ${candidates.toLocaleString()} found`
      : status === "RUNNING" && !discoveryDone && queriesTotal > 0
        ? `${candidates.toLocaleString()} found · ${queriesDone}/${queriesTotal}${currentCity ? ` (${currentCity})` : ""}`
        : `${candidates.toLocaleString()} found`;

  const progress = leadCount > 0 ? Math.min(100, Math.round((accepted / leadCount) * 100)) : 0;
  const terminal = jobIsTerminal;
  const running = status === "QUEUED" || status === "RUNNING";
  const shortfallEntries = job?.shortfall ? Object.entries(job.shortfall) : [];

  const marketLabel = job?.country ? COUNTRY_LABELS[job.country] ?? job.country : "Market";
  const nicheLabel = job?.niche ? NICHE_LABELS[job.niche] ?? job.niche : "Search";

  const queuedStep: StepState = status === "QUEUED" ? "active" : "done";
  const discoveryStep: StepState =
    status === "QUEUED"
      ? "pending"
      : discoveryDone || status === "COMPLETED" || status === "PARTIAL"
        ? "done"
        : status === "FAILED"
          ? "failed"
          : status === "RUNNING"
            ? "active"
            : "pending";
  const inspectionStep: StepState =
    status === "COMPLETED" || status === "PARTIAL"
      ? "done"
      : discoveryDone
        ? status === "FAILED"
          ? "failed"
          : inQueue > 0 || inspecting > 0
            ? "active"
            : inspected > 0
              ? "done"
              : "pending"
        : "pending";
  const readyStep: StepState =
    status === "COMPLETED" || status === "PARTIAL"
      ? "done"
      : status === "FAILED"
        ? "failed"
        : "pending";

  const waitingOnInspector =
    status === "RUNNING" && discoveryDone && inQueue > 0 && inspecting === 0 && inspected === 0;

  return (
    <div className="flex-1 bg-slate-50">
      <div className="relative overflow-hidden bg-slate-950">
        <div className="pointer-events-none absolute inset-0">
          <div className="absolute -left-24 top-0 h-72 w-72 rounded-full bg-blue-500/20 blur-3xl" />
          <div className="absolute right-0 top-0 h-80 w-80 rounded-full bg-cyan-400/10 blur-3xl" />
        </div>

        <div className="relative mx-auto max-w-6xl px-4 pb-20 pt-7 sm:px-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <Link
              href="/jobs"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-blue-300 transition-colors hover:text-white"
            >
              <ArrowLeft size={13} /> All scans
            </Link>
            <div className="flex flex-wrap items-center gap-2">
              <span className={`rounded-full px-3 py-1 text-xs font-semibold ${statusBadgeClasses(status)}`}>
                {STATUS_LABELS[status]}
              </span>
              {!terminal && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/5 px-3 py-1 text-xs font-medium text-slate-200">
                  <span
                    className={`h-2 w-2 rounded-full ${
                      live ? "animate-pulse bg-emerald-400" : "bg-slate-400"
                    }`}
                  />
                  {live ? "Live · 3s refresh" : "Polling · 3s"}
                </span>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-start gap-3.5">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-linear-to-br from-blue-500 to-cyan-400 shadow-lg shadow-blue-500/30 ring-1 ring-white/20">
                <Radar size={22} className="text-white" />
              </span>
              <div>
                <h1 className="text-2xl font-semibold tracking-tight text-white sm:text-3xl">
                  {nicheLabel} &middot; {marketLabel}
                </h1>
                <p className="mt-1 font-mono text-xs text-slate-400">Job {jobId}</p>
              </div>
            </div>

            {accepted > 0 && (
              <Link
                href={`/results/${jobId}`}
                className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white shadow-lg shadow-blue-600/30 transition-colors hover:bg-blue-500"
              >
                View {accepted} {accepted === 1 ? "lead" : "leads"} <ArrowRight size={14} />
              </Link>
            )}
          </div>
        </div>
      </div>

      <main className="relative z-10 mx-auto -mt-12 max-w-6xl px-4 pb-10 sm:px-6">
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
          <section className="space-y-5">
            <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xl shadow-slate-900/5">
              <p className="mb-3 text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-500">
                Pipeline stages
              </p>
              <div className="grid gap-3 sm:grid-cols-4">
                {[
                  {
                    step: "1",
                    title: "Queued",
                    detail: status === "QUEUED" ? "Waiting in Redis" : "Picked up",
                    state: queuedStep,
                  },
                  {
                    step: "2",
                    title: "Discovering",
                    detail: discoveryDetail,
                    state: discoveryStep,
                  },
                  {
                    step: "3",
                    title: "Inspecting",
                    detail:
                      inspecting > 0
                        ? `${inspected} done · ${inspecting} active · ${queued} queued`
                        : `${inspected} done · ${inQueue} queued`,
                    state: inspectionStep,
                  },
                  {
                    step: "4",
                    title: "Leads ready",
                    detail: `${accepted} / ${leadCount || "?"} accepted`,
                    state: readyStep,
                  },
                ].map((item) => {
                  const tone = stepClasses(item.state);
                  return (
                    <div key={item.step} className={`rounded-xl border p-3 ${tone.card}`}>
                      <div className="flex items-center gap-2">
                        <span
                          className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-lg text-[11px] font-bold ${tone.icon}`}
                        >
                          {item.state === "active" ? (
                            <Loader2 size={13} className="animate-spin" />
                          ) : item.state === "done" ? (
                            <CheckCircle2 size={13} />
                          ) : (
                            item.step
                          )}
                        </span>
                        <span className="text-xs font-semibold text-slate-900">{item.title}</span>
                      </div>
                      <p className={`mt-2 text-[11px] font-medium ${tone.badge}`}>{item.detail}</p>
                    </div>
                  );
                })}
              </div>

              {waitingOnInspector && (
                <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-blue-200 bg-blue-50 p-3.5 text-xs text-blue-800">
                  <Info size={16} className="mt-0.5 shrink-0 text-blue-600" />
                  <div>
                    <p className="font-semibold">
                      Discovery finished — {inQueue.toLocaleString()} businesses waiting in the inspection queue
                    </p>
                    <p className="mt-0.5 text-blue-700">
                      Make sure <code className="rounded bg-blue-100 px-1 py-0.5 font-mono text-[11px]">inspector_worker</code> is running to scan websites for WhatsApp numbers and chatbots.
                    </p>
                  </div>
                </div>
              )}

              <div className="mt-6 flex flex-wrap items-end justify-between gap-2">
                <div>
                  <p className="text-sm font-semibold text-slate-900">
                    {terminal ? STATUS_LABELS[status] : "Collecting qualified leads"}
                  </p>
                  <p className="text-xs text-slate-500">
                    {accepted} of {leadCount || "?"} leads accepted
                  </p>
                </div>
                <p className="text-3xl font-bold text-blue-600">{progress}%</p>
              </div>

              <div className="mt-3 h-3 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${
                    status === "FAILED"
                      ? "bg-red-500"
                      : status === "PARTIAL"
                        ? "bg-amber-500"
                        : status === "COMPLETED"
                          ? "bg-emerald-500"
                          : "bg-blue-600"
                  }`}
                  style={{ width: `${progress}%` }}
                />
              </div>

              <div className="mt-6 grid gap-3 sm:grid-cols-4">
                <div className="rounded-xl border border-slate-100 bg-slate-50 p-4">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    <Users size={13} /> Found
                  </div>
                  <p className="mt-1.5 text-2xl font-bold text-slate-900">
                    {candidates.toLocaleString()}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-100 bg-slate-50 p-4">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    <Clock size={13} /> In queue
                  </div>
                  <p className="mt-1.5 text-2xl font-bold text-blue-700">
                    {inQueue.toLocaleString()}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-100 bg-slate-50 p-4">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    <Eye size={13} /> Inspected
                  </div>
                  <p className="mt-1.5 text-2xl font-bold text-slate-900">
                    {inspected.toLocaleString()}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-100 bg-slate-50 p-4">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    <CheckCircle2 size={13} /> Accepted
                  </div>
                  <p className="mt-1.5 text-2xl font-bold text-slate-900">
                    {accepted}
                    <span className="text-sm font-medium text-slate-500"> / {leadCount || "?"}</span>
                  </p>
                </div>
              </div>

              {status === "COMPLETED" && (
                <div className="mt-5 rounded-xl border border-emerald-200 bg-emerald-50 p-4">
                  <p className="flex items-center gap-2 text-sm font-semibold text-emerald-800">
                    <CheckCircle2 size={16} /> Search completed
                  </p>
                  <p className="mt-1 text-xs text-emerald-700">
                    {accepted} qualified leads are ready to review and export.
                  </p>
                  <Link
                    href={`/results/${jobId}`}
                    className="mt-3 inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    View results <ArrowRight size={14} />
                  </Link>
                </div>
              )}

              {status === "PARTIAL" && (
                <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50 p-4">
                  <p className="flex items-center gap-2 text-sm font-semibold text-amber-800">
                    <AlertTriangle size={16} /> Partial result
                  </p>
                  <p className="mt-1 text-xs text-amber-700">
                    {job?.shortfall_message ??
                      `Only ${accepted} of ${leadCount} leads were found for this search.`}
                  </p>
                  {shortfallEntries.length > 0 && (
                    <ul className="mt-2 space-y-0.5 text-xs text-amber-700">
                      {shortfallEntries.map(([reason, count]) => (
                        <li key={reason}>
                          {reason.replaceAll("_", " ")}: {count}
                        </li>
                      ))}
                    </ul>
                  )}
                  <Link
                    href={`/results/${jobId}`}
                    className="mt-3 inline-flex items-center gap-1 rounded-lg bg-amber-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-amber-700"
                  >
                    View available leads <ArrowRight size={14} />
                  </Link>
                </div>
              )}

              {status === "FAILED" && (
                <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
                  <div className="flex items-start gap-2.5">
                    <XCircle size={16} className="mt-0.5 shrink-0" />
                    <div>
                      <p className="font-semibold">Search failed</p>
                      <p className="mt-1 text-xs">
                        {job?.error_message ?? "Something went wrong while running this job."}
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={handleResume}
                    disabled={resumeBusy}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
                  >
                    {resumeBusy ? <Loader2 size={13} className="animate-spin" /> : <Play size={13} />}
                    Resume from checkpoint
                  </button>
                </div>
              )}

              {status === "CANCELLED" && (
                <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
                  <div className="flex items-start gap-2.5">
                    <XCircle size={16} className="mt-0.5 shrink-0" />
                    <div>
                      <p className="font-semibold">Search cancelled</p>
                      <p className="mt-1 text-xs">
                        Remaining {inQueue.toLocaleString()} queued businesses are paused. Resume anytime from where it stopped, or delete this scan.
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={handleResume}
                    disabled={resumeBusy}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
                  >
                    {resumeBusy ? <Loader2 size={13} className="animate-spin" /> : <Play size={13} />}
                    Resume search
                  </button>
                </div>
              )}

              {actionError && (
                <div className="mt-4 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700">
                  {actionError}
                </div>
              )}

              <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
                <p className="text-xs text-slate-500">
                  You can leave this page and come back anytime from Scan history.
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  {accepted > 0 && running && (
                    <Link
                      href={`/results/${jobId}`}
                      className="inline-flex items-center gap-1 rounded-xl border border-blue-200 bg-blue-50 px-3 py-2 text-xs font-semibold text-blue-700 hover:bg-blue-100"
                    >
                      View live results <ArrowRight size={14} />
                    </Link>
                  )}
                  {running && (
                    <button
                      type="button"
                      onClick={handleCancel}
                      disabled={cancelBusy}
                      className="inline-flex items-center gap-1 rounded-xl border border-red-200 bg-white px-3 py-2 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {cancelBusy ? <Loader2 size={14} className="animate-spin" /> : <XCircle size={14} />}
                      Cancel search
                    </button>
                  )}
                  {(status === "CANCELLED" || status === "FAILED") && (
                    <button
                      type="button"
                      onClick={handleResume}
                      disabled={resumeBusy}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
                    >
                      {resumeBusy ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />}
                      Resume search
                    </button>
                  )}
                  {terminal && !confirmDelete && (
                    <button
                      type="button"
                      onClick={() => setConfirmDelete(true)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-white px-3 py-2 text-xs font-semibold text-red-600 hover:bg-red-50"
                    >
                      <Trash2 size={14} /> Delete scan
                    </button>
                  )}
                  {terminal && confirmDelete && (
                    <div className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-2.5 py-1.5">
                      <span className="text-xs font-medium text-red-700">Delete permanently?</span>
                      <button
                        type="button"
                        onClick={handleDelete}
                        disabled={deleteBusy}
                        className="rounded-lg bg-red-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-red-700 disabled:opacity-60"
                      >
                        {deleteBusy ? "Deleting..." : "Confirm"}
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDelete(false)}
                        disabled={deleteBusy}
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-600 hover:bg-slate-50"
                      >
                        Keep
                      </button>
                    </div>
                  )}
                  {terminal && (
                    <Link
                      href="/"
                      className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      New search <ArrowRight size={14} />
                    </Link>
                  )}
                </div>
              </div>
            </div>
          </section>

          <aside className="space-y-4">
            <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xl shadow-slate-900/5">
              <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-500">
                Candidate queue breakdown
              </p>
              <dl className="mt-4 space-y-2.5 text-xs">
                <div className="flex items-center justify-between">
                  <dt className="text-slate-500">Waiting in queue</dt>
                  <dd className="font-semibold text-blue-700">{queued}</dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-500">Inspecting now</dt>
                  <dd className="font-semibold text-slate-900">{inspecting}</dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-500">Accepted leads</dt>
                  <dd className="font-semibold text-emerald-700">{accepted}</dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-500">Filtered / rejected</dt>
                  <dd className="font-semibold text-amber-700">{rejected}</dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="text-slate-500">Failed inspections</dt>
                  <dd className="font-semibold text-red-600">{failed}</dd>
                </div>
              </dl>

              <div className="mt-5 border-t border-slate-100 pt-4">
                <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-500">
                  Run details
                </p>
                <dl className="mt-3 space-y-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-slate-500">Market</dt>
                    <dd className="font-medium text-slate-800">{marketLabel}</dd>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-slate-500">Niche</dt>
                    <dd className="font-medium text-slate-800">{nicheLabel}</dd>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-slate-500">Created</dt>
                    <dd className="font-medium text-slate-800">{formatDateTime(job?.created_at)}</dd>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-slate-500">Finished</dt>
                    <dd className="font-medium text-slate-800">{formatDateTime(job?.finished_at)}</dd>
                  </div>
                </dl>
              </div>

              <div className="mt-5 grid grid-cols-2 gap-2 border-t border-slate-100 pt-4">
                <Link
                  href="/jobs"
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <History size={13} /> Scan history
                </Link>
                <Link
                  href="/"
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  New search
                </Link>
              </div>
            </div>
          </aside>
        </div>
      </main>
      <LiveMonitorDrawer jobId={jobId} />
    </div>
  );
}
