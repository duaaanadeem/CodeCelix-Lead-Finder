export type WaStatus = "CONFIRMED" | "PROBABLE";
export type WaType = "MANUAL" | "AUTOMATED" | "UNKNOWN";
export type ChatbotValue = "YES" | "NO" | "UNKNOWN";
export type ChatbotKind = "AI_BOT" | "LIVE_CHAT" | "UNKNOWN_WIDGET";
export type FeedbackType = "CORRECT" | "WRONG_WHATSAPP" | "WRONG_CHATBOT" | "NOT_RELEVANT";

export interface Lead {
  id: string;
  business_name: string;
  niche: string;
  country: string;
  city: string;
  website: { url: string | null; has_website: boolean; };
  whatsapp: {
    number: string;
    status: WaStatus;
    type: WaType;
    type_confidence?: number | null;
    source_url: string;
  };
  chatbot: { value: ChatbotValue; vendor: string | null; kind?: ChatbotKind | null; };
  hot_lead: boolean;
  phone?: string | null;
  email?: string | null;
  address?: string | null;
  maps_url?: string | null;
  confidence: number;
  evidence_url: string;
  checked_at: string;
  exported_at?: string | null;
  feedback?: FeedbackType | null;
}

export type JobStatus = "QUEUED" | "RUNNING" | "COMPLETED" | "PARTIAL" | "FAILED" | "CANCELLED";

export interface SearchJob {
  id: string;
  country?: string | null;
  niche?: string | null;
  status: JobStatus;
  lead_count: number;
  accepted_count: number;
  candidates_seen?: number;
  inspected_count?: number;
  inspected?: number; // <-- Added this line to fix the error
  shortfall?: Record<string, number> | null;
  shortfall_message?: string | null;
  error_message?: string | null;
}