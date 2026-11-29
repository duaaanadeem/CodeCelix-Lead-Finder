"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  ExternalLink,
  Loader2,
  RefreshCw,
  Server,
  X,
  XCircle,
} from "lucide-react";
import type { ActivityCandidate, JobActivity } from "@/types/search";
import { getSearchJobActivity } from "@/lib/api/search";

interface Props {
  jobId: string;
}

function candidateBadge(status: string): string {
  if (status === "ACCEPTED") return "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200";
  if (status === "INSPECTING") return "bg-blue-50 text-blue-700 ring-1 ring-blue-200";
  if (status === "INSPECTED") return "bg-cyan-50 text-cyan-700 ring-1 ring-cyan-200";
  if (status === "FAILED") return "bg-red-50 text-red-700 ring-1 ring-red-200";
  if (status === "REJECTED") return "bg-amber-50 text-amber-700 ring-1 ring-amber-200";
  return "bg-slate-100 text-slate-600 ring-1 ring-slate-200";
}

function formatTime(iso?: string | null): string {
  if (!iso) return "";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return "";
  return parsed.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function formatReason(candidate: ActivityCandidate): string | null {
  if (candidate.last_error) return candidate.last_error.replaceAll("_", " ").toLowerCase();
  if (candidate.reject_reason) return candidate.reject_reason.replaceAll("_", " ").toLowerCase();
  return null;
}

export default function LiveMonitorDrawer({ jobId }: Props) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"websites" | "events">("websites");
  const [autoWatch, setAutoWatch] = useState(false);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activity, setActivity] = useState<JobActivity | null>(null);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);

  const fetchSnapshot = useCallback(
    async (manual = false) => {
      if (manual) setRefreshing(true);
      try {
        const data = await getSearchJobActivity(jobId, 50);
        setActivity(data);
        setError(null);
        setCheckedAt(
          new Date().toLocaleTimeString(undefined, {
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
          }),
        );
      } catch (err) {
        console.warn("Could not load live monitor snapshot:", err);
        setError("Could not load monitor snapshot. Check that the backend API is running.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [jobId],
  );

  // Initial snapshot only runs when the user opens the drawer.
  useEffect(() => {
    if (!open) return;
    let active = true;
    getSearchJobActivity(jobId, 50)
      .then((data) => {
        if (!active) return;
        setActivity(data);
        setError(null);
        setCheckedAt(
          new Date().toLocaleTimeString(undefined, {
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
          }),
        );
      })
      .catch((err) => {
        if (!active) return;
        console.warn("Could not load live monitor snapshot:", err);
        setError("Could not load monitor snapshot. Check that the backend API is running.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, jobId]);

  // Auto-watch runs ONLY when drawer is open AND explicitly toggled on.
  useEffect(() => {
    if (!open || !autoWatch) return;
    const timer = setInterval(() => {
      void fetchSnapshot(false);
    }, 3000);
    return () => clearInterval(timer);
  }, [open, autoWatch, fetchSnapshot]);

  const handleOpen = () => {
    setLoading(true);
    setOpen(true);
  };

  const handleClose = () => {
    setOpen(false);
    setAutoWatch(false);
  };

  const candidates = activity?.candidates ?? [];
  const events = activity?.recent_events ?? [];

  return (
    <>
      {!open && (
        <button
          type="button"
          onClick={handleOpen}
          aria-label="Open live activity monitor"
          className="fixed right-0 top-1/2 z-30 flex -translate-y-1/2 flex-col items-center gap-2 rounded-l-2xl border border-r-0 border-slate-700/80 bg-slate-950 px-2.5 py-4 text-white shadow-2xl shadow-slate-950/40 transition-all hover:bg-slate-900 hover:pr-3.5"
        >
          <Activity size={17} className="text-cyan-300" />
          <span
            className="text-[11px] font-semibold tracking-wider text-slate-100"
            style={{ writingMode: "vertical-rl" }}
          >
            Monitor
          </span>
          <span className="rounded bg-blue-500/25 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wider text-blue-200 ring-1 ring-blue-400/30">
            Beta
          </span>
        </button>
      )}

      {open && (
        <div className="fixed inset-0 z-40 flex justify-end bg-slate-950/40 backdrop-blur-[1px]">
          <div className="flex h-full w-full max-w-lg flex-col border-l border-slate-200 bg-white shadow-2xl">
            <header className="flex items-center justify-between border-b border-slate-200 bg-slate-950 px-5 py-4 text-white">
              <div className="flex items-center gap-2.5">
                <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-500/20 text-cyan-300 ring-1 ring-blue-400/30">
                  <Activity size={16} />
                </span>
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-sm font-semibold">Live activity monitor</h2>
                    <span className="rounded-full bg-blue-500/20 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-blue-200 ring-1 ring-blue-400/30">
                      Beta
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-400">
                    On-demand inspection snapshot{checkedAt ? ` · checked ${checkedAt}` : ""}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={handleClose}
                aria-label="Close live monitor"
                className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-white/10 hover:text-white"
              >
                <X size={18} />
              </button>
            </header>

            <div className="border-b border-slate-200 bg-slate-50 px-5 py-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs">
                  <Server size={14} className="text-slate-500" />
                  <span className="font-medium text-slate-700">Inspector worker:</span>
                  {activity?.inspector_online ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
                      <CheckCircle2 size={11} /> Online
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                      <XCircle size={11} /> Offline
                    </span>
                  )}
                </div>
                <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-semibold text-slate-700 ring-1 ring-slate-200">
                  Redis queue: {activity?.inspection_queue_depth ?? 0}
                </span>
              </div>

              {activity && !activity.inspector_online && activity.inspection_queue_depth > 0 && (
                <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-800">
                  Start the inspector worker from <code className="font-mono">backend/</code>:{" "}
                  <code className="font-mono font-semibold">
                    python -m arq app.workers.inspector_worker.WorkerSettings
                  </code>
                </p>
              )}

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => void fetchSnapshot(true)}
                  disabled={refreshing}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
                >
                  <RefreshCw size={13} className={refreshing ? "animate-spin" : ""} />
                  Check activity now
                </button>

                <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
                  <input
                    type="checkbox"
                    checked={autoWatch}
                    onChange={(event) => setAutoWatch(event.target.checked)}
                    className="h-3.5 w-3.5 rounded border-slate-300 text-blue-600"
                  />
                  Auto-watch (3s)
                </label>
              </div>
            </div>

            <div className="flex border-b border-slate-200 px-5">
              <button
                type="button"
                onClick={() => setTab("websites")}
                className={`border-b-2 px-3 py-2.5 text-xs font-semibold transition-colors ${
                  tab === "websites"
                    ? "border-blue-600 text-blue-700"
                    : "border-transparent text-slate-500 hover:text-slate-800"
                }`}
              >
                Websites ({candidates.length})
              </button>
              <button
                type="button"
                onClick={() => setTab("events")}
                className={`border-b-2 px-3 py-2.5 text-xs font-semibold transition-colors ${
                  tab === "events"
                    ? "border-blue-600 text-blue-700"
                    : "border-transparent text-slate-500 hover:text-slate-800"
                }`}
              >
                Events ({events.length})
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-5">
              {loading ? (
                <div className="flex items-center justify-center gap-2 py-12 text-xs text-slate-500">
                  <Loader2 size={16} className="animate-spin text-blue-600" />
                  Checking worker &amp; website status...
                </div>
              ) : error ? (
                <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
                  {error}
                </div>
              ) : tab === "websites" ? (
                candidates.length === 0 ? (
                  <p className="py-12 text-center text-xs text-slate-500">
                    No businesses saved for inspection yet. Click &ldquo;Check activity now&rdquo; after discovery progresses.
                  </p>
                ) : (
                  <ul className="space-y-2.5">
                    {candidates.map((cand) => {
                      const reason = formatReason(cand);
                      return (
                        <li
                          key={cand.business_id}
                          className="rounded-xl border border-slate-200/80 bg-white p-3 shadow-xs"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <p className="truncate text-xs font-semibold text-slate-900">
                                {cand.name}
                              </p>
                              {cand.website_url ? (
                                <a
                                  href={cand.website_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="mt-0.5 inline-flex max-w-full items-center gap-1 truncate text-[11px] text-blue-600 hover:underline"
                                >
                                  <span className="truncate">{cand.website_url}</span>
                                  <ExternalLink size={10} className="shrink-0" />
                                </a>
                              ) : (
                                <p className="mt-0.5 text-[11px] text-slate-400">No website URL</p>
                              )}
                            </div>
                            <span
                              className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${candidateBadge(cand.status)}`}
                            >
                              {cand.status === "INSPECTING" && (
                                <Loader2 size={10} className="animate-spin" />
                              )}
                              {cand.status}
                            </span>
                          </div>

                          <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px] text-slate-500">
                            {cand.wa_status && (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">
                                WA: {cand.wa_status} ({cand.wa_type ?? "UNKNOWN"})
                              </span>
                            )}
                            {cand.chatbot_value && (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-700">
                                Bot: {cand.chatbot_value}
                              </span>
                            )}
                            {reason && (
                              <span className="text-amber-700">{reason}</span>
                            )}
                            {cand.updated_at && (
                              <span className="ml-auto text-slate-400">
                                {formatTime(cand.updated_at)}
                              </span>
                            )}
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                )
              ) : events.length === 0 ? (
                <p className="py-12 text-center text-xs text-slate-500">
                  No pipeline events logged yet.
                </p>
              ) : (
                <ul className="space-y-2.5">
                  {events.map((evt) => (
                    <li
                      key={evt.id}
                      className="rounded-xl border border-slate-200/80 bg-slate-50/60 p-3 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[11px] font-semibold text-blue-700">
                          {evt.type}
                        </span>
                        <span className="text-[10px] text-slate-400">
                          {formatTime(evt.created_at)}
                        </span>
                      </div>
                      <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap break-all font-mono text-[10px] text-slate-600">
                        {JSON.stringify(evt.payload)}
                      </pre>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
