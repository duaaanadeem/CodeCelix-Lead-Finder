"use client";

/* eslint-disable @next/next/no-img-element */
import { Lead } from "@/types/lead";
import FeedbackButtons from "./FeedbackButtons";
import { X, Globe, CheckCircle2, XCircle, ExternalLink, MapPin, Phone, Mail } from "lucide-react";

interface Props {
  lead: Lead;
  onClose: () => void;
}

export default function EvidenceDrawer({ lead, onClose }: Props) {
  return (
    <div className="fixed inset-0 bg-black/40 flex justify-end z-50 backdrop-blur-sm" onClick={onClose}>
      <div className="w-full max-w-md bg-white text-slate-900 h-full shadow-2xl flex flex-col" onClick={(e) => e.stopPropagation()}>
        
        {/* Header */}
        <div className="flex justify-between items-center p-5 border-b border-slate-200">
          <h2 className="text-lg font-bold text-gray-900">Lead Details</h2>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-700 transition-colors"><X size={20} /></button>
        </div>

        {/* Scrollable Content */}
        <div className="p-5 overflow-y-auto space-y-6 flex-1">
          <div>
            <h3 className="text-xl font-bold text-blue-700 mb-1">{lead.business_name}</h3>
            <p className="text-sm text-gray-500 capitalize">{lead.niche.replace("_", " ").toLowerCase()}</p>
          </div>

          <div className="space-y-3 bg-slate-50 p-4 rounded-lg border border-slate-200">
            <div className="flex items-center gap-2 text-sm">
              <Globe size={16} className="text-slate-500 shrink-0" />
              {lead.website.has_website ? (
                <a href={lead.website.url!} target="_blank" className="text-blue-600 hover:underline truncate">{lead.website.url}</a>
              ) : <span className="text-slate-500">No website</span>}
            </div>
            
            {lead.phone && (
              <div className="flex items-center gap-2 text-sm">
                <Phone size={16} className="text-slate-500 shrink-0" />
                <span className="text-slate-700">{lead.phone}</span>
              </div>
            )}

            {lead.email && (
              <div className="flex items-center gap-2 text-sm">
                <Mail size={16} className="text-slate-500 shrink-0" />
                <span className="text-slate-700">{lead.email}</span>
              </div>
            )}

            {lead.address && (
              <div className="flex items-center gap-2 text-sm">
                <MapPin size={16} className="text-slate-500 shrink-0" />
                <span className="text-slate-700">{lead.address}</span>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 text-sm border-t border-slate-200 pt-3 mt-3">
              <div className="flex items-center gap-2">
                <CheckCircle2 size={16} className="text-emerald-600 shrink-0" />
                <span className="font-semibold text-slate-900">WhatsApp:</span>
                <span className="font-semibold text-slate-900">{lead.whatsapp.number || "None"}</span>
              </div>
              {lead.whatsapp.status && (
                <span className="inline-flex items-center rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-700">
                  {lead.whatsapp.status}{lead.whatsapp.type ? ` · ${lead.whatsapp.type}` : ""}
                </span>
              )}
            </div>
            <div className="flex items-center justify-between gap-2 text-sm">
              <div className="flex items-center gap-2">
                <XCircle size={16} className={lead.chatbot.value === "NO" ? "text-emerald-600 shrink-0" : "text-red-500 shrink-0"} />
                <span className="font-semibold text-slate-900">Chatbot:</span>
              </div>
              <span
                className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold ${
                  lead.chatbot.value === "NO"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                    : lead.chatbot.value === "YES"
                      ? "border-amber-200 bg-amber-50 text-amber-800"
                      : "border-slate-200 bg-slate-100 text-slate-700"
                }`}
              >
                {lead.chatbot.value}
              </span>
            </div>
          </div>

          <div>
            <h4 className="text-sm font-semibold text-gray-700 mb-2">Website Screenshot</h4>
            <div className="border border-slate-200 rounded-lg overflow-hidden bg-gray-100 relative group cursor-pointer">
              {lead.evidence_url ? (
                <img src={lead.evidence_url} alt="Screenshot" className="w-full h-40 object-cover opacity-90 group-hover:opacity-100 transition-opacity" />
              ) : (
                <div className="w-full h-40 flex items-center justify-center text-gray-400 text-sm">No screenshot available</div>
              )}
              <div className="absolute inset-0 bg-black/20 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity">
                <span className="bg-white text-gray-800 px-3 py-1 rounded text-sm font-medium shadow-sm">Click to expand</span>
              </div>
            </div>
          </div>

          <div className="bg-blue-50 p-4 rounded-lg border border-blue-100">
            <h4 className="text-sm font-semibold text-blue-900 mb-2">Evidence</h4>
            <p className="text-sm text-gray-700 mb-2">WhatsApp number found in:</p>
            <a href={lead.whatsapp.source_url} target="_blank" className="inline-flex items-center gap-1 text-xs bg-blue-100 text-blue-700 px-2 py-1 rounded hover:bg-blue-200 transition-colors">
              Source URL <ExternalLink size={12} />
            </a>
            {lead.maps_url && (
              <a href={lead.maps_url} target="_blank" className="ml-2 inline-flex items-center gap-1 text-xs bg-gray-100 text-gray-700 px-2 py-1 rounded hover:bg-gray-200 transition-colors">
                Google Maps <ExternalLink size={12} />
              </a>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="p-5 border-t border-slate-200 bg-gray-50">
          <FeedbackButtons leadId={lead.id} initialFeedback={lead.feedback ?? null} />
        </div>
      </div>
    </div>
  );
}