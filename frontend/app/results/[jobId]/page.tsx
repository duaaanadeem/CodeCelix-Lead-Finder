"use client";

import { useEffect, useState, useMemo, Suspense } from "react"; // Added Suspense here
import { useParams } from "next/navigation";
import LeadTable from "@/components/LeadTable";
import EvidenceDrawer from "@/components/EvidenceDrawer";
import ExportButtons from "@/components/ExportButtons";
import { Lead, SearchJob } from "@/types/lead";
import { Search, Filter, Users, Eye, CheckCircle } from "lucide-react";

// 1. We move the actual dashboard logic into an inner component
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
          // 2. Changed data.leads to data.items
          setLeads(Array.isArray(data) ? data : data.items || []);
          setJob(await jobRes.json());
        } else {
          console.error("API returned an error");
        }
      } catch (error) {
        console.error("Failed to load real data", error);
      } finally {
        setLoading(false);
      }
    }
    if (jobId) load();
  }, [jobId]);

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

  useEffect(() => {
    setCurrentPage(1);
  }, [searchTerm, hotOnly, waTypeFilter, chatbotFilter]);

  if (loading) return <div className="p-8 text-center text-gray-500">Loading…</div>;

  const totalCandidates = job?.candidates_seen || 0;
  const inspected = job?.inspected || 0;
  const progressPercent = job && job.lead_count > 0 ? Math.round((job.accepted_count / job.lead_count) * 100) : 0;

  return (
    <div className="p-8 max-w-7xl mx-auto bg-gray-50 min-h-screen">
      <div className="flex justify-between items-start mb-6">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Search Results</h1>
          <p className="text-gray-500 mt-1">Found {job?.accepted_count || 0} qualified leads for your search</p>
        </div>
        <ExportButtons jobId={jobId} leads={filteredLeads} filters={{}} />
      </div>

      <div className="grid grid-cols-4 gap-4 mb-6">
        <div className="bg-white p-4 rounded-xl border shadow-sm flex items-center gap-4">
          <div className="relative w-12 h-12 flex items-center justify-center rounded-full bg-purple-100 text-purple-700 font-bold text-sm">
             {progressPercent}%
          </div>
          <div>
            <p className="text-sm font-semibold text-gray-900">Search Progress</p>
            <p className="text-xs text-gray-500">{job?.accepted_count || 0} / {job?.lead_count || 0} leads collected</p>
          </div>
        </div>
        <div className="bg-white p-4 rounded-xl border shadow-sm flex items-center gap-4">
          <Users className="text-blue-500 w-8 h-8 p-1 bg-blue-50 rounded-lg" />
          <div>
            <p className="text-sm text-gray-500">Total Candidates</p>
            <p className="text-lg font-bold text-gray-900">{totalCandidates.toLocaleString()}</p>
          </div>
        </div>
        <div className="bg-white p-4 rounded-xl border shadow-sm flex items-center gap-4">
          <Eye className="text-orange-500 w-8 h-8 p-1 bg-orange-50 rounded-lg" />
          <div>
            <p className="text-sm text-gray-500">Inspected</p>
            <p className="text-lg font-bold text-gray-900">{inspected.toLocaleString()}</p>
          </div>
        </div>
        <div className="bg-white p-4 rounded-xl border shadow-sm flex items-center gap-4">
          <CheckCircle className="text-green-500 w-8 h-8 p-1 bg-green-50 rounded-lg" />
          <div>
            <p className="text-sm text-gray-500">Leads Accepted</p>
            <p className="text-lg font-bold text-gray-900">{job?.accepted_count || 0}</p>
          </div>
        </div>
      </div>

      <div className="bg-white p-3 rounded-xl border shadow-sm flex items-center gap-4 mb-6">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-2.5 text-gray-400 w-4 h-4" />
          <input 
            type="text" 
            placeholder="Search businesses..." 
            className="w-full pl-9 pr-4 py-2 border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
          />
        </div>
        
        <select value={waTypeFilter} onChange={(e) => setWaTypeFilter(e.target.value)} className="border rounded-lg px-3 py-2 text-sm text-gray-700 bg-white">
          <option value="ALL">All WhatsApp Types</option>
          <option value="MANUAL">Manual</option>
          <option value="AUTOMATED">Automated</option>
        </select>

        <select value={chatbotFilter} onChange={(e) => setChatbotFilter(e.target.value)} className="border rounded-lg px-3 py-2 text-sm text-gray-700 bg-white">
          <option value="ALL">All Chatbot Status</option>
          <option value="YES">Chatbot: Yes</option>
          <option value="NO">Chatbot: No</option>
        </select>

        <button onClick={() => { setSearchTerm(""); setWaTypeFilter("ALL"); setChatbotFilter("ALL"); }} className="flex items-center gap-1 text-sm text-gray-600 border px-3 py-2 rounded-lg hover:bg-gray-50">
          <Filter size={14} /> Clear Filters
        </button>
      </div>

      <LeadTable leads={currentLeads} onRowClick={setSelectedLead} />

      {filteredLeads.length > 0 && (
        <div className="flex justify-between items-center mt-4 text-sm text-gray-500">
           <p>Showing {indexOfFirstItem + 1}-{Math.min(indexOfLastItem, filteredLeads.length)} of {filteredLeads.length} results</p>
           <div className="flex gap-2">
             <button 
               onClick={() => setCurrentPage(p => Math.max(p - 1, 1))} 
               disabled={currentPage === 1}
               className="px-3 py-1 border rounded bg-white hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
             >
               Prev
             </button>
             
             {Array.from({ length: totalPages }, (_, i) => i + 1).map(page => (
                <button
                  key={page}
                  onClick={() => setCurrentPage(page)}
                  className={`px-3 py-1 border rounded ${currentPage === page ? 'bg-purple-600 text-white border-purple-600' : 'bg-white hover:bg-gray-50'}`}
                >
                  {page}
                </button>
             ))}

             <button 
               onClick={() => setCurrentPage(p => Math.min(p + 1, totalPages))} 
               disabled={currentPage === totalPages}
               className="px-3 py-1 border rounded bg-white hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
             >
               Next
             </button>
           </div>
        </div>
      )}

      {selectedLead && <EvidenceDrawer lead={selectedLead} onClose={() => setSelectedLead(null)} />}
    </div>
  );
}

// 2. We wrap the main export in Suspense!
export default function ResultsDashboard() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-gray-500">Loading dashboard...</div>}>
      <DashboardContent />
    </Suspense>
  );
}