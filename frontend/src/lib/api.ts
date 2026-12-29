import type {
  AnalyticsOverview,
  ApiKeyCreated,
  ApiKeyItem,
  HealthStatus,
  PaginatedUrls,
  ShortUrl,
  SystemMetrics,
  TokenResponse,
  UrlAnalyticsDetail,
  User,
  UserSettings,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") || "";
const TOKEN_KEY = "shortscale_token";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const errBody = await res.json();
      if (typeof errBody.detail === "string") {
        detail = errBody.detail;
      } else if (Array.isArray(errBody.detail) && errBody.detail[0]?.msg) {
        detail = errBody.detail.map((e: { msg: string }) => e.msg).join("; ");
      }
    } catch {
      // ignore json parse errors
    }
    throw new ApiError(detail, res.status);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  // Auth
  register: (payload: { username: string; email: string; password: string }) =>
    request<User>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: { username: string; password: string }) =>
    request<TokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  me: () => request<User>("/api/auth/me"),

  // URLs
  createUrl: (payload: {
    long_url: string;
    custom_alias?: string;
    expires_in_minutes?: number;
    expires_at?: string;
    redirect_type?: 301 | 302 | 307 | 308;
    title?: string;
  }) =>
    request<ShortUrl>("/api/urls", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listUrls: (params: {
    page?: number;
    page_size?: number;
    search?: string;
    status?: string;
    sort_by?: string;
    sort_order?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params.page) qs.set("page", String(params.page));
    if (params.page_size) qs.set("page_size", String(params.page_size));
    if (params.search) qs.set("search", params.search);
    if (params.status && params.status !== "all") qs.set("status", params.status);
    if (params.sort_by) qs.set("sort_by", params.sort_by);
    if (params.sort_order) qs.set("sort_order", params.sort_order);
    return request<PaginatedUrls>(`/api/urls?${qs.toString()}`);
  },

  getUrl: (shortCode: string) => request<ShortUrl>(`/api/urls/${encodeURIComponent(shortCode)}`),

  updateUrl: (
    shortCode: string,
    payload: {
      long_url?: string;
      title?: string;
      redirect_type?: 301 | 302 | 307 | 308;
      expires_in_minutes?: number;
      clear_expiration?: boolean;
      is_active?: boolean;
    }
  ) =>
    request<ShortUrl>(`/api/urls/${encodeURIComponent(shortCode)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  toggleUrlStatus: (shortCode: string, is_active: boolean) =>
    request<ShortUrl>(`/api/urls/${encodeURIComponent(shortCode)}/status`, {
      method: "PATCH",
      body: JSON.stringify({ is_active }),
    }),

  deleteUrl: (shortCode: string) =>
    request<{ detail: string }>(`/api/urls/${encodeURIComponent(shortCode)}`, {
      method: "DELETE",
    }),

  // Analytics
  getOverview: (days = 30) => request<AnalyticsOverview>(`/api/analytics/overview?days=${days}`),

  getUrlAnalytics: (shortCode: string, days = 30) =>
    request<UrlAnalyticsDetail>(`/api/urls/${encodeURIComponent(shortCode)}/analytics?days=${days}`),

  // API Keys
  listApiKeys: () => request<ApiKeyItem[]>("/api/keys"),

  createApiKey: (payload: { name: string; expires_in_days?: number; scopes?: string[] }) =>
    request<ApiKeyCreated>("/api/keys", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  revokeApiKey: (keyId: number) =>
    request<{ detail: string }>(`/api/keys/${keyId}`, {
      method: "DELETE",
    }),

  // Settings
  getSettings: () => request<UserSettings>("/api/settings"),

  updateSettings: (payload: Partial<UserSettings>) =>
    request<UserSettings>("/api/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  // Health & Metrics
  getHealth: () => request<HealthStatus>("/api/health"),
  getMetrics: () => request<SystemMetrics>("/api/metrics"),
};
