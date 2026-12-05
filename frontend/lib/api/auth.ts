import axios from "axios";
import { api, clearStoredAuthTokens } from "@/lib/api/client";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string | null;
  role: "admin" | "user";
  is_active: boolean;
  email_verified?: boolean;
  daily_lead_cap: number | null;
  created_at: string;
}

export interface ForgotPasswordResult {
  message: string;
  reset_token?: string | null;
}

export interface StatusMessageResult {
  status: string;
  message: string;
}

export function getApiErrorCode(error: unknown): string | null {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data as { code?: unknown } | undefined;
    if (typeof data?.code === "string" && data.code.trim()) {
      return data.code;
    }
  }
  return null;
}

export function getApiErrorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data as
      | { message?: unknown; detail?: unknown }
      | undefined;

    if (typeof data?.message === "string" && data.message.trim()) {
      return data.message;
    }
    if (typeof data?.detail === "string" && data.detail.trim()) {
      return data.detail;
    }
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      const first = data.detail[0] as { msg?: unknown; loc?: unknown[] };
      if (typeof first?.msg === "string") {
        const field = Array.isArray(first.loc) ? first.loc[first.loc.length - 1] : null;
        return field ? `${String(field)}: ${first.msg}` : first.msg;
      }
    }
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}

export async function loginWithPassword(input: {
  email: string;
  password: string;
}): Promise<AuthUser> {
  clearStoredAuthTokens();
  const { data } = await api.post<{ user: AuthUser }>("/auth/login", input);
  return data.user;
}

export async function registerAccount(input: {
  email: string;
  password: string;
  full_name?: string;
}): Promise<AuthUser> {
  clearStoredAuthTokens();
  const { data } = await api.post<AuthUser>("/auth/register", {
    email: input.email,
    password: input.password,
    full_name: input.full_name?.trim() || null,
  });
  return data;
}

export async function fetchCurrentUser(): Promise<AuthUser> {
  const { data } = await api.get<AuthUser>("/auth/me", {
    headers: { "Cache-Control": "no-cache" },
  });
  return data;
}

export async function logoutSession(): Promise<void> {
  try {
    await api.post("/auth/logout");
  } finally {
    clearStoredAuthTokens();
  }
}

export async function logoutAllSessions(): Promise<void> {
  try {
    await api.post("/auth/logout-all");
  } finally {
    clearStoredAuthTokens();
  }
}

export async function requestPasswordReset(email: string): Promise<ForgotPasswordResult> {
  const { data } = await api.post<ForgotPasswordResult>("/auth/forgot-password", { email });
  return data;
}

export async function resetPasswordWithToken(input: {
  token: string;
  new_password: string;
}): Promise<StatusMessageResult> {
  const { data } = await api.post<StatusMessageResult>("/auth/reset-password", input);
  clearStoredAuthTokens();
  return data;
}

export async function verifyEmailWithToken(token: string): Promise<StatusMessageResult> {
  const { data } = await api.post<StatusMessageResult>("/auth/verify-email", { token });
  return data;
}

export async function resendVerificationEmail(email: string): Promise<StatusMessageResult> {
  const { data } = await api.post<StatusMessageResult>("/auth/resend-verification", { email });
  return data;
}

export async function changeAccountPassword(input: {
  current_password: string;
  new_password: string;
}): Promise<StatusMessageResult> {
  const { data } = await api.post<StatusMessageResult>("/auth/change-password", input);
  clearStoredAuthTokens();
  return data;
}
