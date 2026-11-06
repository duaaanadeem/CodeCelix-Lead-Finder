import type { City, Estimate, Market, SearchFilters } from "@/types/search";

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

export const FALLBACK_MARKETS: Market[] = [
  { country: "AE", country_name: "United Arab Emirates", niches: ["REAL_ESTATE", "CLINICS"] },
  { country: "SA", country_name: "Saudi Arabia", niches: ["REAL_ESTATE", "CLINICS"] },
  { country: "QA", country_name: "Qatar", niches: ["REAL_ESTATE", "CLINICS"] },
  { country: "KW", country_name: "Kuwait", niches: ["REAL_ESTATE", "CLINICS"] },
  { country: "BH", country_name: "Bahrain", niches: ["REAL_ESTATE", "CLINICS"] },
  { country: "GB", country_name: "United Kingdom", niches: ["CLINICS", "B2B_AGENCIES", "SAAS"] },
  { country: "US", country_name: "United States", niches: ["REAL_ESTATE", "CLINICS", "B2B_AGENCIES", "SAAS"] },
];

const CITY_GROUPS: Record<string, Array<[string, string]>> = {
  AE: [
    ["Dubai", "Dubai"],
    ["Abu Dhabi", "Abu Dhabi"],
    ["Sharjah", "Sharjah"],
    ["Al Ain", "Abu Dhabi"],
    ["Ajman", "Ajman"],
    ["Ras Al Khaimah", "Ras Al Khaimah"],
    ["Fujairah", "Fujairah"],
    ["Umm Al Quwain", "Umm Al Quwain"],
  ],
  SA: [
    ["Riyadh", "Riyadh"],
    ["Jeddah", "Makkah"],
    ["Dammam", "Eastern Province"],
    ["Khobar", "Eastern Province"],
    ["Mecca", "Makkah"],
    ["Medina", "Madinah"],
    ["Taif", "Makkah"],
    ["Abha", "Asir"],
    ["Tabuk", "Tabuk"],
    ["Buraidah", "Qassim"],
    ["Jubail", "Eastern Province"],
    ["Yanbu", "Madinah"],
  ],
  QA: [
    ["Doha", "Ad Dawhah"],
    ["Al Rayyan", "Ar Rayyan"],
    ["Al Wakrah", "Al Wakrah"],
    ["Al Khor", "Al Khor"],
    ["Lusail", "Ad Dawhah"],
    ["Dukhan", "Ar Rayyan"],
    ["Mesaieed", "Al Wakrah"],
  ],
  KW: [
    ["Kuwait City", "Al Asimah"],
    ["Hawalli", "Hawalli"],
    ["Salmiya", "Hawalli"],
    ["Al Ahmadi", "Al Ahmadi"],
    ["Jahra", "Al Jahra"],
    ["Farwaniya", "Al Farwaniyah"],
    ["Fahaheel", "Al Ahmadi"],
    ["Sabah Al Salem", "Mubarak Al-Kabeer"],
  ],
  BH: [
    ["Manama", "Capital"],
    ["Riffa", "Southern"],
    ["Muharraq", "Muharraq"],
    ["Hamad Town", "Northern"],
    ["Isa Town", "Central"],
    ["Sitra", "Capital"],
    ["Budaiya", "Northern"],
    ["Jidhafs", "Capital"],
  ],
  GB: [
    ["London", "England"],
    ["Manchester", "England"],
    ["Birmingham", "England"],
    ["Leeds", "England"],
    ["Glasgow", "Scotland"],
    ["Edinburgh", "Scotland"],
    ["Bristol", "England"],
    ["Liverpool", "England"],
    ["Cardiff", "Wales"],
    ["Belfast", "Northern Ireland"],
    ["Sheffield", "England"],
    ["Newcastle upon Tyne", "England"],
  ],
  US: [
    ["New York", "New York"],
    ["Los Angeles", "California"],
    ["Chicago", "Illinois"],
    ["Houston", "Texas"],
    ["Phoenix", "Arizona"],
    ["Philadelphia", "Pennsylvania"],
    ["San Antonio", "Texas"],
    ["San Diego", "California"],
    ["Dallas", "Texas"],
    ["San Jose", "California"],
    ["Austin", "Texas"],
    ["Miami", "Florida"],
    ["Seattle", "Washington"],
    ["Denver", "Colorado"],
    ["Boston", "Massachusetts"],
    ["Atlanta", "Georgia"],
  ],
};

export const MOCK_CITIES: Record<string, City[]> = Object.fromEntries(
  Object.entries(CITY_GROUPS).map(([country, groups], countryIndex) => [
    country,
    groups.map(([name, admin1], cityIndex) => ({
      id: 1000000 + countryIndex * 1000 + cityIndex,
      name,
      admin1,
      country,
      population: null,
    })),
  ]),
);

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

export function filterMockCities(
  country: string,
  options: { q?: string; admin1?: string; limit?: number } = {},
): City[] {
  const cities = MOCK_CITIES[country] ?? [];
  const query = options.q?.trim().toLowerCase();
  let result = cities;

  if (query) {
    result = result.filter((city) => city.name.toLowerCase().includes(query));
  }
  if (options.admin1) {
    result = result.filter((city) => city.admin1 === options.admin1);
  }
  if (options.limit && options.limit > 0) {
    result = result.slice(0, options.limit);
  }
  return result;
}
