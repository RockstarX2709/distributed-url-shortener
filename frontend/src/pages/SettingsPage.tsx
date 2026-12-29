import React, { useCallback, useEffect, useState } from "react";
import { Loader2, Save } from "lucide-react";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { api, ApiError } from "../lib/api";

export function SettingsPage() {
  const { user } = useAuth();
  const { pushToast } = useToast();

  const [redirectType, setRedirectType] = useState<301 | 302 | 307 | 308>(307);
  const [defaultExpMinutes, setDefaultExpMinutes] = useState<string>("");
  const [retentionDays, setRetentionDays] = useState<number>(90);
  const [timezone, setTimezone] = useState<string>("UTC");
  const [emailNotifications, setEmailNotifications] = useState<boolean>(true);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const s = await api.getSettings();
      setRedirectType(s.default_redirect_type);
      setDefaultExpMinutes(s.default_expiration_minutes ? String(s.default_expiration_minutes) : "");
      setRetentionDays(s.analytics_retention_days);
      setTimezone(s.timezone);
      setEmailNotifications(s.email_notifications);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.updateSettings({
        default_redirect_type: redirectType,
        default_expiration_minutes: defaultExpMinutes ? Number(defaultExpMinutes) : null,
        analytics_retention_days: retentionDays,
        timezone: timezone.trim() || "UTC",
        email_notifications: emailNotifications,
      });
      pushToast("Account settings saved", "success");
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : "Failed to save settings", "error");
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <LoadingState label="Loading account settings..." />;
  if (error) return <ErrorBanner message={error} onRetry={load} />;

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Account Settings</h1>
        <p className="mt-1 text-sm text-slate-500">
          Manage default link behavior, privacy retention, and workspace preferences.
        </p>
      </div>

      {/* Account Info */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm grid gap-4 sm:grid-cols-3 text-sm">
        <div>
          <span className="text-xs font-semibold uppercase text-slate-400">Username</span>
          <p className="mt-1 font-semibold text-slate-900">{user?.username}</p>
        </div>
        <div>
          <span className="text-xs font-semibold uppercase text-slate-400">Email</span>
          <p className="mt-1 text-slate-700">{user?.email}</p>
        </div>
        <div>
          <span className="text-xs font-semibold uppercase text-slate-400">Role</span>
          <p className="mt-1 uppercase text-xs font-semibold text-brand-700">{user?.role}</p>
        </div>
      </div>

      {/* Preferences */}
      <form
        onSubmit={handleSave}
        className="rounded-2xl border border-slate-200 bg-white p-6 sm:p-8 shadow-sm space-y-5"
      >
        <div className="grid gap-5 sm:grid-cols-2">
          <div>
            <label htmlFor="def-redirect" className="block text-sm font-medium text-slate-700">
              Default Redirect Status
            </label>
            <select
              id="def-redirect"
              value={redirectType}
              onChange={(e) => setRedirectType(Number(e.target.value) as 301 | 302 | 307 | 308)}
              className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm"
            >
              <option value={307}>307 Temporary Redirect</option>
              <option value={302}>302 Found</option>
              <option value={301}>301 Moved Permanently</option>
              <option value={308}>308 Permanent Redirect</option>
            </select>
          </div>

          <div>
            <label htmlFor="def-exp" className="block text-sm font-medium text-slate-700">
              Default Link Expiration (Minutes)
            </label>
            <input
              id="def-exp"
              type="number"
              min={1}
              max={5256000}
              value={defaultExpMinutes}
              onChange={(e) => setDefaultExpMinutes(e.target.value)}
              placeholder="Leave blank for no expiration"
              className="mt-1.5 block w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
            />
          </div>
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          <div>
            <label htmlFor="ret-days" className="block text-sm font-medium text-slate-700">
              Analytics Retention (Days)
            </label>
            <input
              id="ret-days"
              type="number"
              min={7}
              max={3650}
              value={retentionDays}
              onChange={(e) => setRetentionDays(Number(e.target.value))}
              className="mt-1.5 block w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
            />
          </div>

          <div>
            <label htmlFor="tz" className="block text-sm font-medium text-slate-700">
              Timezone
            </label>
            <input
              id="tz"
              type="text"
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
              className="mt-1.5 block w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
            />
          </div>
        </div>

        <label className="flex items-center gap-3 text-sm text-slate-700 cursor-pointer">
          <input
            type="checkbox"
            checked={emailNotifications}
            onChange={(e) => setEmailNotifications(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-500"
          />
          Receive security and expiration alerts
        </label>

        <div className="pt-2">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            Save Preferences
          </button>
        </div>
      </form>
    </div>
  );
}
