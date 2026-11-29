"use client";

import { useState, useMemo } from "react";
import { Check, X, ExternalLink, Eye } from "lucide-react";
import { Lead } from "@/types/lead";

interface Props {
  leads: Lead[];
  onRowClick: (lead: Lead) => void;
}

function getNestedValue(obj: Record<string, unknown>, path: string): string | number | boolean | undefined {
  return path.split(".").reduce((acc: unknown, key) => {
    if (acc && typeof acc === "object") {
      return (acc as Record<string, unknown>)[key];
    }
    return undefined;
  }, obj) as string | number | boolean | undefined;
}

export default function LeadTable({ leads, onRowClick }: Props) {
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  const sortedLeads = useMemo(() => {
  if (!sortKey) return leads;
  return [...leads].sort((a, b) => {
    const av = getNestedValue(a as unknown as Record<string, unknown>, sortKey);
    const bv = getNestedValue(b as unknown as Record<string, unknown>, sortKey);
    if (av === bv) return 0;
    if (av == null) return 1;
    if (bv == null) return -1;
    const result = av > bv ? 1 : -1;
    return sortDir === "asc" ? result : -result;
  });
}, [leads, sortKey, sortDir]);

  const handleSort = (key: string) => {
    if (sortKey === key) setSortDir(sortDir === "asc" ? "desc" : "asc");
    else { setSortKey(key); setSortDir("asc"); }
  };

  if (leads.length === 0) return <div className="text-center py-12 text-gray-500 border rounded-lg bg-white">No leads found. Waiting for backend data...</div>;

  return (
    <div className="overflow-hidden border border-gray-200 rounded-xl bg-white shadow-sm">
      <table className="min-w-full text-sm">
        <thead className="bg-gray-50 border-b border-gray-200 text-gray-600 font-medium">
          <tr>
            <th className="px-4 py-3 text-left cursor-pointer hover:bg-gray-100" onClick={() => handleSort("business_name")}>Business Name</th>
            <th className="px-4 py-3 text-left cursor-pointer hover:bg-gray-100" onClick={() => handleSort("city")}>Location</th>
            <th className="px-4 py-3 text-left">Website</th>
            <th className="px-4 py-3 text-left">WhatsApp</th>
            <th className="px-4 py-3 text-left">WA Type</th>
            <th className="px-4 py-3 text-left">Chatbot</th>
            <th className="px-4 py-3 text-right">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100">
          {sortedLeads.map((lead) => (
            <tr key={lead.id} className="hover:bg-blue-50/50 transition-colors">
              <td className="px-4 py-3">
                <div className="font-semibold text-gray-900">{lead.business_name}</div>
                <div className="text-xs text-gray-500">{lead.niche.replace("_", " ")}</div>
              </td>
              <td className="px-4 py-3 text-gray-600">{lead.city}, {lead.country}</td>
              <td className="px-4 py-3">
                {lead.website.has_website ? (
                  <a href={lead.website.url || "#"} target="_blank" className="text-blue-600 hover:underline flex items-center gap-1">
                    {new URL(lead.website.url || "https://example.com").hostname} <ExternalLink size={12} />
                  </a>
                ) : (
                  <span className="text-gray-400 text-xs italic">No website</span>
                )}
              </td>
              <td className="px-4 py-3">
                <div className="font-medium text-gray-900">{lead.whatsapp.number}</div>
                <div className={`flex items-center gap-1 text-xs font-medium mt-1 ${lead.whatsapp.status === "CONFIRMED" ? "text-green-700" : "text-yellow-600"}`}>
                  <Check size={12} className={`${lead.whatsapp.status === "CONFIRMED" ? "bg-green-100" : "bg-yellow-100"} rounded-full p-0.5`} /> 
                  {lead.whatsapp.status}
                </div>
              </td>
              <td className="px-4 py-3">
                <span className={`px-2 py-1 rounded-md text-xs font-medium ${lead.whatsapp.type === "MANUAL" ? "bg-purple-100 text-purple-700" : "bg-blue-100 text-blue-700"}`}>
                  {lead.whatsapp.type}
                </span>
              </td>
              <td className="px-4 py-3">
                <div className={`flex items-center gap-1 font-medium ${lead.chatbot.value === "NO" ? "text-red-600" : "text-green-600"}`}>
                  {lead.chatbot.value === "NO" ? <X size={14} /> : <Check size={14} />} {lead.chatbot.value}
                </div>
              </td>
              <td className="px-4 py-3 text-right">
                <button onClick={() => onRowClick(lead)} className="inline-flex items-center gap-1 text-blue-600 border border-blue-200 hover:bg-blue-50 px-2 py-1 rounded-md text-xs font-medium transition-colors">
                  <Eye size={14} /> View
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}