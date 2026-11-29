import type { JobStatus } from "@/types/lead";

export type Niche = "REAL_ESTATE" | "CLINICS" | "B2B_AGENCIES" | "SAAS";
export type CountryCode = "AE" | "SA" | "QA" | "KW" | "BH" | "GB" | "US";

export interface Market {
  country: string;
  country_name: string;
  niches: string[];
}

export interface City {
  id: string | number;
  name: string;
  admin1?: string | null;
  country?: string;
  lat?: number | null;
  lng?: number | null;
  population?: number | null;
}

export interface SearchFilters {
  whatsapp_confirmed_only: boolean;
  no_chatbot_only: boolean;
  manual_whatsapp_only: boolean;
  website_required: boolean;
  exclude_previously_exported: boolean;
}

export interface Estimate {
  minutes_p50: number;
  minutes_p90: number;
}

export interface CreateSearchJobRequest {
  country: string;
  niche: string;
  city_ids: (string | number)[];
  all_cities: boolean;
  lead_count: number;
  filters: SearchFilters;
}

export interface CreateSearchJobResult {
  id: string;
  status: JobStatus;
  estimate?: Estimate | null;
}

export interface SearchJob {
  id: string;
  country?: string | null;
  niche?: string | null;
  status: JobStatus;
  stop_reason?: string | null;
  lead_count: number;
  accepted_count: number;
  candidates_seen?: number;
  queued_count?: number;
  inspecting_count?: number;
  inspected_count?: number;
  rejected_count?: number;
  failed_count?: number;
  discovery_status?: string | null;
  discovery_queries_done?: number;
  discovery_queries_total?: number;
  current_city?: string | null;
  shortfall?: Record<string, number> | null;
  shortfall_message?: string | null;
  error_message?: string | null;
  estimate?: Estimate | null;
  created_at?: string;
  started_at?: string | null;
  finished_at?: string | null;
}

export interface LastSearchRecord {
  id: string;
  country: string;
  niche: string;
  lead_count: number;
  status: JobStatus;
  created_at: string;
}

export interface ActivityCandidate {
  business_id: string;
  name: string;
  website_url?: string | null;
  status: string;
  attempts: number;
  reject_reason?: string | null;
  last_error?: string | null;
  wa_status?: string | null;
  wa_type?: string | null;
  chatbot_value?: string | null;
  updated_at?: string | null;
}

export interface ActivityEvent {
  id: number;
  type: string;
  payload: Record<string, unknown>;
  created_at?: string | null;
}

export interface JobActivity {
  job_id: string;
  status: JobStatus;
  inspector_online: boolean;
  inspection_queue_depth: number;
  recent_events: ActivityEvent[];
  candidates: ActivityCandidate[];
}
