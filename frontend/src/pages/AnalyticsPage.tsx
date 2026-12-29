import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Activity, Database, Globe, Monitor, Server } from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { api } from "../lib/api";
import type { AnalyticsOverview, HealthStatus, SystemMetrics } from "../types/api";

export function AnalyticsPage() {
  const [days, setDays] = useState(30);
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [sysMetrics, setSysMetrics] = useState<SystemMetrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, h, m] = await Promise.all([
        api.getOverview(days),
        api.getHealth(),
        api.getMetrics(),
      ]);
      setOverview(ov);
      setHealth(h);
      setSysMetrics(m);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analytics");
    } finally {
      setLoading(false);
    }
  }, [days]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) return <LoadingState label="Aggregating historical analytics..." />;
  if (error || !overview) return <ErrorBanner message={error || "No analytics"} onRetry={load} />;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Analytics &amp; Observability</h1>
          <p className="mt-1 text-sm text-slate-500">
            Historical traffic trends, audience breakdown, and live Redis cache performance.
          </p>
        </div>
        <select
          aria-label="Analytics range"
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
          className="rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium"
        >
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
        </select>
      </div>

      {/* Traffic & Top Links */}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900 mb-4">Clicks &amp; Unique Visitors</h2>
          {overview.traffic_trends.length === 0 ? (
            <p className="py-12 text-center text-sm text-slate-500">
              No click traffic recorded during this window.
            </p>
          ) : (
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={overview.traffic_trends}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="bucket" tick={{ fontSize: 12, fill: "#64748b" }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#64748b" }} />
                  <Tooltip />
                  <Area
                    type="monotone"
                    dataKey="clicks"
                    name="Total Clicks"
                    stroke="#4f46e5"
                    fill="#e0e7ff"
                    strokeWidth={2}
                  />
                  <Area
                    type="monotone"
                    dataKey="unique_visitors"
                    name="Unique Visitors"
                    stroke="#10b981"
                    fill="#d1fae5"
                    strokeWidth={2}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900 mb-4">Top URLs</h2>
          {overview.top_links.length === 0 ? (
            <p className="text-sm text-slate-500">No URLs created yet.</p>
          ) : (
            <div className="space-y-3">
              {overview.top_links.map((item) => (
                <div key={item.short_code} className="flex items-center justify-between gap-2 text-sm">
                  <div className="min-w-0">
                    <Link
                      to={`/urls/${item.short_code}`}
                      className="font-mono font-semibold text-brand-600 hover:underline"
                    >
                      /{item.short_code}
                    </Link>
                    <p className="truncate text-xs text-slate-400">{item.long_url}</p>
                  </div>
                  <span className="shrink-0 font-bold text-slate-900">{item.click_count}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Distributions */}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2 mb-4">
            <Globe className="h-4 w-4 text-slate-500" />
            <h3 className="text-base font-semibold text-slate-900">Referrer Distribution</h3>
          </div>
          {overview.referrers.length === 0 ? (
            <p className="text-sm text-slate-500">No referrer data yet.</p>
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={overview.referrers} layout="vertical">
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
                  <YAxis dataKey="label" type="category" width={95} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#4f46e5" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2 mb-4">
            <Monitor className="h-4 w-4 text-slate-500" />
            <h3 className="text-base font-semibold text-slate-900">Device Categories</h3>
          </div>
          {overview.devices.length === 0 ? (
            <p className="text-sm text-slate-500">No device data yet.</p>
          ) : (
            <div className="space-y-3">
              {overview.devices.map((d) => (
                <div key={d.label}>
                  <div className="flex justify-between text-xs font-medium mb-1">
                    <span>{d.label}</span>
                    <span>
                      {d.count} ({d.percentage}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100">
                    <div
                      className="h-full rounded-full bg-emerald-500"
                      style={{ width: `${d.percentage}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h3 className="text-base font-semibold text-slate-900 mb-4">Browser Distribution</h3>
          {overview.browsers.length === 0 ? (
            <p className="text-sm text-slate-500">No browser data yet.</p>
          ) : (
            <div className="space-y-3">
              {overview.browsers.map((b) => (
                <div key={b.label}>
                  <div className="flex justify-between text-xs font-medium mb-1">
                    <span>{b.label}</span>
                    <span>
                      {b.count} ({b.percentage}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100">
                    <div
                      className="h-full rounded-full bg-amber-500"
                      style={{ width: `${b.percentage}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Live Infrastructure & Cache Metrics */}
      {health && sysMetrics && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Server className="h-4 w-4 text-brand-600" />
              <h2 className="text-base font-semibold text-slate-900">
                Distributed Cache &amp; Worker Telemetry
              </h2>
            </div>
            <span className="text-xs font-medium text-slate-500">
              Uptime {sysMetrics.uptime_seconds}s
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4 text-sm">
            <div className="rounded-xl bg-slate-50 p-4">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase text-slate-500">
                <Database className="h-3.5 w-3.5" /> PostgreSQL
              </div>
              <p className="mt-1 font-bold text-slate-900 capitalize">
                {health.dependencies.database.status}
              </p>
              <p className="text-xs text-slate-500">
                Ping {health.dependencies.database.latency_ms} ms · {sysMetrics.cache.db_fallbacks} fallbacks
              </p>
            </div>

            <div className="rounded-xl bg-slate-50 p-4">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase text-slate-500">
                <Activity className="h-3.5 w-3.5" /> Redis Cache
              </div>
              <p className="mt-1 font-bold text-slate-900 capitalize">
                {health.dependencies.redis.status}
              </p>
              <p className="text-xs text-slate-500">
                Hit ratio {(sysMetrics.cache.hit_ratio * 100).toFixed(1)}% ({sysMetrics.cache.hits} hits /{" "}
                {sysMetrics.cache.misses} misses)
              </p>
            </div>

            <div className="rounded-xl bg-slate-50 p-4">
              <div className="text-xs font-semibold uppercase text-slate-500">Redirect Latency</div>
              <p className="mt-1 font-bold text-slate-900">
                P50 {sysMetrics.redirects.latency.p50_ms} ms
              </p>
              <p className="text-xs text-slate-500">
                P95 {sysMetrics.redirects.latency.p95_ms} ms · P99 {sysMetrics.redirects.latency.p99_ms} ms
              </p>
            </div>

            <div className="rounded-xl bg-slate-50 p-4">
              <div className="text-xs font-semibold uppercase text-slate-500">Stream Worker</div>
              <p className="mt-1 font-bold text-slate-900 capitalize">
                {health.dependencies.worker.status} ({health.dependencies.worker.active_workers ?? 0} active)
              </p>
              <p className="text-xs text-slate-500">
                Processed {sysMetrics.analytics.worker_processed} · DLQ {sysMetrics.analytics.worker_dlq}
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
