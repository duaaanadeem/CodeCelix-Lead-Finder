import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";

export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api/v1").replace(/\/+$/, "");

const AUTH_BYPASS_PATHS = [
  "/auth/login",
  "/auth/register",
  "/auth/verify-email",
  "/auth/resend-verification",
  "/auth/refresh",
  "/auth/logout",
  "/auth/forgot-password",
  "/auth/reset-password",
];

type RetriableConfig = InternalAxiosRequestConfig & { _retried?: boolean };

export function getAuthToken(): string | null {
  if (typeof window === "undefined") return null;
  return (
    window.localStorage.getItem("access_token") ??
    window.localStorage.getItem("auth_token") ??
    window.localStorage.getItem("token")
  );
}

export function clearStoredAuthTokens(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem("access_token");
  window.localStorage.removeItem("auth_token");
  window.localStorage.removeItem("token");
}

export function buildApiUrl(path: string): string {
  return `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;
}

export function authHeaders(): Record<string, string> {
  const token = getAuthToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export const api = axios.create({
  baseURL: API_BASE,
  withCredentials: true,
});

api.interceptors.request.use((config) => {
  const token = getAuthToken();
  if (token) config.headers.set("Authorization", `Bearer ${token}`);
  return config;
});

let refreshInFlight: Promise<boolean> | null = null;

export async function attemptSessionRefresh(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;

  refreshInFlight = axios
    .post(`${API_BASE}/auth/refresh`, undefined, { withCredentials: true })
    .then(() => {
      clearStoredAuthTokens();
      return true;
    })
    .catch(() => {
      clearStoredAuthTokens();
      return false;
    })
    .finally(() => {
      refreshInFlight = null;
    });

  return refreshInFlight;
}

function shouldSkipRefresh(url: string | undefined): boolean {
  if (!url) return false;
  return AUTH_BYPASS_PATHS.some((path) => url.includes(path));
}

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as RetriableConfig | undefined;
    const status = error.response?.status;
    const errorCode = (error.response?.data as { code?: unknown } | undefined)?.code;

    if (
      status === 401 &&
      errorCode !== "INVALID_CREDENTIALS" &&
      config &&
      !config._retried &&
      !shouldSkipRefresh(config.url)
    ) {
      config._retried = true;
      const refreshed = await attemptSessionRefresh();
      if (refreshed) {
        config.headers.delete("Authorization");
        return api.request(config);
      }
      if (typeof window !== "undefined") {
        const path = window.location.pathname;
        const publicPaths = ["/login", "/register", "/verify-email", "/forgot-password", "/reset-password"];
        if (!publicPaths.some((p) => path.startsWith(p))) {
          const next = `${window.location.pathname}${window.location.search}`;
          window.location.replace(`/login?next=${encodeURIComponent(next)}`);
        }
      }
    }

    return Promise.reject(error);
  },
);
