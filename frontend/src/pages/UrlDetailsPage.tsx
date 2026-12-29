import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Copy, ExternalLink, Globe, Monitor, MousePointerClick, Users } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { StatCard } from "../components/StatCard";
import { StatusBadge } from "../components/StatusBadge";
import { useToast } from "../context/ToastContext";
import { api } from "../lib/api";
import type { ShortUrl, UrlAnalyticsDetail } from "../types/api";

const COLORS = ["#4f46e5", "#10b981", "#f59e0b", "#06b6d4", "#8b5cf6", "#64748b"];

export function UrlDetailsPage() {
  const { shortCode } = useParams<{ shortCode: string }>();
  const { pushToast } = useToast();
  const [urlInfo, setUrlInfo] = useState<ShortUrl | null>(null);
  const [analytics, setAnalytics] = useState<UrlAnalyticsDetail | null>(null);
  const [days, setDays] = useState(30);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!shortCode) return;
    setLoading(true);
    setError(null);
    try {
      const [u, a] = await Promise.all([
        api.getUrl(shortCode),
        api.getUrlAnalytics(shortCode, days),
      ]);
      setUrlInfo(u);
      setAnalytics(a);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load URL details");
    } finally {
      setLoading(false);
    }
  }, [shortCode, days]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) return <LoadingState label="Loading URL analytics..." />;
  if (error || !urlInfo || !analytics) {
    return <ErrorBanner message={error || "URL not found"} onRetry={load} />;
  }

  const copyShort = async () => {
    await navigator.clipboard.writeText(urlInfo.short_url);
    pushToast("Short link copied", "success", urlInfo.short_url);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <Link
            to="/urls"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-900"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to My URLs
          </Link>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-mono text-2xl font-bold text-slate-900">/{urlInfo.short_code}</h1>
            <StatusBadge isActive={urlInfo.is_active} expiresAt={urlInfo.expires_at} />
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
              HTTP {urlInfo.redirect_type}
            </span>
          </div>
          {urlInfo.title && <p className="text-sm font-medium text-slate-700">{urlInfo.title}</p>}
        </div>

        <div className="flex items-center gap-2">
          <select
            aria-label="Timeframe"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
          <button
            type="button"
            onClick={copyShort}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Copy className="h-4 w-4" />
            Copy Link
          </button>
          <a
            href={urlInfo.short_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-xl bg-brand-600 px-3.5 py-2 text-sm font-semibold text-white hover:bg-brand-700"
          >
            Open
            <ExternalLink className="h-4 w-4" />
          </a>
        </div>
      </div>

      {/* Metadata Summary */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm grid gap-4 sm:grid-cols-2 lg:grid-cols-4 text-sm">
        <div>
          <span className="text-xs font-semibold uppercase text-slate-400">Short URL</span>
          <p className="mt-1 font-mono text-slate-900 break-all">{urlInfo.short_url}</p>
        </div>
        <div>
          <span className="text-xs font-semibold uppercase text-slate-400">Destination URL</span>
          <p className="mt-1 text-slate-700 break-all">{urlInfo.long_url}</p>
        </div>
        <div>
          <span className="text-xs font-semibold uppercase text-slate-400">Created</span>
          <p className="mt-1 text-slate-700">{new Date(urlInfo.created_at).toLocaleString()}</p>
        </div>
        <div>
          <span className="text-xs font-semibold uppercase text-slate-400">Expiration</span>
          <p className="mt-1 text-slate-700">
            {urlInfo.expires_at ? new Date(urlInfo.expires_at).toLocaleString() : "Never expires"}
          </p>
        </div>
      </div>

      {/* Click Stats */}
      <div className="grid gap-4 sm:grid-cols-2">
        <StatCard
          label="Total Clicks"
          value={analytics.total_clicks.toLocaleString()}
          icon={<MousePointerClick className="h-5 w-5" />}
          accent="brand"
        />
        <StatCard
          label="Approx. Unique Visitors"
          value={analytics.unique_visitors.toLocaleString()}
          hint={analytics.unique_visitors_method}
          icon={<Users className="h-5 w-5" />}
          accent="emerald"
        />
      </div>

      {/* Traffic Chart */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-base font-semibold text-slate-900 mb-4">Clicks Over Time</h2>
        {analytics.clicks_over_time.length === 0 ? (
          <p className="py-10 text-center text-sm text-slate-500">
            No clicks recorded in this period yet.
          </p>
        ) : (
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={analytics.clicks_over_time}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="bucket" tick={{ fontSize: 12, fill: "#64748b" }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#64748b" }} />
                <Tooltip />
                <Bar dataKey="clicks" name="Clicks" fill="#4f46e5" radius={[6, 6, 0, 0]} />
                <Bar
                  dataKey="unique_visitors"
                  name="Unique Visitors"
                  fill="#10b981"
                  radius={[6, 6, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Referrers, Devices, Browsers */}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2 mb-4">
            <Globe className="h-4 w-4 text-slate-500" />
            <h3 className="text-base font-semibold text-slate-900">Top Referrers</h3>
          </div>
          {analytics.referrers.length === 0 ? (
            <p className="text-sm text-slate-500">No referrer data yet.</p>
          ) : (
            <div className="space-y-3">
              {analytics.referrers.map((r) => (
                <div key={r.label}>
                  <div className="flex justify-between text-xs font-medium text-slate-700 mb-1">
                    <span className="truncate">{r.label}</span>
                    <span>
                      {r.count} ({r.percentage}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full rounded-full bg-brand-600"
                      style={{ width: `${r.percentage}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2 mb-4">
            <Monitor className="h-4 w-4 text-slate-500" />
            <h3 className="text-base font-semibold text-slate-900">Device Breakdown</h3>
          </div>
          {analytics.devices.length === 0 ? (
            <p className="text-sm text-slate-500">No device data yet.</p>
          ) : (
            <div className="h-52">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={analytics.devices}
                    dataKey="count"
                    nameKey="label"
                    innerRadius={45}
                    outerRadius={75}
                    paddingAngle={3}
                  >
                    {analytics.devices.map((d, i) => (
                      <Cell key={d.label} fill={COLORS[i % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="mt-2 flex flex-wrap gap-2">
            {analytics.devices.map((d, i) => (
              <span
                key={d.label}
                className="inline-flex items-center gap-1.5 text-xs text-slate-600"
              >
                <span
                  className="h-2.5 w-2.5 rounded-full"
                  style={{ backgroundColor: COLORS[i % COLORS.length] }}
                />
                {d.label}: {d.count}
              </span>
            ))}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h3 className="text-base font-semibold text-slate-900 mb-4">Browsers &amp; OS</h3>
          {analytics.browsers.length === 0 ? (
            <p className="text-sm text-slate-500">No browser data yet.</p>
          ) : (
            <div className="space-y-3">
              {analytics.browsers.map((b) => (
                <div key={b.label} className="flex items-center justify-between text-sm">
                  <span className="text-slate-700">{b.label}</span>
                  <span className="font-semibold text-slate-900">
                    {b.count} ({b.percentage}%)
                  </span>
                </div>
              ))}
              <hr className="border-slate-100 my-2" />
              {analytics.operating_systems.map((os) => (
                <div key={os.label} className="flex items-center justify-between text-xs text-slate-500">
                  <span>{os.label}</span>
                  <span>
                    {os.count} ({os.percentage}%)
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Recent Click Log */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-base font-semibold text-slate-900 mb-4">
          Recent Clicks (Privacy-Preserved Visitor Hashes)
        </h2>
        {analytics.recent_clicks.length === 0 ? (
          <p className="text-sm text-slate-500">No click events logged yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-left uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Timestamp (UTC)</th>
                  <th className="px-4 py-2.5">Visitor Hash</th>
                  <th className="px-4 py-2.5">Referrer</th>
                  <th className="px-4 py-2.5">Device</th>
                  <th className="px-4 py-2.5">Browser / OS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {analytics.recent_clicks.map((c) => (
                  <tr key={c.event_id}>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      {new Date(c.clicked_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-600">{c.visitor_id}</td>
                    <td className="px-4 py-2.5">{c.referrer_domain || "Direct"}</td>
                    <td className="px-4 py-2.5">{c.device_category}</td>
                    <td className="px-4 py-2.5">
                      {c.browser_category} · {c.os_category}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
