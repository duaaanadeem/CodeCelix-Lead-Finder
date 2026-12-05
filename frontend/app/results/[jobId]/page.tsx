"use client";

import { useEffect, useState, useMemo, Suspense } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import AuthGuard from "@/components/auth/AuthGuard";
import LeadTable from "@/components/LeadTable";
import EvidenceDrawer from "@/components/EvidenceDrawer";
import ExportButtons from "@/components/ExportButtons";
import FilterBar from "@/components/FilterBar";
import { Lead, SearchJob } from "@/types/lead";
import { COUNTRY_LABELS, NICHE_LABELS } from "@/lib/search-data";
import { Users, Eye, CheckCircle, AlertTriangle, ArrowLeft } from "lucide-react";

function DashboardContent() {
  const params = useParams();
  const jobId = params.jobId as string;

  const [leads, setLeads] = useState<Lead[]>([]);
  const [job, setJob] = useState<SearchJob | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedLead, setSelectedLead] = useState<Lead | null>(null);

  const [searchTerm, setSearchTerm] = useState("");
  const [hotOnly, setHotOnly] = useState(false);
  const [waTypeFilter, setWaTypeFilter] = useState("ALL");
  const [chatbotFilter, setChatbotFilter] = useState("ALL");

  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 5;

  useEffect(() => {
    async function load() {
      try {
        const [leadsRes, jobRes] = await Promise.all([
          fetch(`/api/v1/search-jobs/${jobId}/leads`, { credentials: "include" }),
          fetch(`/api/v1/search-jobs/${jobId}`, { credentials: "include" }),
        ]);

        if (leadsRes.ok && jobRes.ok) {
          const data = await leadsRes.json();
          setLeads(Array.isArray(data) ? data : data.items || []);
          setJob(await jobRes.json());
        }
      } catch (error) {
        console.error("Failed to load real data", error);
      } finally {
        setLoading(false);
      }
    }
    if (jobId) load();
  }, [jobId]);

  useEffect(() => {
    if (!job) return;
    const nicheLabel = job.niche ? (NICHE_LABELS[job.niche] ?? job.niche) : "Leads";
    const countryLabel = job.country ? (COUNTRY_LABELS[job.country] ?? job.country) : "";
    const scope = countryLabel ? `${nicheLabel} · ${countryLabel}` : nicheLabel;
    document.title = `Results · ${scope} | CodeCelix Lead Finder`;
  }, [job]);

  const filteredLeads = useMemo(() => {
    let result = [...leads];
    if (searchTerm) result = result.filter(l => l.business_name.toLowerCase().includes(searchTerm.toLowerCase()));
    if (hotOnly) result = result.filter((l) => l.hot_lead);
    if (waTypeFilter !== "ALL") result = result.filter((l) => l.whatsapp.type === waTypeFilter);
    if (chatbotFilter !== "ALL") result = result.filter((l) => l.chatbot.value === chatbotFilter);
    return result;
  }, [leads, hotOnly, waTypeFilter, chatbotFilter, searchTerm]);

  const totalPages = Math.ceil(filteredLeads.length / itemsPerPage);
  const indexOfLastItem = currentPage * itemsPerPage;
  const indexOfFirstItem = indexOfLastItem - itemsPerPage;
  const currentLeads = filteredLeads.slice(indexOfFirstItem, indexOfLastItem);

  if (loading) {
    return (
      <div className="flex-1 w-full bg-slate-50 p-8 text-center text-slate-500">
        Loading…
      </div>
    );
  }

  const totalCandidates = job?.candidates_seen || 0;
  const inspected = job?.inspected_count ?? job?.inspected ?? 0;
  const progressPercent = job && job.lead_count > 0 ? Math.round((job.accepted_count / job.lead_count) * 100) : 0;

  return (
    <div className="flex-1 w-full bg-slate-50 text-slate-900">
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
        <div className="flex flex-wrap justify-between items-start gap-4 mb-6">
        <div>
          <Link
            href={`/search/${jobId}`}
            className="mb-2 inline-flex items-center gap-1.5 text-xs font-semibold text-blue-700 hover:text-blue-800"
          >
            <ArrowLeft size={13} /> Back to scan progress
          </Link>
          <h1 className="text-2xl font-bold text-gray-900">Search Results</h1>
          <p className="text-gray-500 mt-1">Found {job?.accepted_count || 0} qualified leads for your search</p>
        </div>
        <ExportButtons jobId={jobId} leads={filteredLeads} filters={{}} />
      </div>

      {/* PARTIAL SHORTFALL BANNER */}
      {job?.status === "PARTIAL" && job?.shortfall_message && (
        <div className="mb-6 p-4 bg-yellow-50 border border-yellow-200 rounded-lg flex items-start gap-3">
          <AlertTriangle className="text-yellow-600 shrink-0 mt-0.5" size={20} />
          <div>
            <h3 className="text-yellow-800 font-semibold">Partial Results</h3>
            <p className="text-yellow-700 text-sm mt-1">{job.shortfall_message}</p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex items-center gap-4">
          <div className="relative w-12 h-12 flex items-center justify-center rounded-full bg-purple-100 text-purple-700 font-bold text-sm">
             {progressPercent}%
          </div>
          <div>
            <p className="text-sm font-semibold text-gray-900">Search Progress</p>
            <p className="text-xs text-gray-500">{job?.accepted_count || 0} / {job?.lead_count || 0} leads</p>
          </div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex items-center gap-4">
          <Users className="text-blue-500 w-8 h-8 p-1 bg-blue-50 rounded-lg" />
          <div>
            <p className="text-sm text-gray-500">Total Candidates</p>
            <p className="text-lg font-bold text-gray-900">{totalCandidates.toLocaleString()}</p>
          </div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex items-center gap-4">
          <Eye className="text-orange-500 w-8 h-8 p-1 bg-orange-50 rounded-lg" />
          <div>
            <p className="text-sm text-gray-500">Inspected</p>
            <p className="text-lg font-bold text-gray-900">{inspected.toLocaleString()}</p>
          </div>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex items-center gap-4">
          <CheckCircle className="text-green-500 w-8 h-8 p-1 bg-green-50 rounded-lg" />
          <div>
            <p className="text-sm text-gray-500">Leads Accepted</p>
            <p className="text-lg font-bold text-gray-900">{job?.accepted_count || 0}</p>
          </div>
        </div>
      </div>

      <FilterBar 
  hotOnly={hotOnly} 
  setHotOnly={(val) => { setHotOnly(val); setCurrentPage(1); }}
  searchTerm={searchTerm} 
  setSearchTerm={(val) => { setSearchTerm(val); setCurrentPage(1); }}
  waTypeFilter={waTypeFilter} 
  setWaTypeFilter={(val) => { setWaTypeFilter(val); setCurrentPage(1); }}
  chatbotFilter={chatbotFilter} 
  setChatbotFilter={(val) => { setChatbotFilter(val); setCurrentPage(1); }}
  onClear={() => { 
    setSearchTerm(""); 
    setWaTypeFilter("ALL"); 
    setChatbotFilter("ALL"); 
    setHotOnly(false); 
    setCurrentPage(1);
  }}
/>

      <LeadTable leads={currentLeads} onRowClick={setSelectedLead} />

      {filteredLeads.length > 0 && (
        <div className="flex justify-between items-center mt-4 text-sm text-gray-500">
           <p>Showing {indexOfFirstItem + 1}-{Math.min(indexOfLastItem, filteredLeads.length)} of {filteredLeads.length} results</p>
           <div className="flex gap-2">
             <button onClick={() => setCurrentPage(p => Math.max(p - 1, 1))} disabled={currentPage === 1} className="px-3 py-1 border border-slate-200 rounded bg-white hover:bg-gray-50 disabled:opacity-50">Prev</button>
             {Array.from({ length: totalPages }, (_, i) => i + 1).map(page => (
                <button key={page} onClick={() => setCurrentPage(page)} className={`px-3 py-1 border rounded ${currentPage === page ? 'bg-purple-600 text-white border-purple-600' : 'bg-white border-slate-200 hover:bg-gray-50'}`}>{page}</button>
             ))}
             <button onClick={() => setCurrentPage(p => Math.min(p + 1, totalPages))} disabled={currentPage === totalPages} className="px-3 py-1 border border-slate-200 rounded bg-white hover:bg-gray-50 disabled:opacity-50">Next</button>
           </div>
        </div>
      )}

      {selectedLead && <EvidenceDrawer lead={selectedLead} onClose={() => setSelectedLead(null)} />}
      </div>
    </div>
  );
}

export default function ResultsDashboard() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-gray-500">Loading dashboard...</div>}>
      <AuthGuard>
        <DashboardContent />
      </AuthGuard>
    </Suspense>
  );
}