import { api } from "@/lib/api/client";
import type {
  AdminCostsResponse,
  AdminUser,
  AppLimitsMap,
  ChatbotSignatureRequest,
  CityDistrict,
  CityDistrictInput,
  CountryNicheItem,
} from "@/types/admin";

export async function getAdminCosts(params?: {
  start_date?: string;
  end_date?: string;
}): Promise<AdminCostsResponse> {
  const { data } = await api.get<AdminCostsResponse>("/admin/costs", { params });
  return data;
}

export async function getAdminUsers(params?: {
  limit?: number;
  offset?: number;
}): Promise<AdminUser[]> {
  const { data } = await api.get<AdminUser[]>("/admin/users", { params });
  return data;
}

export async function updateUserDailyCap(
  userId: string,
  dailyLeadCap: number | null,
): Promise<{ status: string; user_id: string; daily_lead_cap: number | null }> {
  const { data } = await api.put<{
    status: string;
    user_id: string;
    daily_lead_cap: number | null;
  }>(`/admin/users/${encodeURIComponent(userId)}/cap`, {
    daily_lead_cap: dailyLeadCap,
  });
  return data;
}

export async function getAdminLimits(): Promise<AppLimitsMap> {
  const { data } = await api.get<AppLimitsMap>("/admin/limits");
  return data;
}

export async function updateAdminLimits(
  limits: AppLimitsMap,
): Promise<{ status: string; limits: AppLimitsMap }> {
  const { data } = await api.put<{ status: string; limits: AppLimitsMap }>(
    "/admin/limits",
    { limits },
  );
  return data;
}

export async function getAdminCountryNiches(): Promise<CountryNicheItem[]> {
  const { data } = await api.get<{ items: CountryNicheItem[] }>("/admin/country-niches");
  return data.items ?? [];
}

export async function updateAdminCountryNiches(
  items: CountryNicheItem[],
): Promise<CountryNicheItem[]> {
  const { data } = await api.put<{ status: string; items: CountryNicheItem[] }>(
    "/admin/country-niches",
    { items },
  );
  return data.items ?? [];
}

export async function setCountryEnabled(
  cc: string,
  enabled: boolean,
): Promise<{ status: string; country: string; enabled: boolean }> {
  const { data } = await api.put<{ status: string; country: string; enabled: boolean }>(
    `/admin/countries/${encodeURIComponent(cc)}`,
    { enabled },
  );
  return data;
}

export async function getAdminCityDistricts(cityId: number): Promise<CityDistrict[]> {
  const { data } = await api.get<CityDistrict[]>(`/admin/city-districts/${cityId}`);
  return data;
}

export async function replaceAdminCityDistricts(
  cityId: number,
  districts: CityDistrictInput[],
): Promise<{ status: string; city_id: number; districts: number }> {
  const { data } = await api.put<{
    status: string;
    city_id: number;
    districts: number;
  }>(`/admin/city-districts/${cityId}`, { districts });
  return data;
}

export async function upsertChatbotSignature(
  payload: ChatbotSignatureRequest,
): Promise<{ status: string }> {
  const { data } = await api.put<{ status: string }>(
    "/admin/chatbot-signatures",
    payload,
  );
  return data;
}
