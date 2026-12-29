import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  CheckCircle2,
  Clock,
  ExternalLink,
  Link2,
  MousePointerClick,
  Plus,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EmptyState } from "../components/EmptyState";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { StatCard } from "../components/StatCard";
import { api } from "../lib/api";
import type { AnalyticsOverview } from "../types/api";

export function DashboardPage() {
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const overview = await api.getOverview(30);
      setData(overview);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) return <LoadingState label="Loading workspace overview..." />;
  if (error || !data) return <ErrorBanner message={error || "No data"} onRetry={load} />;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Dashboard</h1>
          <p className="mt-1 text-sm text-slate-500">
            Real-time overview of your shortened links, traffic trends, and click events.
          </p>
        </div>
        <Link
          to="/create"
          className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-brand-700 transition-colors"
        >
          <Plus className="h-4 w-4" />
          Create Short URL
        </Link>
      </div>

      {/* KPI Grid */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Total Short URLs"
          value={data.total_urls}
          hint={`${data.disabled_urls} disabled`}
          icon={<Link2 className="h-5 w-5" />}
          accent="brand"
        />
        <StatCard
          label="Total Clicks"
          value={data.total_clicks.toLocaleString()}
          hint={`${data.unique_visitors.toLocaleString()} unique visitors`}
          icon={<MousePointerClick className="h-5 w-5" />}
          accent="emerald"
        />
        <StatCard
          label="Active Links"
          value={data.active_urls}
          hint="Currently redirecting"
          icon={<CheckCircle2 className="h-5 w-5" />}
          accent="emerald"
        />
        <StatCard
          label="Expired Links"
          value={data.expired_urls}
          hint="Past expiration window"
          icon={<Clock className="h-5 w-5" />}
          accent="amber"
        />
      </div>

      {/* Traffic Chart */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Traffic Trends (30 Days)</h2>
            <p className="text-xs text-slate-500">{data.unique_visitors_method}</p>
          </div>
          <Link
            to="/analytics"
            className="text-xs font-semibold text-brand-600 hover:text-brand-700"
          >
            Full Analytics →
          </Link>
        </div>

        {data.traffic_trends.length === 0 ? (
          <div className="py-12 text-center text-sm text-slate-500">
            No click traffic recorded yet. Share a short link to see live trends.
          </div>
        ) : (
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.traffic_trends}>
                <defs>
                  <linearGradient id="clicksGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.25} />
                    <stop offset="95%" stopColor="#4f46e5" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="bucket" tick={{ fontSize: 12, fill: "#64748b" }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#64748b" }} />
                <Tooltip />
                <Area
                  type="monotone"
                  dataKey="clicks"
                  name="Clicks"
                  stroke="#4f46e5"
                  strokeWidth={2}
                  fill="url(#clicksGrad)"
                />
                <Area
                  type="monotone"
                  dataKey="unique_visitors"
                  name="Unique Visitors"
                  stroke="#10b981"
                  strokeWidth={2}
                  fillOpacity={0}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Top Links & Recent Activity */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-semibold text-slate-900">Top-Performing Links</h2>
            <Link to="/urls" className="text-xs font-semibold text-brand-600 hover:text-brand-700">
              View All →
            </Link>
          </div>

          {data.top_links.length === 0 ? (
            <EmptyState
              icon={<Link2 className="h-5 w-5" />}
              title="No links created yet"
              description="Create your first short link to start tracking clicks."
              action={
                <Link
                  to="/create"
                  className="rounded-xl bg-brand-600 px-4 py-2 text-xs font-semibold text-white"
                >
                  Create Short URL
                </Link>
              }
            />
          ) : (
            <div className="divide-y divide-slate-100">
              {data.top_links.map((link) => (
                <div key={link.short_code} className="flex items-center justify-between gap-4 py-3">
                  <div className="min-w-0">
                    <Link
                      to={`/urls/${link.short_code}`}
                      className="inline-flex items-center gap-1.5 font-mono text-sm font-semibold text-brand-600 hover:underline"
                    >
                      /{link.short_code}
                      <ExternalLink className="h-3.5 w-3.5" />
                    </Link>
                    <p className="truncate text-xs text-slate-500 max-w-xs sm:max-w-sm">
                      {link.title ? `${link.title} · ` : ""}
                      {link.long_url}
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <span className="text-sm font-bold text-slate-900">
                      {link.click_count.toLocaleString()}
                    </span>
                    <span className="block text-[11px] text-slate-400">clicks</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-semibold text-slate-900">Recent Activity</h2>
            <Activity className="h-4 w-4 text-slate-400" />
          </div>

          {data.recent_activity.length === 0 ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Recent redirect events will appear here automatically.
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {data.recent_activity.map((item) => (
                <div key={item.event_id} className="flex items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <Link
                      to={`/urls/${item.short_code}`}
                      className="font-mono text-sm font-medium text-slate-900 hover:text-brand-600"
                    >
                      /{item.short_code}
                    </Link>
                    <p className="text-xs text-slate-500">
                      {item.device_category} · {item.browser_category} ·{" "}
                      {item.referrer_domain || "Direct"}
                    </p>
                  </div>
                  <span className="shrink-0 text-xs text-slate-400">
                    {new Date(item.clicked_at).toLocaleString()}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
