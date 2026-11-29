"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  Briefcase,
  Building2,
  Check,
  Cloud,
  History,
  Loader2,
  MapPin,
  Minus,
  Play,
  Plus,
  Radar,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Target,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { City, LastSearchRecord, Market, SearchFilters } from "@/types/search";
import { createSearchJob, getCities, getMarkets } from "@/lib/api/search";
import {
  COUNTRY_LABELS,
  DEFAULT_FILTERS,
  LEAD_COUNT_DEFAULT,
  LEAD_COUNT_MAX,
  LEAD_COUNT_MIN,
  NICHE_LABELS,
} from "@/lib/search-data";
import { clearLastSearch, saveLastSearch, useLastSearch } from "@/lib/use-last-search";
import CityMultiSelect from "./CityMultiSelect";
import EstimateCard from "./EstimateCard";
import FilterToggles from "./FilterToggles";

const LEAD_PRESETS = [25, 50, 100, 200];

const NICHE_ICONS: Record<string, LucideIcon> = {
  REAL_ESTATE: Building2,
  CLINICS: Stethoscope,
  B2B_AGENCIES: Briefcase,
  SAAS: Cloud,
};

const STATUS_LABELS: Record<string, string> = {
  QUEUED: "Queued",
  RUNNING: "Running",
  COMPLETED: "Completed",
  PARTIAL: "Partial",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
};

const STATUS_STYLES: Record<string, string> = {
  QUEUED: "bg-purple-100 text-purple-700",
  RUNNING: "bg-blue-100 text-blue-700",
  COMPLETED: "bg-emerald-100 text-emerald-700",
  PARTIAL: "bg-amber-100 text-amber-700",
  FAILED: "bg-red-100 text-red-700",
  CANCELLED: "bg-slate-200 text-slate-700",
};

type FormErrors = Partial<Record<"country" | "niche" | "cities" | "lead_count", string>>;

export default function SearchForm() {
  const router = useRouter();

  const [markets, setMarkets] = useState<Market[]>([]);
  const [marketsLoading, setMarketsLoading] = useState(true);
  const [marketsError, setMarketsError] = useState<string | null>(null);

  const [country, setCountry] = useState("");
  const [niche, setNiche] = useState("");

  const [cityPool, setCityPool] = useState<City[]>([]);
  const [filteredCities, setFilteredCities] = useState<City[]>([]);
  const [citiesLoading, setCitiesLoading] = useState(false);
  const [selected, setSelected] = useState<Record<string, City>>({});
  const [cityQuery, setCityQuery] = useState("");
  const [admin1, setAdmin1] = useState("");
  const cityRequestId = useRef(0);

  const [leadCountInput, setLeadCountInput] = useState(String(LEAD_COUNT_DEFAULT));
  const [filters, setFilters] = useState<SearchFilters>(DEFAULT_FILTERS);

  const [errors, setErrors] = useState<FormErrors>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const lastJob = useLastSearch();

  useEffect(() => {
    const resetSubmitting = () => setSubmitting(false);
    window.addEventListener("pageshow", resetSubmitting);
    return () => {
      window.removeEventListener("pageshow", resetSubmitting);
    };
  }, []);

  useEffect(() => {
    let active = true;
    getMarkets()
      .then((list) => {
        if (!active) return;
        setMarkets(list);
        setMarketsError(null);
      })
      .catch((error) => {
        if (!active) return;
        console.warn("Failed to load markets:", error);
        setMarkets([]);
        setMarketsError("Could not load markets. Please refresh the page and try again.");
      })
      .finally(() => {
        if (active) setMarketsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!country) return;

    let active = true;

    getCities(country, { limit: 1000 })
      .then((list) => {
        if (!active) return;
        setCityPool(list);
      })
      .catch((error) => {
        if (!active) return;
        console.warn("Failed to load cities:", error);
        setCityPool([]);
      })
      .finally(() => {
        if (active) setCitiesLoading(false);
      });

    return () => {
      active = false;
    };
  }, [country]);

  const isFiltering = cityQuery.trim().length > 0 || admin1.length > 0;
  const cities = isFiltering ? filteredCities : cityPool;

  useEffect(() => {
    if (!country || !isFiltering) return;

    let active = true;
    const requestId = ++cityRequestId.current;

    const timer = setTimeout(() => {
      getCities(country, {
        q: cityQuery.trim() || undefined,
        admin1: admin1 || undefined,
        limit: 500,
      })
        .then((list) => {
          if (active && requestId === cityRequestId.current) setFilteredCities(list);
        })
        .catch((error) => {
          if (!active || requestId !== cityRequestId.current) return;
          console.warn("Failed to filter cities:", error);
          setFilteredCities([]);
        })
        .finally(() => {
          if (active && requestId === cityRequestId.current) setCitiesLoading(false);
        });
    }, 300);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [country, cityQuery, admin1, isFiltering]);

  const admin1Options = useMemo(() => {
    const unique = new Set<string>();
    for (const city of cityPool) {
      const region = city.admin1?.trim();
      if (region) unique.add(region);
    }
    return Array.from(unique).sort((a, b) => a.localeCompare(b));
  }, [cityPool]);

  const activeMarket = useMemo(
    () => markets.find((market) => market.country === country),
    [markets, country],
  );
  const nicheOptions = activeMarket?.niches ?? [];
  const selectedCities = useMemo(() => Object.values(selected), [selected]);
  const selectedCount = selectedCities.length;
  const leadCount = Number(leadCountInput);
  const activeFilterCount = useMemo(
    () => Object.values(filters).filter(Boolean).length,
    [filters],
  );

  const handleCountryChange = (nextCountry: string) => {
    if (nextCountry === country) return;
    setCountry(nextCountry);
    setNiche("");
    setSelected({});
    setCityQuery("");
    setAdmin1("");
    setCityPool([]);
    setFilteredCities([]);
    setCitiesLoading(Boolean(nextCountry));
    setErrors({});
  };

  const handleCityQueryChange = useCallback(
    (value: string) => {
      setCityQuery(value);
      setCitiesLoading(value.trim().length > 0 || admin1.length > 0);
    },
    [admin1],
  );

  const handleAdmin1Change = useCallback(
    (value: string) => {
      setAdmin1(value);
      setCitiesLoading(value.length > 0 || cityQuery.trim().length > 0);
    },
    [cityQuery],
  );

  const toggleCity = useCallback((city: City) => {
    setSelected((previous) => {
      const key = String(city.id);
      if (previous[key]) {
        const next = { ...previous };
        delete next[key];
        return next;
      }
      return { ...previous, [key]: city };
    });
  }, []);

  const selectVisibleCities = useCallback(() => {
    setSelected((previous) => {
      const next = { ...previous };
      for (const city of cities) {
        next[String(city.id)] = city;
      }
      return next;
    });
  }, [cities]);

  const clearCities = useCallback(() => setSelected({}), []);

  const updateFilter = useCallback((key: keyof SearchFilters, value: boolean) => {
    setFilters((previous) => ({ ...previous, [key]: value }));
  }, []);

  const adjustLeadCount = useCallback(
    (delta: number) => {
      const current = Number.isFinite(leadCount) ? leadCount : LEAD_COUNT_DEFAULT;
      const next = Math.min(
        LEAD_COUNT_MAX,
        Math.max(LEAD_COUNT_MIN, Math.round(current) + delta),
      );
      setLeadCountInput(String(next));
    },
    [leadCount],
  );

  const dismissLastJob = () => {
    clearLastSearch();
  };

  const validate = (): boolean => {
    const nextErrors: FormErrors = {};

    if (!country) nextErrors.country = "Select a country.";
    if (!niche) {
      nextErrors.niche = "Select a niche.";
    } else if (activeMarket && !activeMarket.niches.includes(niche)) {
      nextErrors.niche = "This niche is not available in the selected country.";
    }

    if (selectedCount === 0) nextErrors.cities = "Select at least one city.";
    if (!Number.isFinite(leadCount) || !Number.isInteger(leadCount)) {
      nextErrors.lead_count = "Enter a whole number of leads.";
    } else if (leadCount < LEAD_COUNT_MIN || leadCount > LEAD_COUNT_MAX) {
      nextErrors.lead_count = `Lead count must be between ${LEAD_COUNT_MIN} and ${LEAD_COUNT_MAX}.`;
    }

    setErrors(nextErrors);
    return Object.keys(nextErrors).length === 0;
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitError(null);

    if (!validate()) return;

    setSubmitting(true);

    try {
      const result = await createSearchJob({
        country,
        niche,
        city_ids: selectedCities.map((city) => city.id),
        all_cities: false,
        lead_count: Math.round(leadCount),
        filters,
      });

      const record: LastSearchRecord = {
        id: result.id,
        country,
        niche,
        lead_count: Math.round(leadCount),
        status: result.status,
        created_at: new Date().toISOString(),
      };

      saveLastSearch(record);
      setSubmitting(false);

      router.push(`/search/${result.id}`);
    } catch (error) {
      console.warn("Could not create the search job:", error);
      setSubmitError("Could not start the search. Please try again.");
      setSubmitting(false);
    }
  };

  const lastJobIsActive = lastJob?.status === "RUNNING" || lastJob?.status === "QUEUED";
  const lastJobHref = lastJob
    ? lastJob.status === "COMPLETED" || lastJob.status === "PARTIAL"
      ? `/results/${lastJob.id}`
      : `/search/${lastJob.id}`
    : "#";

  const summaryTitle = country
    ? `${niche ? (NICHE_LABELS[niche] ?? niche) : "Choose a niche"} · ${
        COUNTRY_LABELS[country] ?? country
      }`
    : "Build your search";

  return (
    <div className="min-h-screen bg-slate-50">
      <div className="relative overflow-hidden bg-slate-950">
        <div className="pointer-events-none absolute inset-0">
          <div className="absolute -left-24 top-0 h-80 w-80 rounded-full bg-blue-500/25 blur-3xl" />
          <div className="absolute right-0 top-0 h-96 w-96 rounded-full bg-cyan-400/10 blur-3xl" />
          <div className="absolute inset-0 bg-[linear-gradient(to_right,rgba(255,255,255,0.04)_1px,transparent_1px),linear-gradient(to_bottom,rgba(255,255,255,0.04)_1px,transparent_1px)] bg-size-[56px_56px] mask-[linear-gradient(to_bottom,black,transparent)]" />
        </div>

        <div className="relative mx-auto flex max-w-6xl items-center justify-between px-4 py-5 sm:px-6">
          <Link href="/" className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-linear-to-br from-blue-500 to-cyan-400 shadow-lg shadow-blue-500/30 ring-1 ring-white/20">
              <Radar size={20} className="text-white" />
            </span>
            <span>
              <span className="block text-sm font-semibold tracking-tight text-white">CodeCelix</span>
              <span className="block text-[10px] font-semibold uppercase tracking-[0.28em] text-blue-300/80">
                Lead Finder
              </span>
            </span>
          </Link>

          <div className="hidden items-center gap-2 sm:flex">
            <Link
              href="/jobs"
              className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/5 px-3 py-1 text-[11px] font-medium text-slate-200 backdrop-blur transition-colors hover:bg-white/10"
            >
              <History size={12} className="text-cyan-300" />
              Scan history
            </Link>
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-[11px] font-medium text-slate-300 backdrop-blur">
              WhatsApp-first prospecting
            </span>
            <span className="rounded-full border border-blue-400/20 bg-blue-400/10 px-3 py-1 text-[11px] font-semibold text-blue-200">
              v1.0
            </span>
          </div>
        </div>

        <div className="relative mx-auto max-w-6xl px-4 pb-28 pt-8 sm:px-6 lg:pt-12">
          <div className="max-w-3xl">
            <p className="inline-flex items-center gap-2 rounded-full border border-blue-400/20 bg-blue-400/10 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.16em] text-blue-200">
              <Sparkles size={13} /> Deterministic lead detection
            </p>
            <h1 className="mt-5 text-4xl font-semibold tracking-tight text-white sm:text-5xl">
              Find businesses that publish{" "}
              <span className="bg-linear-to-r from-blue-300 via-cyan-200 to-blue-400 bg-clip-text text-transparent">
                WhatsApp
              </span>
              , minus the bots.
            </h1>
            <p className="mt-4 max-w-2xl text-sm leading-6 text-slate-300 sm:text-base">
              Choose a market and cities. We discover businesses, inspect their websites, and return
              only leads with published WhatsApp that are not already using a chatbot.
            </p>
          </div>

          <div className="mt-8 grid max-w-2xl grid-cols-1 gap-3 sm:grid-cols-3">
            {[
              { icon: ShieldCheck, label: "Published number detection", value: "Evidence-backed" },
              { icon: Bot, label: "Chatbot signals", value: "20+ vendors" },
              { icon: Target, label: "Lead quality", value: "Filter-first" },
            ].map(({ icon: Icon, label, value }) => (
              <div
                key={label}
                className="flex items-center gap-3 rounded-xl border border-white/10 bg-white/5 px-3.5 py-3 backdrop-blur"
              >
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-blue-500/15 text-blue-300 ring-1 ring-blue-400/20">
                  <Icon size={16} />
                </span>
                <div className="min-w-0">
                  <p className="truncate text-xs font-semibold text-white">{value}</p>
                  <p className="truncate text-[10px] text-slate-400">{label}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <main className="relative z-10 mx-auto -mt-16 max-w-6xl px-4 pb-16 sm:px-6">
        {lastJob && (
          <div className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xl shadow-slate-900/5">
            <div className="flex flex-wrap items-center gap-3">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600 ring-1 ring-blue-100">
                <History size={18} />
              </span>
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-slate-400">
                  Last search
                </p>
                <p className="text-sm font-semibold text-slate-900">
                  {NICHE_LABELS[lastJob.niche] ?? lastJob.niche} in{" "}
                  {COUNTRY_LABELS[lastJob.country] ?? lastJob.country} &middot;{" "}
                  {lastJob.lead_count} leads
                </p>
              </div>
              <span
                className={`rounded-full px-2.5 py-1 text-[10px] font-semibold ${
                  STATUS_STYLES[lastJob.status] ?? "bg-slate-100 text-slate-600"
                }`}
              >
                {STATUS_LABELS[lastJob.status] ?? lastJob.status}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <Link
                href="/jobs"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-50"
              >
                All scans
              </Link>
              <Link
                href={lastJobHref}
                className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-slate-800"
              >
                {lastJobIsActive
                  ? "Resume search"
                  : lastJob.status === "COMPLETED" || lastJob.status === "PARTIAL"
                    ? "View results"
                    : "View progress"}
                <ArrowRight size={14} />
              </Link>
              <button
                type="button"
                onClick={dismissLastJob}
                className="rounded-lg p-2 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
                aria-label="Dismiss last search"
              >
                <X size={16} />
              </button>
            </div>
          </div>
        )}

        <form onSubmit={handleSubmit} className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
          <div className="space-y-5">
            <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xl shadow-slate-900/5 sm:p-6">
              <div className="flex items-start gap-3">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-sm font-bold text-blue-600 ring-1 ring-blue-100">
                  1
                </span>
                <div>
                  <h2 className="text-base font-semibold text-slate-900">Choose your market</h2>
                  <p className="mt-0.5 text-xs text-slate-500">
                    One job covers one country and one niche. Only valid pairs are shown.
                  </p>
                </div>
                {marketsLoading && (
                  <span className="ml-auto inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-500">
                    <Loader2 size={11} className="animate-spin" /> Loading
                  </span>
                )}
              </div>

              {marketsError && (
                <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
                  <AlertTriangle size={15} className="mt-0.5 shrink-0" />
                  <span>{marketsError}</span>
                </div>
              )}

              <div className="mt-5">
                <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">
                  Country
                </p>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  {markets.map((market) => {
                    const active = country === market.country;
                    return (
                      <button
                        key={market.country}
                        type="button"
                        onClick={() => handleCountryChange(market.country)}
                        disabled={marketsLoading}
                        aria-pressed={active}
                        className={`relative flex flex-col items-start gap-1 rounded-xl border p-3 text-left transition-all disabled:cursor-not-allowed disabled:opacity-60 ${
                          active
                            ? "border-blue-500 bg-blue-50/80 ring-1 ring-blue-500/20"
                            : "border-slate-200 bg-white hover:-translate-y-0.5 hover:border-blue-300 hover:shadow-md hover:shadow-slate-900/5"
                        }`}
                      >
                        <span
                          className={`flex h-7 w-7 items-center justify-center rounded-lg text-[10px] font-bold ${
                            active ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-600"
                          }`}
                        >
                          {market.country}
                        </span>
                        <span className="text-xs font-semibold leading-tight text-slate-800">
                          {market.country_name}
                        </span>
                        <span className="text-[10px] text-slate-500">
                          {market.niches.length} {market.niches.length === 1 ? "niche" : "niches"}
                        </span>
                        {active && (
                          <span className="absolute right-2 top-2 flex h-4 w-4 items-center justify-center rounded-full bg-blue-600 text-white">
                            <Check size={10} strokeWidth={3} />
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
                {errors.country && (
                  <p className="mt-2 text-xs font-medium text-red-600">{errors.country}</p>
                )}
              </div>

              <div className="mt-5">
                <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">
                  Niche
                </p>
                {country ? (
                  <div className="flex flex-wrap gap-2">
                    {nicheOptions.map((option) => {
                      const Icon = NICHE_ICONS[option] ?? Building2;
                      const active = niche === option;
                      return (
                        <button
                          key={option}
                          type="button"
                          onClick={() => setNiche(option)}
                          aria-pressed={active}
                          className={`inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-xs font-semibold transition-all ${
                            active
                              ? "border-blue-600 bg-blue-600 text-white shadow-md shadow-blue-600/20"
                              : "border-slate-200 bg-white text-slate-600 hover:border-blue-300 hover:text-blue-700"
                          }`}
                        >
                          <Icon size={15} />
                          {NICHE_LABELS[option] ?? option}
                          {active && <Check size={13} strokeWidth={3} />}
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/60 px-3 py-4 text-xs text-slate-500">
                    Pick a country first to see its available niches.
                  </div>
                )}
                {errors.niche && (
                  <p className="mt-2 text-xs font-medium text-red-600">{errors.niche}</p>
                )}
              </div>
            </section>

            <CityMultiSelect
              country={country}
              cities={cities}
              selected={selected}
              loading={citiesLoading}
              query={cityQuery}
              onQueryChange={handleCityQueryChange}
              admin1={admin1}
              admin1Options={admin1Options}
              onAdmin1Change={handleAdmin1Change}
              onToggle={toggleCity}
              onSelectVisible={selectVisibleCities}
              onClear={clearCities}
            />
            {errors.cities && (
              <p className="-mt-2 text-xs font-medium text-red-600">{errors.cities}</p>
            )}

            <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xl shadow-slate-900/5 sm:p-6">
              <div className="flex items-start gap-3">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-sm font-bold text-blue-600 ring-1 ring-blue-100">
                  3
                </span>
                <div>
                  <h2 className="text-base font-semibold text-slate-900">Set your lead target</h2>
                  <p className="mt-0.5 text-xs text-slate-500">
                    How many qualified leads should this search aim to collect?
                  </p>
                </div>
              </div>

              <div className="mt-5 grid gap-4 sm:grid-cols-[auto_minmax(0,1fr)] sm:items-center">
                <div className="flex items-center justify-center gap-2 rounded-2xl border border-slate-200 bg-slate-50/70 p-2">
                  <button
                    type="button"
                    onClick={() => adjustLeadCount(-10)}
                    aria-label="Decrease lead count by 10"
                    className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 transition-colors hover:border-blue-300 hover:text-blue-600"
                  >
                    <Minus size={15} />
                  </button>
                  <div className="text-center">
                    <input
                      type="number"
                      min={LEAD_COUNT_MIN}
                      max={LEAD_COUNT_MAX}
                      step={1}
                      value={leadCountInput}
                      aria-label="Number of leads"
                      onChange={(event) => setLeadCountInput(event.target.value)}
                      className="w-24 appearance-none rounded-md border-0 bg-transparent text-center text-3xl font-semibold tracking-tight text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/30 [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
                    />
                    <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-400">
                      leads
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => adjustLeadCount(10)}
                    aria-label="Increase lead count by 10"
                    className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 transition-colors hover:border-blue-300 hover:text-blue-600"
                  >
                    <Plus size={15} />
                  </button>
                </div>

                <div>
                  <div className="flex flex-wrap gap-1.5">
                    {LEAD_PRESETS.map((preset) => (
                      <button
                        key={preset}
                        type="button"
                        onClick={() => setLeadCountInput(String(preset))}
                        className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                          leadCount === preset
                            ? "border-blue-600 bg-blue-600 text-white"
                            : "border-slate-200 bg-white text-slate-600 hover:border-blue-300 hover:text-blue-700"
                        }`}
                      >
                        {preset}
                      </button>
                    ))}
                  </div>
                  <p className="mt-2 text-xs text-slate-500">
                    Between {LEAD_COUNT_MIN} and {LEAD_COUNT_MAX} leads. Default is{" "}
                    {LEAD_COUNT_DEFAULT}.
                  </p>
                  {errors.lead_count && (
                    <p className="mt-1 text-xs font-medium text-red-600">{errors.lead_count}</p>
                  )}
                </div>
              </div>
            </section>

            <FilterToggles filters={filters} onChange={updateFilter} />

            {submitError && (
              <div className="flex items-start gap-2.5 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
                <AlertTriangle size={17} className="mt-0.5 shrink-0" />
                <span>{submitError}</span>
              </div>
            )}
          </div>

          <aside className="h-fit lg:sticky lg:top-6">
            <div className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-xl shadow-slate-900/10">
              <div className="relative overflow-hidden bg-linear-to-br from-slate-900 via-slate-900 to-blue-950 px-5 py-5 text-white">
                <div className="absolute -right-8 -top-8 h-24 w-24 rounded-full bg-blue-500/25 blur-2xl" />
                <p className="relative text-[10px] font-semibold uppercase tracking-[0.22em] text-blue-300/80">
                  Search summary
                </p>
                <p className="relative mt-1.5 text-lg font-semibold leading-tight">
                  {summaryTitle}
                </p>
                <p className="relative mt-1 text-xs text-slate-300">
                  {selectedCount} {selectedCount === 1 ? "city" : "cities"} selected
                </p>
              </div>

              <div className="space-y-4 p-5">
                <div className="grid grid-cols-2 gap-2 text-center">
                  <div className="rounded-xl bg-slate-50 p-3 ring-1 ring-slate-100">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                      Target
                    </p>
                    <p className="mt-1 text-xl font-semibold text-slate-900">
                      {Number.isFinite(leadCount) ? Math.max(0, Math.round(leadCount)) : 0}
                    </p>
                    <p className="text-[10px] text-slate-500">leads</p>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3 ring-1 ring-slate-100">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                      Filters
                    </p>
                    <p className="mt-1 text-xl font-semibold text-slate-900">{activeFilterCount}</p>
                    <p className="text-[10px] text-slate-500">active</p>
                  </div>
                </div>

                {selectedCount > 0 ? (
                  <div>
                    <div className="flex items-center justify-between">
                      <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                        <MapPin size={12} /> Cities
                      </p>
                      <button
                        type="button"
                        onClick={clearCities}
                        className="text-[11px] font-medium text-blue-600 transition-colors hover:text-blue-700"
                      >
                        Clear
                      </button>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {selectedCities.slice(0, 4).map((city) => (
                        <button
                          key={city.id}
                          type="button"
                          onClick={() => toggleCity(city)}
                          className="group inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 transition-colors hover:bg-slate-200"
                        >
                          {city.name}
                          <X
                            size={11}
                            className="text-slate-400 transition-colors group-hover:text-slate-600"
                          />
                        </button>
                      ))}
                      {selectedCount > 4 && (
                        <span className="inline-flex items-center rounded-full bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700">
                          +{selectedCount - 4} more
                        </span>
                      )}
                    </div>
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/60 p-3 text-xs leading-5 text-slate-500">
                    Select at least one city to continue.
                  </div>
                )}

                <EstimateCard country={country} niche={niche} leadCount={leadCount} />

                <button
                  type="submit"
                  disabled={submitting || marketsLoading}
                  className="group flex w-full items-center justify-center gap-2 rounded-xl bg-linear-to-r from-blue-600 to-blue-500 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-blue-600/20 transition-all hover:from-blue-500 hover:to-blue-400 hover:shadow-blue-500/30 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {submitting ? (
                    <>
                      <Loader2 size={16} className="animate-spin" /> Starting...
                    </>
                  ) : (
                    <>
                      <Play size={16} /> Start search
                      <ArrowRight
                        size={16}
                        className="transition-transform group-hover:translate-x-0.5"
                      />
                    </>
                  )}
                </button>
                <p className="text-center text-[11px] leading-relaxed text-slate-400">
                  Runs in the background. You can leave this page and come back.
                </p>
              </div>
            </div>
          </aside>
        </form>

        <p className="mt-10 text-center text-[11px] text-slate-400">
          CodeCelix Lead Finder · WhatsApp-first prospect discovery
        </p>
      </main>
    </div>
  );
}
