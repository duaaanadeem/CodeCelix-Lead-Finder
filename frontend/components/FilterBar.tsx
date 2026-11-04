"use client";

interface Props {
  hotOnly: boolean;
  setHotOnly: (v: boolean) => void;
  waTypeFilter: string;
  setWaTypeFilter: (v: string) => void;
  chatbotFilter: string;
  setChatbotFilter: (v: string) => void;
}

export default function FilterBar({ hotOnly, setHotOnly, waTypeFilter, setWaTypeFilter, chatbotFilter, setChatbotFilter }: Props) {
  return (
    <div className="flex flex-wrap items-center gap-6 mb-6 p-4 bg-gray-50 rounded-lg border border-gray-200">
      <label className="flex items-center gap-2 text-sm font-medium text-gray-700">
        <input type="checkbox" checked={hotOnly} onChange={(e) => setHotOnly(e.target.checked)} className="w-4 h-4" />
        Hot Leads Only
      </label>

      <div className="flex items-center gap-2">
        <label className="text-sm font-medium text-gray-700">WhatsApp Type:</label>
        <select value={waTypeFilter} onChange={(e) => setWaTypeFilter(e.target.value)} className="border border-gray-300 rounded px-2 py-1 text-sm">
          <option value="ALL">All</option>
          <option value="MANUAL">Manual</option>
          <option value="AUTOMATED">Automated</option>
          <option value="UNKNOWN">Unknown</option>
        </select>
      </div>

      <div className="flex items-center gap-2">
        <label className="text-sm font-medium text-gray-700">Chatbot:</label>
        <select value={chatbotFilter} onChange={(e) => setChatbotFilter(e.target.value)} className="border border-gray-300 rounded px-2 py-1 text-sm">
          <option value="ALL">All</option>
          <option value="YES">Yes</option>
          <option value="NO">No</option>
          <option value="UNKNOWN">Unknown</option>
        </select>
      </div>
    </div>
  );
}