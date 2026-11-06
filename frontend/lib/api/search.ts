import type { JobStatus } from "@/types/lead";
import type {
  City,
  CreateSearchJobRequest,
  CreateSearchJobResult,
  Estimate,
  Market,
  SearchJob,
} from "@/types/search";
import { COUNTRY_LABELS, estimateJob, FALLBACK_MARKETS, filterMockCities } from "@/lib/search-data";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api/v1").replace(/\/+$/, "");

const TERMINAL_STATUSES = new Set<JobStatus>(["COMPLETED", "PARTIAL", "FAILED", "CANCELLED"]);
const JOB_STATUSES = new Set<JobStatus>(["QUEUED", "RUNNING", "COMPLETED", "PARTIAL", "FAILED", "CANCELLED"]);

class ApiError extends Error {
  status: number;

  constructor(method: string, path: string, status: number) {
    super(`${method} ${path} failed (${status})`);
    this.name = "ApiError";
    this.status = status;
  }
}

function buildUrl(path: string): string {
  return `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;
}

function authHeaders(): Record<string, string> {
  const headers: Record<string, string> = {};
  if (typeof window === "undefined") return headers;

  const token =
    window.localStorage.getItem("access_token") ??
    window.localStorage.getItem("auth_token") ??
    window.localStorage.getItem("token");

  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {};
}

function asNumber(value: unknown): number | undefined {
  if (value === null || value === undefined || value === "") return undefined;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

function asString(value: unknown): string | undefined {
  return typeof value === "string" && value.length > 0 ? value : undefined;
}

function makeId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `job-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

async function apiGet(path: string): Promise<unknown> {
  const response = await fetch(buildUrl(path), {
    method: "GET",
    headers: { ...authHeaders() },
    credentials: "include",
    cache: "no-store",
  });
  if (!response.ok) throw new ApiError("GET", path, response.status);
  return response.json();
}

async function apiPost(
  path: string,
  body?: unknown,
  extraHeaders: Record<string, string> = {},
): Promise<unknown> {
  const response = await fetch(buildUrl(path), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
      ...extraHeaders,
    },
    credentials: "include",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new ApiError("POST", path, response.status);
  return response.json().catch(() => ({}));
}

function normalizeMarkets(payload: unknown): Market[] {
  const root = asRecord(payload);
  const raw = Array.isArray(payload) ? payload : root.markets ?? root.countries ?? root.data ?? [];
  if (!Array.isArray(raw)) return [];

  return raw
    .map((item) => {
      const record = asRecord(item);
      const country = (
        asString(record.country) ??
        asString(record.code) ??
        asString(record.country_code) ??
        asString(record.iso2) ??
        ""
      ).toUpperCase();

      const nichesRaw = record.niches ?? record.allowed_niches ?? [];
      const niches = Array.isArray(nichesRaw)
        ? nichesRaw
            .map((niche) => {
              if (typeof niche === "string") return niche;
              const nicheRecord = asRecord(niche);
              return asString(nicheRecord.niche) ?? asString(nicheRecord.code) ?? "";
            })
            .filter((niche) => niche.length > 0)
            .map((niche) => niche.toUpperCase())
        : [];

      const country_name =
        asString(record.country_name) ?? asString(record.name) ?? COUNTRY_LABELS[country] ?? country;

      return { country, country_name, niches };
    })
    .filter((market) => market.country.length > 0 && market.niches.length > 0);
}

function normalizeCities(payload: unknown, country: string): City[] {
  const root = asRecord(payload);
  const raw = Array.isArray(payload) ? payload : root.cities ?? root.data ?? [];
  if (!Array.isArray(raw)) return [];

  return raw
    .map((item): City | null => {
      const record = asRecord(item);
      const id = record.id ?? record.geoname_id ?? record.geonameId;
      const name = asString(record.name) ?? asString(record.city);
      if ((typeof id !== "number" && typeof id !== "string") || !name) return null;

      return {
        id,
        name,
        admin1:
          asString(record.admin1) ?? asString(record.state) ?? asString(record.region) ?? null,
        country: asString(record.country) ?? country,
        lat: asNumber(record.lat) ?? null,
        lng: asNumber(record.lng) ?? null,
        population: asNumber(record.population) ?? null,
      };
    })
    .filter((city): city is City => city !== null);
}

function normalizeEstimate(value: unknown): Estimate | null {
  const record = asRecord(value);
  const minutes_p50 = asNumber(record.minutes_p50) ?? asNumber(record.p50);
  const minutes_p90 = asNumber(record.minutes_p90) ?? asNumber(record.p90);
  if (minutes_p50 === undefined || minutes_p90 === undefined) return null;
  return { minutes_p50, minutes_p90 };
}

function normalizeStatus(value: unknown): JobStatus {
  if (typeof value !== "string") return "QUEUED";
  const status = value.toUpperCase() as JobStatus;
  return JOB_STATUSES.has(status) ? status : "QUEUED";
}

export function normalizeJob(payload: unknown, fallbackId: string): SearchJob {
  const root = asRecord(payload);
  const record = asRecord(root.job ?? root.data ?? payload);

  return {
    id: asString(record.id) ?? asString(record.job_id) ?? fallbackId,
    status: normalizeStatus(record.status),
    lead_count: asNumber(record.lead_count) ?? asNumber(record.requested_count) ?? 0,
    accepted_count: asNumber(record.accepted_count) ?? 0,
    candidates_seen: asNumber(record.candidates_seen) ?? asNumber(record.candidates),
    inspected_count: asNumber(record.inspected_count) ?? asNumber(record.inspected),
    shortfall: (record.shortfall as Record<string, number> | null | undefined) ?? null,
    shortfall_message:
      asString(record.shortfall_message) ?? asString(record.message) ?? null,
    error_message: asString(record.error_message) ?? null,
    estimate: normalizeEstimate(record.estimate),
    created_at: asString(record.created_at),
    finished_at: asString(record.finished_at) ?? null,
  };
}

export function applyJobEvent(
  previous: SearchJob | null,
  event: unknown,
  fallbackId: string,
): SearchJob {
  const root = asRecord(event);
  const record = asRecord(root.data ?? event);
  const base: SearchJob =
    previous ?? {
      id: fallbackId,
      status: "QUEUED",
      lead_count: 0,
      accepted_count: 0,
    };

  const next: SearchJob = { ...base };

  if (typeof record.status === "string") {
    const status = record.status.toUpperCase() as JobStatus;
    if (JOB_STATUSES.has(status)) next.status = status;
  }

  const accepted = asNumber(record.accepted_count) ?? asNumber(record.accepted) ?? asNumber(record.leads_accepted);
  if (accepted !== undefined) next.accepted_count = accepted;

  const candidates =
    asNumber(record.candidates_seen) ?? asNumber(record.candidates) ?? asNumber(record.candidates_found);
  if (candidates !== undefined) next.candidates_seen = candidates;

  const inspected =
    asNumber(record.inspected_count) ?? asNumber(record.inspected) ?? asNumber(record.sites_inspected);
  if (inspected !== undefined) next.inspected_count = inspected;

  const leadCount = asNumber(record.lead_count) ?? asNumber(record.requested_count);
  if (leadCount !== undefined) next.lead_count = leadCount;

  if (record.shortfall !== undefined) {
    next.shortfall = (record.shortfall as Record<string, number> | null) ?? null;
  }

  const shortfallMessage = asString(record.shortfall_message) ?? asString(record.message);
  if (shortfallMessage) next.shortfall_message = shortfallMessage;
  if (asString(record.error_message)) next.error_message = asString(record.error_message);

  return next;
}

export async function getMarkets(): Promise<Market[]> {
  try {
    const payload = await apiGet("/markets");
    const markets = normalizeMarkets(payload);
    if (markets.length > 0) return markets;
  } catch (error) {
    console.warn("Markets API unavailable, using bundled market data:", error);
  }
  return FALLBACK_MARKETS;
}

export async function getCities(
  country: string,
  options: { q?: string; admin1?: string; limit?: number } = {},
): Promise<City[]> {
  const params = new URLSearchParams();
  if (options.q) params.set("q", options.q);
  if (options.admin1) params.set("admin1", options.admin1);
  if (options.limit) params.set("limit", String(options.limit));
  const query = params.toString();

  try {
    const payload = await apiGet(`/markets/${country}/cities${query ? `?${query}` : ""}`);
    return normalizeCities(payload, country);
  } catch (error) {
    console.warn("Cities API unavailable, using bundled city data:", error);
    return filterMockCities(country, options);
  }
}

export async function createSearchJob(
  request: CreateSearchJobRequest,
  idempotencyKey: string = makeId(),
): Promise<CreateSearchJobResult> {
  try {
    const payload = await apiPost("/search-jobs", request, { "Idempotency-Key": idempotencyKey });
    const record = asRecord(asRecord(payload).job ?? payload);
    const id = asString(record.id) ?? asString(record.job_id);
    if (!id) throw new Error("Search job response did not include an id");

    return {
      id,
      status: normalizeStatus(record.status),
      estimate: normalizeEstimate(record.estimate),
    };
  } catch (error) {
    if (
      error instanceof ApiError &&
      error.status >= 400 &&
      error.status < 500 &&
      error.status !== 404
    ) {
      throw error;
    }

    console.warn("Search job API unavailable, running a local preview job:", error);
    return {
      id: makeId(),
      status: "QUEUED",
      estimate: estimateJob(request.country, request.niche, request.lead_count),
    };
  }
}

export async function getSearchJob(jobId: string): Promise<SearchJob> {
  const payload = await apiGet(`/search-jobs/${jobId}`);
  return normalizeJob(payload, jobId);
}

export async function cancelSearchJob(jobId: string): Promise<{ id: string; status: JobStatus }> {
  try {
    const payload = await apiPost(`/search-jobs/${jobId}/cancel`);
    const record = asRecord(payload);
    return { id: asString(record.id) ?? jobId, status: normalizeStatus(record.status ?? "CANCELLED") };
  } catch (error) {
    console.warn("Cancel API unavailable, stopping the local preview job:", error);
    return { id: jobId, status: "CANCELLED" };
  }
}

interface JobEventHandlers {
  onEvent: (event: unknown) => void;
  onOpen?: () => void;
  onError?: (error: unknown) => void;
  signal?: AbortSignal;
}

export async function streamSearchJobEvents(
  jobId: string,
  handlers: JobEventHandlers,
): Promise<void> {
  const response = await fetch(buildUrl(`/search-jobs/${jobId}/events`), {
    method: "GET",
    headers: { Accept: "text/event-stream", ...authHeaders() },
    credentials: "include",
    cache: "no-store",
    signal: handlers.signal,
  });

  if (!response.ok || !response.body) {
    throw new Error(`SSE stream failed (${response.status})`);
  }

  handlers.onOpen?.();

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });

      let separator = buffer.match(/\r?\n\r?\n/);
      while (separator && separator.index !== undefined) {
        const block = buffer.slice(0, separator.index);
        buffer = buffer.slice(separator.index + separator[0].length);

        const data = block
          .split(/\r?\n/)
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trim())
          .join("\n");

        if (data) {
          try {
            const event: unknown = JSON.parse(data);
            handlers.onEvent(event);
            const record = asRecord(asRecord(event).data ?? event);
            if (typeof record.status === "string" && TERMINAL_STATUSES.has(record.status as JobStatus)) {
              await reader.cancel().catch(() => undefined);
              return;
            }
          } catch (error) {
            console.warn("Skipped malformed progress event:", error);
          }
        }

        separator = buffer.match(/\r?\n\r?\n/);
      }
    }

    handlers.onError?.(new Error("Live progress stream ended"));
  } catch (error) {
    if ((error as { name?: string })?.name !== "AbortError") {
      handlers.onError?.(error);
    }
    throw error;
  }
}
