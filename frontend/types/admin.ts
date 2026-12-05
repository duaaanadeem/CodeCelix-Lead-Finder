export interface ProviderCostRow {
  provider: string;
  total_units: number;
  total_cost_usd: number | string;
  operations: number;
}

export interface DailyCostRow {
  usage_date: string;
  cost_usd: number | string;
  units: number;
}

export interface AdminCostsResponse {
  total_cost_usd: number | string;
  total_units: number;
  total_operations: number;
  providers: ProviderCostRow[];
  daily_costs: DailyCostRow[];
}

export interface AdminUser {
  id: string;
  email: string;
  full_name: string | null;
  role: "admin" | "user";
  is_active: boolean;
  email_verified?: boolean;
  daily_lead_cap: number | null;
  created_at: string;
}

export type AppLimitsMap = Record<string, string>;

export interface CountryNicheItem {
  country: string;
  niche: string;
  enabled: boolean;
}

export interface CityDistrictInput {
  name: string;
  lat: number | null;
  lng: number | null;
  radius_km: number | null;
  sort_order: number;
  enabled: boolean;
}

export interface CityDistrict extends CityDistrictInput {
  id: number;
  city_geoname_id: number;
}

export type ChatbotMatchType =
  | "SCRIPT_SRC"
  | "JS_GLOBAL"
  | "DOM_ID"
  | "DOM_CLASS"
  | "NETWORK_HOST"
  | "TEXT_PATTERN";

export interface ChatbotSignatureRequest {
  vendor_id: number;
  match_type: ChatbotMatchType;
  pattern: string;
}

export interface SeededChatbotVendor {
  id: number;
  name: string;
  category: "LIVE_CHAT" | "AI_BOT" | "WHATSAPP_AUTOMATION";
  websiteChatbot: boolean;
  whatsappAutomation: boolean;
}

export const SEEDED_CHATBOT_VENDORS: SeededChatbotVendor[] = [
  { id: 1, name: "Intercom", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 2, name: "Drift", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 3, name: "Crisp", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 4, name: "Tawk.to", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 5, name: "Tidio", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 6, name: "LiveChat", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 7, name: "Zendesk", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 8, name: "Freshchat", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 9, name: "HubSpot Conversations", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 10, name: "Olark", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 11, name: "Zoho SalesIQ", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 12, name: "JivoChat", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 13, name: "Smartsupp", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 14, name: "Userlike", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 15, name: "LiveAgent", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 16, name: "Podium", category: "LIVE_CHAT", websiteChatbot: true, whatsappAutomation: false },
  { id: 17, name: "Chatbase", category: "AI_BOT", websiteChatbot: true, whatsappAutomation: false },
  { id: 18, name: "Voiceflow", category: "AI_BOT", websiteChatbot: true, whatsappAutomation: false },
  { id: 19, name: "Dialogflow Messenger", category: "AI_BOT", websiteChatbot: true, whatsappAutomation: false },
  { id: 20, name: "Ada", category: "AI_BOT", websiteChatbot: true, whatsappAutomation: false },
  { id: 21, name: "Botpress", category: "AI_BOT", websiteChatbot: true, whatsappAutomation: true },
  { id: 22, name: "Landbot", category: "AI_BOT", websiteChatbot: true, whatsappAutomation: true },
  { id: 23, name: "Kommunicate", category: "AI_BOT", websiteChatbot: true, whatsappAutomation: true },
  { id: 24, name: "WATI", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 25, name: "Respond.io", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 26, name: "Interakt", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 27, name: "AiSensy", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 28, name: "Gupshup", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 29, name: "Twilio", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 30, name: "360dialog", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 31, name: "ManyChat", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 32, name: "Chatfuel", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 33, name: "SleekFlow", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 34, name: "Zoko", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
  { id: 35, name: "Trengo", category: "WHATSAPP_AUTOMATION", websiteChatbot: false, whatsappAutomation: true },
];
