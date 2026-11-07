"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Eye,
  Loader2,
  Users,
  XCircle,
} from "lucide-react";
import type { JobStatus } from "@/types/lead";
import type { LastSearchRecord, SearchJob } from "@/types/search";
import {
  applyJobEvent,
  cancelSearchJob,
  getSearchJob,
  streamSearchJobEvents,
} from "@/lib/api/search";
import { LEAD_COUNT_DEFAULT } from "@/lib/search-data";
import { readLastSearch, saveLastSearch } from "@/lib/use-last-search";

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
  if (status === "COMPLETED") return "bg-green-100 text-green-700";
  if (status === "PARTIAL") return "bg-amber-100 text-amber-700";
  if (status === "FAILED") return "bg-red-100 text-red-700";
  if (status === "CANCELLED") return "bg-gray-200 text-gray-700";
  if (status === "RUNNING") return "bg-blue-100 text-blue-700";
  return "bg-purple-100 text-purple-700";
}

export default function JobProgressView({ jobId }: Props) {
  const [job, setJob] = useState<SearchJob | null>(null);
  const [loading, setLoading] = useState(true);
  const [live, setLive] = useState(false);
  const [demo, setDemo] = useState(false);
  const [cancelBusy, setCancelBusy] = useState(false);

  const demoTimer = useRef<ReturnType<typeof setInterval> | null>(null);
  const demoStarted = useRef(false);
  const persistedStatus = useRef<JobStatus | null>(null);

  const startDemo = useCallback(
    (seedLeadCount?: number) => {
      if (demoStarted.current) return;
      demoStarted.current = true;

      setDemo(true);

      const record = readLastSearch();
      const stored = record?.id === jobId ? record : null;
      const total = Math.max(1, seedLeadCount ?? stored?.lead_count ?? LEAD_COUNT_DEFAULT);

      if (stored && TERMINAL_STATUSES.has(stored.status)) {
        const terminalAccepted =
          stored.status === "COMPLETED"
            ? total
            : stored.status === "PARTIAL"
              ? Math.max(1, Math.floor(total / 2))
              : 0;

        setJob({
          id: jobId,
          status: stored.status,
          lead_count: total,
          accepted_count: terminalAccepted,
          candidates_seen: total,
          inspected_count: total,
        });
        return;
      }

      setLive(true);

      let accepted = 0;
      let candidates = 0;
      let inspected = 0;

      setJob({
        id: jobId,
        status: "QUEUED",
        lead_count: total,
        accepted_count: 0,
        candidates_seen: 0,
        inspected_count: 0,
      });

      const timer = setInterval(() => {
        candidates += 8 + Math.round(Math.random() * 30);
        inspected = Math.min(candidates, inspected + 5 + Math.round(Math.random() * 18));

        if (accepted < total && Math.random() > 0.12) {
          accepted = Math.min(total, accepted + 1 + Math.floor(Math.random() * 3));
        }

        const status: JobStatus = accepted >= total ? "COMPLETED" : "RUNNING";
        setJob({
          id: jobId,
          status,
          lead_count: total,
          accepted_count: accepted,
          candidates_seen: candidates,
          inspected_count: inspected,
        });

        if (accepted >= total) {
          clearInterval(timer);
          if (demoTimer.current === timer) demoTimer.current = null;
        }
      }, 1200);

      demoTimer.current = timer;
    },
    [jobId],
  );

  useEffect(() => {
    let active = true;

    getSearchJob(jobId)
      .then((loaded) => {
        if (active) setJob(loaded);
      })
      .catch((error) => {
        console.warn("Search job API unavailable, starting a preview job:", error);
        if (active) startDemo();
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [jobId, startDemo]);

  const jobStatus = job?.status;
  const jobIsTerminal = jobStatus ? TERMINAL_STATUSES.has(jobStatus) : false;

  useEffect(() => {
    if (loading || demo || jobIsTerminal) return;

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
  }, [jobId, demo, loading, jobIsTerminal]);

  useEffect(() => {
    if (demo || !jobStatus || TERMINAL_STATUSES.has(jobStatus)) return;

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
    }, 5000);

    return () => clearInterval(timer);
  }, [jobId, demo, jobStatus]);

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
    return () => {
      if (demoTimer.current) clearInterval(demoTimer.current);
    };
  }, []);

  const handleCancel = async () => {
    setCancelBusy(true);
    let nextStatus: JobStatus = "CANCELLED";
    try {
      const result = await cancelSearchJob(jobId);
      nextStatus = result.status;
    } catch (error) {
      console.warn("Cancel request failed:", error);
    } finally {
      if (demoTimer.current) {
        clearInterval(demoTimer.current);
        demoTimer.current = null;
      }
      setJob((previous) =>
        previous
          ? { ...previous, status: nextStatus }
          : { id: jobId, status: nextStatus, lead_count: 0, accepted_count: 0 },
      );
      setCancelBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-gray-50">
        <div className="flex items-center gap-2 text-sm text-gray-500">
          <Loader2 size={18} className="animate-spin" /> Loading search job...
        </div>
      </div>
    );
  }

  const status = job?.status ?? "QUEUED";
  const leadCount = job?.lead_count ?? 0;
  const accepted = job?.accepted_count ?? 0;
  const candidates = job?.candidates_seen ?? 0;
  const inspected = job?.inspected_count ?? 0;
  const progress = leadCount > 0 ? Math.min(100, Math.round((accepted / leadCount) * 100)) : 0;
  const terminal = jobIsTerminal;
  const running = status === "QUEUED" || status === "RUNNING";
  const shortfallEntries = job?.shortfall ? Object.entries(job.shortfall) : [];

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6 lg:py-12">
        <Link
          href="/"
          className="mb-4 inline-flex items-center gap-1 text-sm font-medium text-blue-700 hover:text-blue-800"
        >
          New search
        </Link>

        <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold text-gray-900 sm:text-3xl">Search progress</h1>
            <p className="mt-1 font-mono text-xs text-gray-500">Job {jobId}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded-full px-3 py-1 text-xs font-semibold ${statusBadgeClasses(status)}`}>
              {STATUS_LABELS[status]}
            </span>
            {!terminal && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1 text-xs font-medium text-gray-600 ring-1 ring-gray-200">
                <span
                  className={`h-2 w-2 rounded-full ${
                    demo ? "bg-amber-500" : live ? "animate-pulse bg-green-500" : "bg-gray-400"
                  }`}
                />
                {demo ? "Preview mode" : live ? "Live" : "Reconnecting"}
              </span>
            )}
          </div>
        </header>

        <section className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <p className="text-sm font-semibold text-gray-900">
                {terminal ? STATUS_LABELS[status] : "Collecting qualified leads"}
              </p>
              <p className="text-xs text-gray-500">
                {accepted} of {leadCount || "?"} leads accepted
              </p>
            </div>
            <p className="text-3xl font-bold text-blue-700">{progress}%</p>
          </div>

          <div className="mt-3 h-3 w-full overflow-hidden rounded-full bg-gray-100">
            <div
              className={`h-full rounded-full transition-all duration-500 ${
                status === "FAILED"
                  ? "bg-red-500"
                  : status === "PARTIAL"
                    ? "bg-amber-500"
                    : status === "COMPLETED"
                      ? "bg-green-500"
                      : "bg-blue-600"
              }`}
              style={{ width: `${progress}%` }}
            />
          </div>

          <div className="mt-6 grid gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-gray-100 bg-gray-50 p-4">
              <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-gray-500">
                <Users size={14} /> Candidates found
              </div>
              <p className="mt-1 text-2xl font-bold text-gray-900">
                {candidates.toLocaleString()}
              </p>
            </div>
            <div className="rounded-lg border border-gray-100 bg-gray-50 p-4">
              <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-gray-500">
                <Eye size={14} /> Websites inspected
              </div>
              <p className="mt-1 text-2xl font-bold text-gray-900">{inspected.toLocaleString()}</p>
            </div>
            <div className="rounded-lg border border-gray-100 bg-gray-50 p-4">
              <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-gray-500">
                <CheckCircle2 size={14} /> Leads accepted
              </div>
              <p className="mt-1 text-2xl font-bold text-gray-900">
                {accepted}
                <span className="text-sm font-medium text-gray-500"> / {leadCount || "?"}</span>
              </p>
            </div>
          </div>

          {demo && (
            <div className="mt-5 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
              <AlertTriangle size={15} className="mt-0.5 shrink-0" />
              <span>
                Preview mode: the backend progress API is not reachable, so this job is simulated
                locally. Once the API is connected, the same screen streams real progress.
              </span>
            </div>
          )}

          {status === "COMPLETED" && (
            <div className="mt-5 rounded-lg border border-green-200 bg-green-50 p-4">
              <p className="flex items-center gap-2 text-sm font-semibold text-green-800">
                <CheckCircle2 size={16} /> Search completed
              </p>
              <p className="mt-1 text-xs text-green-700">
                {accepted} qualified leads are ready to review and export.
              </p>
              <Link
                href={`/results/${jobId}`}
                className="mt-3 inline-flex items-center gap-1 rounded-lg bg-green-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-green-700"
              >
                View results <ArrowRight size={14} />
              </Link>
            </div>
          )}

          {status === "PARTIAL" && (
            <div className="mt-5 rounded-lg border border-amber-200 bg-amber-50 p-4">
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
                className="mt-3 inline-flex items-center gap-1 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
              >
                View available leads <ArrowRight size={14} />
              </Link>
            </div>
          )}

          {status === "FAILED" && (
            <div className="mt-5 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
              <XCircle size={16} className="mt-0.5 shrink-0" />
              <div>
                <p className="font-semibold">Search failed</p>
                <p className="mt-1 text-xs">
                  {job?.error_message ?? "Something went wrong while running this job."}
                </p>
              </div>
            </div>
          )}

          {status === "CANCELLED" && (
            <div className="mt-5 flex items-start gap-2 rounded-lg border border-gray-200 bg-gray-50 p-4 text-sm text-gray-700">
              <XCircle size={16} className="mt-0.5 shrink-0" />
              <div>
                <p className="font-semibold">Search cancelled</p>
                <p className="mt-1 text-xs">No further candidates will be inspected for this job.</p>
              </div>
            </div>
          )}

          <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-gray-100 pt-4">
            <p className="text-xs text-gray-500">
              You can leave this page and come back. The job keeps running in the background.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              {accepted > 0 && running && (
                <Link
                  href={`/results/${jobId}`}
                  className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-100"
                >
                  View live results <ArrowRight size={14} />
                </Link>
              )}
              {running && (
                <button
                  type="button"
                  onClick={handleCancel}
                  disabled={cancelBusy}
                  className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {cancelBusy ? <Loader2 size={14} className="animate-spin" /> : <XCircle size={14} />}
                  Cancel search
                </button>
              )}
              {terminal && (
                <Link
                  href="/"
                  className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
                >
                  Start another search <ArrowRight size={14} />
                </Link>
              )}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
