import type { Estimate, SearchFilters } from "@/types/search";

export const NICHE_LABELS: Record<string, string> = {
  REAL_ESTATE: "Real Estate",
  CLINICS: "Clinics",
  B2B_AGENCIES: "B2B Agencies",
  SAAS: "SaaS",
};

export const COUNTRY_LABELS: Record<string, string> = {
  AE: "United Arab Emirates",
  SA: "Saudi Arabia",
  QA: "Qatar",
  KW: "Kuwait",
  BH: "Bahrain",
  GB: "United Kingdom",
  US: "United States",
};

export const DEFAULT_FILTERS: SearchFilters = {
  whatsapp_confirmed_only: true,
  no_chatbot_only: false,
  manual_whatsapp_only: false,
  website_required: false,
  exclude_previously_exported: true,
};

export const LEAD_COUNT_MIN = 10;
export const LEAD_COUNT_MAX = 200;
export const LEAD_COUNT_DEFAULT = 50;

const GULF_COUNTRIES = new Set(["AE", "SA", "QA", "KW", "BH"]);

export function estimateJob(country: string, niche: string, leadCount: number): Estimate {
  if (!country || !niche || !Number.isFinite(leadCount)) {
    return { minutes_p50: 0, minutes_p90: 0 };
  }

  const highYield = GULF_COUNTRIES.has(country) && (niche === "REAL_ESTATE" || niche === "CLINICS");
  const minutesPerLeadP50 = highYield ? 0.2 : 0.5;
  const minutesPerLeadP90 = highYield ? 0.34 : 0.85;

  const minutes_p50 = Math.max(2, Math.round(leadCount * minutesPerLeadP50 + 2));
  const minutes_p90 = Math.max(minutes_p50 + 2, Math.round(leadCount * minutesPerLeadP90 + 3));

  return { minutes_p50, minutes_p90 };
}
