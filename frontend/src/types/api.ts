export interface User {
  id: number;
  username: string;
  email: string;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface UserSettings {
  default_redirect_type: 301 | 302 | 307 | 308;
  default_expiration_minutes: number | null;
  analytics_retention_days: number;
  timezone: string;
  email_notifications: boolean;
  updated_at: string;
}

export interface ShortUrl {
  id: number;
  long_url: string;
  short_code: string;
  short_url: string;
  is_custom_alias: boolean;
  redirect_type: 301 | 302 | 307 | 308;
  title: string | null;
  expires_at: string | null;
  is_active: boolean;
  click_count: number;
  last_clicked_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedUrls {
  items: ShortUrl[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface TimeSeriesPoint {
  bucket: string;
  clicks: number;
  unique_visitors: number;
}

export interface BreakdownItem {
  label: string;
  count: number;
  percentage: number;
}

export interface TopLinkItem {
  short_code: string;
  long_url: string;
  title: string | null;
  click_count: number;
  is_active: boolean;
  created_at: string;
}

export interface RecentActivityItem {
  event_id: string;
  short_code: string;
  clicked_at: string;
  referrer_domain: string | null;
  device_category: string;
  browser_category: string;
}

export interface AnalyticsOverview {
  total_urls: number;
  active_urls: number;
  disabled_urls: number;
  expired_urls: number;
  total_clicks: number;
  unique_visitors: number;
  unique_visitors_method: string;
  traffic_trends: TimeSeriesPoint[];
  top_links: TopLinkItem[];
  referrers: BreakdownItem[];
  devices: BreakdownItem[];
  browsers: BreakdownItem[];
  recent_activity: RecentActivityItem[];
}

export interface ClickRecord {
  event_id: string;
  clicked_at: string;
  visitor_id: string;
  referrer_domain: string | null;
  device_category: string;
  browser_category: string;
  os_category: string;
  country_code: string | null;
}

export interface UrlAnalyticsDetail {
  short_code: string;
  long_url: string;
  title: string | null;
  is_active: boolean;
  expires_at: string | null;
  created_at: string;
  total_clicks: number;
  unique_visitors: number;
  unique_visitors_method: string;
  clicks_over_time: TimeSeriesPoint[];
  referrers: BreakdownItem[];
  devices: BreakdownItem[];
  browsers: BreakdownItem[];
  operating_systems: BreakdownItem[];
  recent_clicks: ClickRecord[];
}

export interface ApiKeyItem {
  id: number;
  name: string;
  key_prefix: string;
  scopes: string;
  is_active: boolean;
  last_used_at: string | null;
  expires_at: string | null;
  created_at: string;
  revoked_at: string | null;
}

export interface ApiKeyCreated extends ApiKeyItem {
  api_key: string;
}

export interface HealthStatus {
  status: "healthy" | "degraded" | "unhealthy";
  service: string;
  version: string;
  environment: string;
  dependencies: {
    database: { status: string; latency_ms: number };
    redis: { status: string; latency_ms: number; circuit_breaker?: string };
    worker: { status: string; active_workers?: number; stream_length?: number | null; dlq_length?: number };
  };
}

export interface SystemMetrics {
  uptime_seconds: number;
  cache: {
    hits: number;
    misses: number;
    negative_hits: number;
    errors: number;
    db_fallbacks: number;
    hit_ratio: number;
    latency: { avg_ms: number; p50_ms: number; p95_ms: number; p99_ms: number };
  };
  redirects: {
    total: number;
    success: number;
    not_found: number;
    expired_or_disabled: number;
    latency: { avg_ms: number; p50_ms: number; p95_ms: number; p99_ms: number };
  };
  analytics: {
    stream_published: number;
    direct_db_fallback: number;
    worker_processed: number;
    worker_dlq: number;
  };
}
