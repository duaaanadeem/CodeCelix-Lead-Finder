"use client";

interface Props {
  hotOnly: boolean;
  setHotOnly: (v: boolean) => void;
  searchTerm: string;
  setSearchTerm: (v: string) => void;
  waTypeFilter: string;
  setWaTypeFilter: (v: string) => void;
  chatbotFilter: string;
  setChatbotFilter: (v: string) => void;
  onClear: () => void;
}

export default function FilterBar({
  hotOnly, setHotOnly, searchTerm, setSearchTerm,
  waTypeFilter, setWaTypeFilter, chatbotFilter, setChatbotFilter, onClear
}: Props) {
  return (
    <div className="bg-white p-3 rounded-xl border border-slate-200 shadow-sm flex flex-wrap items-center gap-4 mb-6">
      <div className="relative flex-1 min-w-[200px]">
        <input 
          type="text" 
          placeholder="Search businesses..." 
          className="w-full pl-3 pr-4 py-2 border border-slate-200 rounded-lg bg-white text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
        />
      </div>

      <label className="flex items-center gap-2 text-sm font-medium text-gray-700 cursor-pointer">
        <input 
          type="checkbox" 
          checked={hotOnly} 
          onChange={(e) => setHotOnly(e.target.checked)} 
          className="w-4 h-4 text-blue-600 rounded" 
        />
        Hot Leads Only
      </label>
      
      <select value={waTypeFilter} onChange={(e) => setWaTypeFilter(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm text-gray-700 bg-white">
        <option value="ALL">All WhatsApp Types</option>
        <option value="MANUAL">Manual</option>
        <option value="AUTOMATED">Automated</option>
      </select>

      <select value={chatbotFilter} onChange={(e) => setChatbotFilter(e.target.value)} className="border border-slate-200 rounded-lg px-3 py-2 text-sm text-gray-700 bg-white">
        <option value="ALL">All Chatbot Status</option>
        <option value="YES">Chatbot: Yes</option>
        <option value="NO">Chatbot: No</option>
      </select>

      <button onClick={onClear} className="text-sm text-gray-600 border border-slate-200 px-3 py-2 rounded-lg hover:bg-gray-50">
        Clear Filters
      </button>
    </div>
  );
}