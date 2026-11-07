"use client";

import { useMemo } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ListChecks,
  Loader2,
  MapPin,
  Search,
  X,
} from "lucide-react";
import type { City } from "@/types/search";

const MAX_RENDERED = 200;
const LARGE_SELECTION = 100;

interface Props {
  country: string;
  cities: City[];
  selected: Record<string, City>;
  loading: boolean;
  query: string;
  onQueryChange: (value: string) => void;
  admin1: string;
  admin1Options: string[];
  onAdmin1Change: (value: string) => void;
  onToggle: (city: City) => void;
  onSelectVisible: () => void;
  onClear: () => void;
}

function getAdmin1Label(country: string): string {
  if (country === "US") return "State";
  if (country === "GB") return "Region / Nation";
  if (["AE", "SA", "QA", "KW", "BH"].includes(country)) return "Emirate / Region";
  return "Region / State";
}

export default function CityMultiSelect({
  country,
  cities,
  selected,
  loading,
  query,
  onQueryChange,
  admin1,
  admin1Options,
  onAdmin1Change,
  onToggle,
  onSelectVisible,
  onClear,
}: Props) {
  const selectedCities = useMemo(() => Object.values(selected), [selected]);
  const selectedCount = selectedCities.length;

  const visibleCities = useMemo(() => cities.slice(0, MAX_RENDERED), [cities]);

  const groups = useMemo(() => {
    const grouped = new Map<string, City[]>();
    for (const city of visibleCities) {
      const key = city.admin1?.trim() || "Other";
      const list = grouped.get(key) ?? [];
      list.push(city);
      grouped.set(key, list);
    }
    return Array.from(grouped.entries()).sort(([a], [b]) => a.localeCompare(b));
  }, [visibleCities]);

  return (
    <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xl shadow-slate-900/5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-sm font-bold text-blue-600 ring-1 ring-blue-100">
            2
          </span>
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              Select cities
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                  selectedCount > 0 ? "bg-blue-100 text-blue-700" : "bg-slate-100 text-slate-500"
                }`}
              >
                {selectedCount} selected
              </span>
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Search by name or narrow by region. Select all matching cities in one click.
            </p>
          </div>
        </div>
      </div>

      <div className="mt-5 grid gap-2 sm:grid-cols-[minmax(0,1fr)_220px]">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
            placeholder="Search cities..."
            aria-label="Search cities"
            className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-9 pr-9 text-sm text-slate-800 shadow-sm transition-colors placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
          />
          {query && (
            <button
              type="button"
              onClick={() => onQueryChange("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
              aria-label="Clear city search"
            >
              <X size={15} />
            </button>
          )}
        </div>

        <div className="relative">
          <select
            value={admin1}
            onChange={(event) => onAdmin1Change(event.target.value)}
            aria-label={`Filter by ${getAdmin1Label(country).toLowerCase()}`}
            className="w-full appearance-none rounded-xl border border-slate-200 bg-white py-2.5 pl-3 pr-9 text-sm text-slate-700 shadow-sm transition-colors focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
          >
            <option value="">Any {getAdmin1Label(country).toLowerCase()}</option>
            {admin1Options.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
          <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={onSelectVisible}
          disabled={loading || cities.length === 0}
          className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs font-semibold text-blue-700 transition-colors hover:bg-blue-100 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <ListChecks size={14} /> Select all matching
          <span className="rounded-full bg-white/70 px-1.5 py-0.5 text-[10px] font-bold text-blue-700">
            {cities.length}
          </span>
        </button>
        <button
          type="button"
          onClick={onClear}
          disabled={selectedCount === 0}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-600 transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <X size={14} /> Clear selection
        </button>
        {loading && (
          <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-400">
            <Loader2 size={12} className="animate-spin" /> Updating
          </span>
        )}
      </div>

      {selectedCount > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 rounded-xl border border-blue-100 bg-blue-50/60 p-2">
          {selectedCities.slice(0, 6).map((city) => (
            <button
              key={city.id}
              type="button"
              onClick={() => onToggle(city)}
              className="group inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 shadow-sm ring-1 ring-slate-200 transition-colors hover:bg-blue-50"
            >
              {city.name}
              <X
                size={11}
                className="text-slate-400 transition-colors group-hover:text-slate-600"
              />
            </button>
          ))}
          {selectedCount > 6 && (
            <span className="inline-flex items-center rounded-full bg-blue-100 px-2.5 py-1 text-[11px] font-semibold text-blue-700">
              +{selectedCount - 6} more
            </span>
          )}
        </div>
      )}

      {selectedCount > LARGE_SELECTION && (
        <div className="mt-3 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-800">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" />
          <span>
            You selected {selectedCount} cities. Large searches take longer and cost more. Consider
            narrowing the list if you only need a few leads.
          </span>
        </div>
      )}

      <div className="mt-3 max-h-80 overflow-y-auto rounded-xl border border-slate-200 bg-white">
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-12 text-sm text-slate-500">
            <Loader2 size={16} className="animate-spin" /> Loading cities...
          </div>
        ) : visibleCities.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-12 text-center">
            <span className="flex h-10 w-10 items-center justify-center rounded-full bg-slate-100 text-slate-400">
              <MapPin size={18} />
            </span>
            <p className="text-sm font-medium text-slate-600">
              {country ? "No cities match your search." : "Select a country to see its cities."}
            </p>
            <p className="text-xs text-slate-400">
              {country ? "Try a shorter name or clear the region filter." : "Cities load per market."}
            </p>
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {groups.map(([region, regionCities]) => (
              <div key={region}>
                <div className="sticky top-0 z-10 flex items-center justify-between border-b border-slate-100 bg-slate-50/95 px-3 py-1.5 backdrop-blur">
                  <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
                    {region}
                  </span>
                  <span className="text-[10px] font-medium text-slate-400">
                    {regionCities.length}
                  </span>
                </div>
                <div className="grid gap-1 p-2 sm:grid-cols-2">
                  {regionCities.map((city) => {
                    const key = String(city.id);
                    const checked = Boolean(selected[key]);
                    return (
                      <label
                        key={key}
                        className={`flex cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors ${
                          checked
                            ? "bg-blue-50 text-blue-900"
                            : "text-slate-700 hover:bg-slate-50"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => onToggle(city)}
                          className="peer sr-only"
                        />
                        <span
                          className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-blue-500/40 ${
                            checked
                              ? "border-blue-600 bg-blue-600 text-white"
                              : "border-slate-300 bg-white"
                          }`}
                        >
                          <Check
                            size={11}
                            strokeWidth={3}
                            className={checked ? "opacity-100" : "opacity-0"}
                          />
                        </span>
                        <span className="truncate">{city.name}</span>
                        {checked && (
                          <span className="ml-auto rounded-full bg-blue-100 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-blue-700">
                            Selected
                          </span>
                        )}
                      </label>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {cities.length > MAX_RENDERED && (
        <p className="mt-2 text-[11px] text-slate-500">
          Showing the first {MAX_RENDERED} of {cities.length} cities. Refine your search or region
          to see the rest.
        </p>
      )}
    </section>
  );
}
