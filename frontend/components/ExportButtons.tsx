"use client";

import { useState } from "react";
import * as XLSX from "xlsx";
import { Lead } from "@/types/lead";

interface Props {
  jobId: string;
  leads: Lead[];
  filters?: Record<string, string>;
}

export default function ExportButtons({ jobId, leads, filters = {} }: Props) {
  const [busy, setBusy] = useState<"csv" | "xlsx" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const query = new URLSearchParams(filters).toString();

  const handleExport = async (format: "csv" | "xlsx") => {
    setBusy(format);
    setError(null);
    try {
      const res = await fetch(`/api/v1/search-jobs/${jobId}/export?format=${format}${query ? `&${query}` : ""}`, { method: "GET", credentials: "include" });
      if (!res.ok) throw new Error(`Export failed (${res.status})`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `leads-job-${jobId}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      console.warn("Backend export failed, falling back to client-side:", e);
      const rows = leads.map((l) => ({
        "Business Name": l.business_name, Niche: l.niche, Country: l.country, City: l.city,
        "Has Website": l.website.has_website ? "Yes" : "No", "Website URL": l.website.url || "",
        "WhatsApp Number": l.whatsapp.number, "WhatsApp Status": l.whatsapp.status, "WhatsApp Type": l.whatsapp.type,
        "Chatbot Status": l.chatbot.value, "Chatbot Vendor": l.chatbot.vendor || "",
        "Hot Lead": l.hot_lead ? "Yes" : "No", Confidence: l.confidence, "Evidence URL": l.evidence_url, "Checked At": l.checked_at,
      }));
      const ws = XLSX.utils.json_to_sheet(rows);
      const wb = XLSX.utils.book_new();
      XLSX.utils.book_append_sheet(wb, ws, "Leads");
      XLSX.writeFile(wb, `leads-job-${jobId}.${format}`, { bookType: format === "csv" ? "csv" : "xlsx" });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex items-center gap-2">
      <button onClick={() => handleExport("csv")} disabled={!!busy} className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700 text-sm font-medium disabled:opacity-50">
        {busy === "csv" ? "Exporting…" : "Export CSV"}
      </button>
      <button onClick={() => handleExport("xlsx")} disabled={!!busy} className="bg-green-600 text-white px-4 py-2 rounded hover:bg-green-700 text-sm font-medium disabled:opacity-50">
        {busy === "xlsx" ? "Exporting…" : "Export XLSX"}
      </button>
      {error && <span className="text-red-600 text-sm">{error}</span>}
    </div>
  );
}