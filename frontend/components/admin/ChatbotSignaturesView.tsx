"use client";

import { useMemo, useState } from "react";
import type { FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  Info,
  Loader2,
  Plus,
  Search,
} from "lucide-react";
import { upsertChatbotSignature } from "@/lib/api/admin";
import { getApiErrorMessage } from "@/lib/api/auth";
import { SEEDED_CHATBOT_VENDORS } from "@/types/admin";
import type { ChatbotMatchType } from "@/types/admin";

const MATCH_TYPE_OPTIONS: {
  value: ChatbotMatchType;
  label: string;
  placeholder: string;
}[] = [
  { value: "SCRIPT_SRC", label: "SCRIPT_SRC (script URL substring)", placeholder: "e.g. widget.intercom.io" },
  { value: "JS_GLOBAL", label: "JS_GLOBAL (window global symbol)", placeholder: "e.g. window.Intercom" },
  { value: "DOM_ID", label: "DOM_ID (HTML element id)", placeholder: "e.g. crisp-chatbox" },
  { value: "DOM_CLASS", label: "DOM_CLASS (CSS class substring)", placeholder: "e.g. tidio-widget" },
  { value: "NETWORK_HOST", label: "NETWORK_HOST (network domain)", placeholder: "e.g. api-iam.intercom.io" },
  { value: "TEXT_PATTERN", label: "TEXT_PATTERN (HTML/body text)", placeholder: "e.g. Powered by Landbot" },
];

interface RecentSignatureEntry {
  vendorId: number;
  vendorName: string;
  matchType: ChatbotMatchType;
  pattern: string;
  savedAt: string;
}

export default function ChatbotSignaturesView() {
  const [useCustomVendorId, setUseCustomVendorId] = useState(false);
  const [vendorIdInput, setVendorIdInput] = useState("1");
  const [matchType, setMatchType] = useState<ChatbotMatchType>("SCRIPT_SRC");
  const [pattern, setPattern] = useState("");
  const [vendorFilter, setVendorFilter] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [recentEntries, setRecentEntries] = useState<RecentSignatureEntry[]>([]);

  const selectedMeta = useMemo(
    () => MATCH_TYPE_OPTIONS.find((m) => m.value === matchType) ?? MATCH_TYPE_OPTIONS[0],
    [matchType],
  );

  const filteredVendors = useMemo(() => {
    const q = vendorFilter.trim().toLowerCase();
    if (!q) return SEEDED_CHATBOT_VENDORS;
    return SEEDED_CHATBOT_VENDORS.filter(
      (v) =>
        v.name.toLowerCase().includes(q) ||
        v.category.toLowerCase().includes(q) ||
        String(v.id) === q,
    );
  }, [vendorFilter]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);

    const parsedVendorId = Number.parseInt(vendorIdInput.trim(), 10);
    if (!Number.isInteger(parsedVendorId) || parsedVendorId <= 0) {
      setError("Vendor ID must be a positive integer.");
      return;
    }

    const cleanPattern = pattern.trim();
    if (!cleanPattern) {
      setError("Signature pattern is required.");
      return;
    }

    setSubmitting(true);
    try {
      await upsertChatbotSignature({
        vendor_id: parsedVendorId,
        match_type: matchType,
        pattern: cleanPattern,
      });

      const knownVendor = SEEDED_CHATBOT_VENDORS.find((v) => v.id === parsedVendorId);
      const vendorLabel = knownVendor ? `${knownVendor.name} (#${parsedVendorId})` : `Vendor #${parsedVendorId}`;

      setSuccessMsg(
        `Upserted ${matchType} signature '${cleanPattern}' for ${vendorLabel} and invalidated inspector signature cache.`,
      );
      setRecentEntries((prev) => [
        {
          vendorId: parsedVendorId,
          vendorName: knownVendor?.name ?? `Vendor #${parsedVendorId}`,
          matchType,
          pattern: cleanPattern,
          savedAt: new Date().toLocaleTimeString(),
        },
        ...prev,
      ]);
      setPattern("");
    } catch (err) {
      setError(getApiErrorMessage(err, "Could not upsert chatbot signature."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3 rounded-2xl border border-blue-200 bg-blue-50/70 px-4 py-3 text-xs text-blue-900">
        <Info size={16} className="mt-0.5 shrink-0 text-blue-600" />
        <p>
          Submitting a signature inserts or re-enables <code className="font-mono">(vendor_id, match_type, pattern)</code> in{" "}
          <code className="font-mono">chatbot_signatures</code> and invalidates the inspection detector cache immediately.
        </p>
      </div>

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
              <Cpu size={18} />
            </span>
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Add or Enable Detection Signature
              </h2>
              <p className="text-xs text-slate-500">
                Target endpoint: <code className="font-mono">PUT /v1/admin/chatbot-signatures</code>
              </p>
            </div>
          </div>

          <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-600">
            <input
              type="checkbox"
              checked={useCustomVendorId}
              onChange={(e) => setUseCustomVendorId(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
            />
            Enter custom Vendor ID
          </label>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 grid gap-4 md:grid-cols-[1.2fr_1.1fr_1.4fr_auto] md:items-end">
          <div>
            <label
              htmlFor="sig-vendor-id"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
            >
              Vendor
            </label>
            {useCustomVendorId ? (
              <input
                id="sig-vendor-id"
                type="number"
                min={1}
                required
                value={vendorIdInput}
                onChange={(e) => setVendorIdInput(e.target.value)}
                placeholder="Positive integer ID"
                className="mt-1.5 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              />
            ) : (
              <select
                id="sig-vendor-id"
                value={vendorIdInput}
                onChange={(e) => setVendorIdInput(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              >
                {SEEDED_CHATBOT_VENDORS.map((v) => (
                  <option key={v.id} value={String(v.id)}>
                    #{v.id} · {v.name} ({v.category})
                  </option>
                ))}
              </select>
            )}
          </div>

          <div>
            <label
              htmlFor="sig-match-type"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
            >
              Match Type
            </label>
            <select
              id="sig-match-type"
              value={matchType}
              onChange={(e) => setMatchType(e.target.value as ChatbotMatchType)}
              className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
            >
              {MATCH_TYPE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="sig-pattern"
              className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
            >
              Pattern
            </label>
            <input
              id="sig-pattern"
              type="text"
              required
              value={pattern}
              onChange={(e) => setPattern(e.target.value)}
              placeholder={selectedMeta.placeholder}
              className="mt-1.5 w-full rounded-xl border border-slate-200 px-3.5 py-2 font-mono text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-blue-700 disabled:opacity-60"
          >
            {submitting ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />}
            Save Signature
          </button>
        </form>
      </section>

      {recentEntries.length > 0 && (
        <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Saved in This Session ({recentEntries.length})
          </h2>
          <div className="mt-3 divide-y divide-slate-100">
            {recentEntries.map((item, idx) => (
              <div key={`${item.vendorId}-${item.pattern}-${idx}`} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-slate-900">
                    {item.vendorName} (#{item.vendorId})
                  </span>
                  <span className="rounded-md bg-blue-50 px-2 py-0.5 font-mono text-xs font-semibold text-blue-700">
                    {item.matchType}
                  </span>
                  <code className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-800">
                    {item.pattern}
                  </code>
                </div>
                <span className="text-xs text-slate-400">{item.savedAt}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-6 py-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Seeded Chatbot &amp; Automation Vendors ({SEEDED_CHATBOT_VENDORS.length})
            </h2>
            <p className="text-xs text-slate-500">
              Click any vendor to select its ID in the signature form above.
            </p>
          </div>
          <div className="relative min-w-[220px]">
            <Search
              size={14}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />
            <input
              type="search"
              value={vendorFilter}
              onChange={(e) => setVendorFilter(e.target.value)}
              placeholder="Filter vendors..."
              aria-label="Filter seeded vendors"
              className="w-full rounded-xl border border-slate-200 py-1.5 pl-8 pr-3 text-xs text-slate-900 focus:border-blue-500 focus:outline-none"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50/70 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-6 py-3">ID</th>
                <th className="px-4 py-3">Vendor</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Detects</th>
                <th className="px-6 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filteredVendors.map((v) => (
                <tr key={v.id} className="hover:bg-slate-50/60">
                  <td className="px-6 py-2.5 font-mono text-xs text-slate-500">#{v.id}</td>
                  <td className="px-4 py-2.5 font-medium text-slate-900">{v.name}</td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                        v.category === "AI_BOT"
                          ? "bg-blue-50 text-blue-700 ring-1 ring-blue-200"
                          : v.category === "WHATSAPP_AUTOMATION"
                            ? "bg-amber-50 text-amber-700 ring-1 ring-amber-200"
                            : "bg-slate-100 text-slate-700 ring-1 ring-slate-200"
                      }`}
                    >
                      {v.category}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-xs text-slate-600">
                    {[
                      v.websiteChatbot ? "Website widget" : null,
                      v.whatsappAutomation ? "WhatsApp automation" : null,
                    ]
                      .filter(Boolean)
                      .join(" + ")}
                  </td>
                  <td className="px-6 py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() => {
                        setUseCustomVendorId(false);
                        setVendorIdInput(String(v.id));
                      }}
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      Select
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
