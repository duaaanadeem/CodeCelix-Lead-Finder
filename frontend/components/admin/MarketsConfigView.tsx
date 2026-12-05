"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Globe,
  Loader2,
  MapPin,
  Plus,
  RefreshCw,
  Save,
  Search,
  Trash2,
} from "lucide-react";
import {
  getAdminCityDistricts,
  getAdminCountryNiches,
  replaceAdminCityDistricts,
  setCountryEnabled,
  updateAdminCountryNiches,
} from "@/lib/api/admin";
import { getApiErrorMessage } from "@/lib/api/auth";
import { getCities, getMarkets } from "@/lib/api/search";
import { COUNTRY_LABELS, NICHE_LABELS } from "@/lib/search-data";
import type { CityDistrictInput, CountryNicheItem } from "@/types/admin";
import type { City } from "@/types/search";

const BASE_COUNTRIES = ["AE", "SA", "QA", "KW", "BH", "GB", "US"];
const BASE_NICHES = ["REAL_ESTATE", "CLINICS", "B2B_AGENCIES", "SAAS"];

interface DistrictDraftRow {
  localId: string;
  name: string;
  lat: string;
  lng: string;
  radius_km: string;
  sort_order: string;
  enabled: boolean;
}

function makeDraftId(): string {
  return `row-${Math.random().toString(36).slice(2, 10)}`;
}

function pairKey(country: string, niche: string): string {
  return `${country}:${niche}`;
}

export default function MarketsConfigView() {
  const [matrixItems, setMatrixItems] = useState<CountryNicheItem[]>([]);
  const [pendingMatrix, setPendingMatrix] = useState<Record<string, boolean>>({});
  const [countryStatus, setCountryStatus] = useState<Record<string, boolean>>({});
  const [togglingCountry, setTogglingCountry] = useState<string | null>(null);

  const [loadingMatrix, setLoadingMatrix] = useState(true);
  const [savingMatrix, setSavingMatrix] = useState(false);

  const [districtCountry, setDistrictCountry] = useState("AE");
  const [cityQuery, setCityQuery] = useState("");
  const [cityOptions, setCityOptions] = useState<City[]>([]);
  const [loadingCities, setLoadingCities] = useState(false);
  const [selectedCity, setSelectedCity] = useState<City | null>(null);
  const [districtRows, setDistrictRows] = useState<DistrictDraftRow[]>([]);
  const [loadingDistricts, setLoadingDistricts] = useState(false);
  const [savingDistricts, setSavingDistricts] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const loadMatrixAndCountries = useCallback(async () => {
    setError(null);
    setLoadingMatrix(true);
    try {
      const [items, activeMarkets] = await Promise.all([
        getAdminCountryNiches(),
        getMarkets(),
      ]);
      setMatrixItems(items);
      setPendingMatrix({});

      const enabledCodes = new Set(activeMarkets.map((m) => m.country));
      const allCodes = new Set([...BASE_COUNTRIES, ...items.map((i) => i.country)]);
      const nextStatus: Record<string, boolean> = {};
      for (const cc of allCodes) {
        nextStatus[cc] = enabledCodes.has(cc);
      }
      setCountryStatus(nextStatus);
    } catch (err) {
      setError(getApiErrorMessage(err, "Could not load market configuration."));
    } finally {
      setLoadingMatrix(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([getAdminCountryNiches(), getMarkets()])
      .then(([items, activeMarkets]) => {
        if (!active) return;
        setMatrixItems(items);
        setPendingMatrix({});

        const enabledCodes = new Set(activeMarkets.map((m) => m.country));
        const allCodes = new Set([...BASE_COUNTRIES, ...items.map((i) => i.country)]);
        const nextStatus: Record<string, boolean> = {};
        for (const cc of allCodes) {
          nextStatus[cc] = enabledCodes.has(cc);
        }
        setCountryStatus(nextStatus);
      })
      .catch((err) => {
        if (!active) return;
        setError(getApiErrorMessage(err, "Could not load market configuration."));
      })
      .finally(() => {
        if (active) setLoadingMatrix(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      setLoadingCities(true);
      getCities(districtCountry, { q: cityQuery.trim() || undefined, limit: 30 })
        .then((cities) => {
          if (active) setCityOptions(cities);
        })
        .catch(() => {
          if (active) setCityOptions([]);
        })
        .finally(() => {
          if (active) setLoadingCities(false);
        });
    }, 220);

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [cityQuery, districtCountry]);

  const countries = useMemo(() => {
    const set = new Set([...BASE_COUNTRIES, ...matrixItems.map((i) => i.country)]);
    return Array.from(set);
  }, [matrixItems]);

  const niches = useMemo(() => {
    const set = new Set([...BASE_NICHES, ...matrixItems.map((i) => i.niche)]);
    return Array.from(set);
  }, [matrixItems]);

  const savedMatrixMap = useMemo(() => {
    const map: Record<string, boolean> = {};
    for (const item of matrixItems) {
      map[pairKey(item.country, item.niche)] = item.enabled;
    }
    return map;
  }, [matrixItems]);

  const pendingCount = Object.keys(pendingMatrix).length;

  const toggleMatrixCell = (country: string, niche: string) => {
    const key = pairKey(country, niche);
    const savedVal = savedMatrixMap[key];
    const currentEffective =
      key in pendingMatrix ? pendingMatrix[key] : Boolean(savedVal);
    const nextVal = !currentEffective;

    setSuccessMsg(null);
    setPendingMatrix((prev) => {
      const next = { ...prev };
      if (savedVal !== undefined && nextVal === savedVal) {
        delete next[key];
      } else {
        next[key] = nextVal;
      }
      return next;
    });
  };

  const handleSaveMatrix = async () => {
    const updates: CountryNicheItem[] = Object.entries(pendingMatrix).map(
      ([key, enabled]) => {
        const [country, niche] = key.split(":");
        return { country, niche, enabled };
      },
    );
    if (updates.length === 0) return;

    setError(null);
    setSuccessMsg(null);
    setSavingMatrix(true);
    try {
      const updated = await updateAdminCountryNiches(updates);
      setMatrixItems(updated);
      setPendingMatrix({});
      setSuccessMsg(`Saved ${updates.length} country-niche ${updates.length === 1 ? "pair" : "pairs"}.`);
    } catch (err) {
      setError(getApiErrorMessage(err, "Failed to update country-niche matrix."));
    } finally {
      setSavingMatrix(false);
    }
  };

  const handleToggleCountry = async (cc: string) => {
    const nextEnabled = !countryStatus[cc];
    setError(null);
    setSuccessMsg(null);
    setTogglingCountry(cc);
    try {
      const res = await setCountryEnabled(cc, nextEnabled);
      setCountryStatus((prev) => ({ ...prev, [cc]: res.enabled }));
      setSuccessMsg(
        `${COUNTRY_LABELS[cc] ?? cc} (${cc}) is now ${res.enabled ? "enabled" : "disabled"}.`,
      );
    } catch (err) {
      setError(getApiErrorMessage(err, `Failed to update rollout gate for ${cc}.`));
    } finally {
      setTogglingCountry(null);
    }
  };

  const handleSelectCity = async (city: City) => {
    const cityNumericId = Number(city.id);
    if (!Number.isFinite(cityNumericId)) {
      setError(`Invalid GeoName id for city '${city.name}'.`);
      return;
    }
    setSelectedCity(city);
    setError(null);
    setSuccessMsg(null);
    setLoadingDistricts(true);
    try {
      const rows = await getAdminCityDistricts(cityNumericId);
      setDistrictRows(
        rows.map((r) => ({
          localId: makeDraftId(),
          name: r.name,
          lat: r.lat === null ? "" : String(r.lat),
          lng: r.lng === null ? "" : String(r.lng),
          radius_km: r.radius_km === null ? "" : String(r.radius_km),
          sort_order: String(r.sort_order),
          enabled: r.enabled,
        })),
      );
    } catch (err) {
      setError(getApiErrorMessage(err, `Could not load districts for ${city.name}.`));
      setDistrictRows([]);
    } finally {
      setLoadingDistricts(false);
    }
  };

  const addEmptyDistrict = () => {
    setDistrictRows((prev) => [
      ...prev,
      {
        localId: makeDraftId(),
        name: "",
        lat: "",
        lng: "",
        radius_km: "3.0",
        sort_order: String(prev.length + 1),
        enabled: true,
      },
    ]);
  };

  const handleSaveDistricts = async () => {
    if (!selectedCity) return;
    setError(null);
    setSuccessMsg(null);

    const payload: CityDistrictInput[] = [];
    const seenNames = new Set<string>();

    for (let idx = 0; idx < districtRows.length; idx += 1) {
      const row = districtRows[idx];
      const name = row.name.trim();
      if (!name) {
        setError(`District row #${idx + 1} needs a non-empty name.`);
        return;
      }
      const lower = name.toLowerCase();
      if (seenNames.has(lower)) {
        setError(`Duplicate district name '${name}'. Names must be unique per city.`);
        return;
      }
      seenNames.add(lower);

      const lat = row.lat.trim() ? Number(row.lat.trim()) : null;
      if (lat !== null && (!Number.isFinite(lat) || lat < -90 || lat > 90)) {
        setError(`District '${name}': latitude must be between -90 and 90.`);
        return;
      }

      const lng = row.lng.trim() ? Number(row.lng.trim()) : null;
      if (lng !== null && (!Number.isFinite(lng) || lng < -180 || lng > 180)) {
        setError(`District '${name}': longitude must be between -180 and 180.`);
        return;
      }

      const radius = row.radius_km.trim() ? Number(row.radius_km.trim()) : null;
      if (radius !== null && (!Number.isFinite(radius) || radius <= 0 || radius >= 1000)) {
        setError(`District '${name}': radius_km must be > 0 and < 1000.`);
        return;
      }

      const sortOrder = row.sort_order.trim() ? Number.parseInt(row.sort_order.trim(), 10) : idx;
      if (!Number.isFinite(sortOrder)) {
        setError(`District '${name}': sort_order must be an integer.`);
        return;
      }

      payload.push({
        name,
        lat,
        lng,
        radius_km: radius,
        sort_order: sortOrder,
        enabled: row.enabled,
      });
    }

    const cityNumericId = Number(selectedCity.id);
    if (!Number.isFinite(cityNumericId)) {
      setError(`Invalid GeoName id for city '${selectedCity.name}'.`);
      return;
    }

    setSavingDistricts(true);
    try {
      const res = await replaceAdminCityDistricts(cityNumericId, payload);
      setSuccessMsg(`Saved ${res.districts} districts for ${selectedCity.name}.`);
    } catch (err) {
      setError(getApiErrorMessage(err, `Could not save districts for ${selectedCity.name}.`));
    } finally {
      setSavingDistricts(false);
    }
  };

  return (
    <div className="space-y-6">
      {error && (
        <div className="flex items-start gap-2.5 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          <AlertCircle size={17} className="mt-0.5 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {successMsg && (
        <div className="flex items-start gap-2.5 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          <CheckCircle2 size={17} className="mt-0.5 shrink-0 text-emerald-600" />
          <span>{successMsg}</span>
        </div>
      )}

      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-50 text-blue-600 ring-1 ring-blue-100">
              <Globe size={18} />
            </span>
            <div>
              <h2 className="text-base font-semibold text-slate-900">Country Rollout Gates</h2>
              <p className="text-xs text-slate-500">
                Toggle entire countries live via <code className="font-mono">PUT /v1/admin/countries/&#123;cc&#125;</code>.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void loadMatrixAndCountries()}
            disabled={loadingMatrix}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw size={13} className={loadingMatrix ? "animate-spin" : ""} />
            Refresh
          </button>
        </div>

        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {countries.map((cc) => {
            const enabled = Boolean(countryStatus[cc]);
            const busy = togglingCountry === cc;
            return (
              <div
                key={cc}
                className="flex items-center justify-between rounded-xl border border-slate-200 px-4 py-3"
              >
                <div>
                  <div className="text-sm font-semibold text-slate-900">
                    {COUNTRY_LABELS[cc] ?? cc}
                  </div>
                  <div className="font-mono text-xs text-slate-500">{cc}</div>
                </div>
                <button
                  type="button"
                  onClick={() => void handleToggleCountry(cc)}
                  disabled={busy || loadingMatrix}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                    enabled
                      ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200 hover:bg-emerald-100"
                      : "bg-slate-100 text-slate-600 ring-1 ring-slate-200 hover:bg-slate-200"
                  }`}
                >
                  {busy && <Loader2 size={12} className="animate-spin" />}
                  {enabled ? "Enabled" : "Disabled"}
                </button>
              </div>
            );
          })}
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200/80 bg-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-6 py-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Country x Niche Matrix</h2>
            <p className="text-xs text-slate-500">
              Click any cell to enable, disable, or add a country-niche pair, then save changes.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {pendingCount > 0 && (
              <button
                type="button"
                onClick={() => setPendingMatrix({})}
                disabled={savingMatrix}
                className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Reset
              </button>
            )}
            <button
              type="button"
              onClick={() => void handleSaveMatrix()}
              disabled={pendingCount === 0 || savingMatrix}
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400"
            >
              {savingMatrix ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
              Save matrix{pendingCount > 0 ? ` (${pendingCount})` : ""}
            </button>
          </div>
        </div>

        {loadingMatrix ? (
          <div className="flex items-center justify-center py-12 text-slate-500">
            <Loader2 size={20} className="mr-2 animate-spin text-blue-600" />
            <span className="text-sm">Loading country-niche matrix...</span>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50/70 text-xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-6 py-3">Country</th>
                  {niches.map((n) => (
                    <th key={n} className="px-4 py-3 text-center">
                      {NICHE_LABELS[n] ?? n}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {countries.map((cc) => (
                  <tr key={cc} className="hover:bg-slate-50/50">
                    <td className="px-6 py-3.5 font-medium text-slate-900">
                      {COUNTRY_LABELS[cc] ?? cc}{" "}
                      <span className="font-mono text-xs text-slate-400">({cc})</span>
                    </td>
                    {niches.map((n) => {
                      const key = pairKey(cc, n);
                      const saved = savedMatrixMap[key];
                      const isPending = key in pendingMatrix;
                      const effective = isPending ? pendingMatrix[key] : Boolean(saved);
                      const unconfigured = saved === undefined && !isPending;

                      return (
                        <td key={n} className="px-4 py-3 text-center">
                          <button
                            type="button"
                            onClick={() => toggleMatrixCell(cc, n)}
                            className={`inline-flex items-center justify-center gap-1 rounded-xl px-3 py-1.5 text-xs font-semibold transition-all ${
                              isPending ? "ring-2 ring-amber-400 " : ""
                            }${
                              effective
                                ? "bg-emerald-50 text-emerald-700 border border-emerald-200 hover:bg-emerald-100"
                                : unconfigured
                                  ? "bg-slate-50 text-slate-400 border border-dashed border-slate-200 hover:border-slate-300 hover:text-slate-600"
                                  : "bg-slate-100 text-slate-600 border border-slate-200 hover:bg-slate-200"
                            }`}
                          >
                            {effective && <Check size={12} />}
                            {effective ? "Enabled" : unconfigured ? "Unset" : "Disabled"}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-amber-50 text-amber-600 ring-1 ring-amber-100">
            <MapPin size={18} />
          </span>
          <div>
            <h2 className="text-base font-semibold text-slate-900">Curated City Districts</h2>
            <p className="text-xs text-slate-500">
              Select a city to view or replace its sub-area discovery districts.
            </p>
          </div>
        </div>

        <div className="mt-5 grid gap-4 md:grid-cols-[200px_1fr]">
          <div>
            <label
              htmlFor="district-country"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
            >
              Country
            </label>
            <select
              id="district-country"
              value={districtCountry}
              onChange={(e) => {
                setDistrictCountry(e.target.value);
                setSelectedCity(null);
                setDistrictRows([]);
              }}
              className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
            >
              {countries.map((cc) => (
                <option key={cc} value={cc}>
                  {COUNTRY_LABELS[cc] ?? cc} ({cc})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="district-city-search"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
            >
              Search City
            </label>
            <div className="relative mt-1.5">
              <Search
                size={15}
                className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400"
              />
              <input
                id="district-city-search"
                type="search"
                value={cityQuery}
                onChange={(e) => setCityQuery(e.target.value)}
                placeholder="Type a city name (e.g. Dubai, Riyadh, London)..."
                className="w-full rounded-xl border border-slate-200 py-2 pl-9 pr-3.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              />
            </div>
          </div>
        </div>

        <div className="mt-4">
          {loadingCities ? (
            <div className="flex items-center gap-2 py-2 text-xs text-slate-500">
              <Loader2 size={14} className="animate-spin text-blue-600" />
              Loading cities...
            </div>
          ) : cityOptions.length === 0 ? (
            <p className="text-xs text-slate-500">No cities matched your filter.</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {cityOptions.slice(0, 18).map((c) => {
                const active = selectedCity?.id === c.id;
                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => void handleSelectCity(c)}
                    className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors ${
                      active
                        ? "border-blue-600 bg-blue-600 text-white"
                        : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    {c.name}
                    {c.admin1 ? ` · ${c.admin1}` : ""}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {selectedCity && (
          <div className="mt-6 border-t border-slate-100 pt-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  Districts for {selectedCity.name} (GeoName ID: {selectedCity.id})
                </h3>
                <p className="text-xs text-slate-500">
                  Saving replaces all curated districts for this city atomically.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={addEmptyDistrict}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <Plus size={14} />
                  Add district
                </button>
                <button
                  type="button"
                  onClick={() => void handleSaveDistricts()}
                  disabled={savingDistricts || loadingDistricts}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  {savingDistricts ? (
                    <Loader2 size={14} className="animate-spin" />
                  ) : (
                    <Save size={14} />
                  )}
                  Save districts
                </button>
              </div>
            </div>

            {loadingDistricts ? (
              <div className="flex items-center gap-2 py-8 text-sm text-slate-500">
                <Loader2 size={16} className="animate-spin text-blue-600" />
                Loading city districts...
              </div>
            ) : districtRows.length === 0 ? (
              <p className="mt-4 rounded-xl border border-dashed border-slate-200 px-4 py-6 text-center text-xs text-slate-500">
                No curated districts configured for {selectedCity.name}. Click &ldquo;Add district&rdquo; to create one.
              </p>
            ) : (
              <div className="mt-4 space-y-2.5">
                {districtRows.map((row, idx) => (
                  <div
                    key={row.localId}
                    className="grid gap-2.5 rounded-xl border border-slate-200 bg-slate-50/50 p-3 sm:grid-cols-[1.6fr_0.9fr_0.9fr_0.8fr_0.7fr_auto_auto] sm:items-center"
                  >
                    <input
                      type="text"
                      value={row.name}
                      placeholder="District name"
                      aria-label={`District ${idx + 1} name`}
                      onChange={(e) =>
                        setDistrictRows((prev) =>
                          prev.map((r) =>
                            r.localId === row.localId ? { ...r, name: e.target.value } : r,
                          ),
                        )
                      }
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none"
                    />
                    <input
                      type="number"
                      step="any"
                      value={row.lat}
                      placeholder="Lat"
                      aria-label={`District ${idx + 1} latitude`}
                      onChange={(e) =>
                        setDistrictRows((prev) =>
                          prev.map((r) =>
                            r.localId === row.localId ? { ...r, lat: e.target.value } : r,
                          ),
                        )
                      }
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none"
                    />
                    <input
                      type="number"
                      step="any"
                      value={row.lng}
                      placeholder="Lng"
                      aria-label={`District ${idx + 1} longitude`}
                      onChange={(e) =>
                        setDistrictRows((prev) =>
                          prev.map((r) =>
                            r.localId === row.localId ? { ...r, lng: e.target.value } : r,
                          ),
                        )
                      }
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none"
                    />
                    <input
                      type="number"
                      step="any"
                      value={row.radius_km}
                      placeholder="Radius km"
                      aria-label={`District ${idx + 1} radius km`}
                      onChange={(e) =>
                        setDistrictRows((prev) =>
                          prev.map((r) =>
                            r.localId === row.localId
                              ? { ...r, radius_km: e.target.value }
                              : r,
                          ),
                        )
                      }
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none"
                    />
                    <input
                      type="number"
                      step={1}
                      value={row.sort_order}
                      placeholder="Order"
                      aria-label={`District ${idx + 1} sort order`}
                      onChange={(e) =>
                        setDistrictRows((prev) =>
                          prev.map((r) =>
                            r.localId === row.localId
                              ? { ...r, sort_order: e.target.value }
                              : r,
                          ),
                        )
                      }
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-blue-500 focus:outline-none"
                    />
                    <label className="inline-flex items-center gap-1.5 px-1 text-xs font-medium text-slate-700">
                      <input
                        type="checkbox"
                        checked={row.enabled}
                        onChange={(e) =>
                          setDistrictRows((prev) =>
                            prev.map((r) =>
                              r.localId === row.localId
                                ? { ...r, enabled: e.target.checked }
                                : r,
                            ),
                          )
                        }
                        className="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                      />
                      Enabled
                    </label>
                    <button
                      type="button"
                      onClick={() =>
                        setDistrictRows((prev) => prev.filter((r) => r.localId !== row.localId))
                      }
                      aria-label={`Remove district ${row.name || idx + 1}`}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-red-200 bg-white text-red-600 hover:bg-red-50"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
