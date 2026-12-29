import React, { useState } from "react";
import { Link } from "react-router-dom";
import { Check, Copy, ExternalLink, Loader2, Sparkles } from "lucide-react";
import { useToast } from "../context/ToastContext";
import { api, ApiError } from "../lib/api";
import type { ShortUrl } from "../types/api";

const EXPIRATION_PRESETS = [
  { label: "Never expires", value: "" },
  { label: "15 minutes", value: "15" },
  { label: "1 hour", value: "60" },
  { label: "24 hours", value: "1440" },
  { label: "7 days", value: "10080" },
  { label: "30 days", value: "43200" },
  { label: "Custom minutes", value: "custom" },
];

export function CreateUrlPage() {
  const { pushToast } = useToast();
  const [longUrl, setLongUrl] = useState("");
  const [title, setTitle] = useState("");
  const [customAlias, setCustomAlias] = useState("");
  const [expPreset, setExpPreset] = useState("");
  const [customMinutes, setCustomMinutes] = useState("120");
  const [redirectType, setRedirectType] = useState<301 | 302 | 307 | 308>(307);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<ShortUrl | null>(null);
  const [copied, setCopied] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);

    let expiresInMinutes: number | undefined;
    if (expPreset === "custom") {
      const parsed = Number(customMinutes);
      if (!Number.isFinite(parsed) || parsed < 1) {
        setError("Custom expiration must be at least 1 minute");
        setSubmitting(false);
        return;
      }
      expiresInMinutes = parsed;
    } else if (expPreset) {
      expiresInMinutes = Number(expPreset);
    }

    try {
      const res = await api.createUrl({
        long_url: longUrl.trim(),
        custom_alias: customAlias.trim() || undefined,
        expires_in_minutes: expiresInMinutes,
        redirect_type: redirectType,
        title: title.trim() || undefined,
      });
      setCreated(res);
      setCopied(false);
      pushToast("Short URL created", "success", `/${res.short_code}`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Could not create short URL";
      setError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleCopy = async () => {
    if (!created) return;
    await navigator.clipboard.writeText(created.short_url);
    setCopied(true);
    pushToast("Copied short link to clipboard", "success");
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Create Short URL</h1>
        <p className="mt-1 text-sm text-slate-500">
          Generate a collision-safe Base62 link or reserve a custom alias with expiration and
          redirect controls.
        </p>
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-6 sm:p-8 shadow-sm">
        {error && (
          <div
            role="alert"
            className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-5">
          <div>
            <label htmlFor="long-url" className="block text-sm font-medium text-slate-700">
              Destination URL <span className="text-rose-500">*</span>
            </label>
            <input
              id="long-url"
              type="url"
              required
              value={longUrl}
              onChange={(e) => setLongUrl(e.target.value)}
              placeholder="https://example.com/articles/distributed-systems"
              className="mt-1.5 block w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-500/20"
            />
            <p className="mt-1 text-xs text-slate-400">
              Only valid HTTP and HTTPS destination URLs are permitted.
            </p>
          </div>

          <div className="grid gap-5 sm:grid-cols-2">
            <div>
              <label htmlFor="custom-alias" className="block text-sm font-medium text-slate-700">
                Custom Alias (Optional)
              </label>
              <input
                id="custom-alias"
                type="text"
                value={customAlias}
                onChange={(e) => setCustomAlias(e.target.value)}
                placeholder="launch-2026"
                pattern="^[a-zA-Z0-9_\\-]{3,32}$"
                className="mt-1.5 block w-full rounded-xl border border-slate-300 px-3.5 py-2.5 font-mono text-sm text-slate-900 placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-500/20"
              />
              <p className="mt-1 text-xs text-slate-400">
                Leave blank for automatic Base62 generation.
              </p>
            </div>

            <div>
              <label htmlFor="title" className="block text-sm font-medium text-slate-700">
                Title / Label (Optional)
              </label>
              <input
                id="title"
                type="text"
                maxLength={255}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Q4 Product Launch Blog"
                className="mt-1.5 block w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-500/20"
              />
            </div>
          </div>

          <div className="grid gap-5 sm:grid-cols-2">
            <div>
              <label htmlFor="expiration" className="block text-sm font-medium text-slate-700">
                Expiration
              </label>
              <select
                id="expiration"
                value={expPreset}
                onChange={(e) => setExpPreset(e.target.value)}
                className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-500/20"
              >
                {EXPIRATION_PRESETS.map((p) => (
                  <option key={p.label} value={p.value}>
                    {p.label}
                  </option>
                ))}
              </select>
              {expPreset === "custom" && (
                <input
                  type="number"
                  min={1}
                  max={5256000}
                  value={customMinutes}
                  onChange={(e) => setCustomMinutes(e.target.value)}
                  placeholder="Minutes until expiration"
                  className="mt-2 block w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm"
                />
              )}
            </div>

            <div>
              <label htmlFor="redirect-type" className="block text-sm font-medium text-slate-700">
                HTTP Redirect Type
              </label>
              <select
                id="redirect-type"
                value={redirectType}
                onChange={(e) => setRedirectType(Number(e.target.value) as 301 | 302 | 307 | 308)}
                className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-500/20"
              >
                <option value={307}>307 Temporary Redirect (Analytics Accurate)</option>
                <option value={302}>302 Found (Temporary)</option>
                <option value={301}>301 Moved Permanently</option>
                <option value={308}>308 Permanent Redirect</option>
              </select>
            </div>
          </div>

          <div className="pt-2">
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-brand-700 disabled:opacity-60 transition-colors"
            >
              {submitting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}
              Shorten URL
            </button>
          </div>
        </form>
      </div>

      {created && (
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-6 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="min-w-0">
              <span className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
                Short Link Ready
              </span>
              <p className="mt-1 font-mono text-lg font-bold text-slate-900 break-all">
                {created.short_url}
              </p>
              <p className="mt-1 text-xs text-slate-600 truncate">→ {created.long_url}</p>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex items-center gap-1.5 rounded-xl bg-white px-4 py-2 text-sm font-semibold text-slate-900 border border-slate-200 hover:bg-slate-50"
              >
                {copied ? <Check className="h-4 w-4 text-emerald-600" /> : <Copy className="h-4 w-4" />}
                {copied ? "Copied" : "Copy"}
              </button>
              <a
                href={created.short_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700"
              >
                Test Redirect
                <ExternalLink className="h-4 w-4" />
              </a>
              <Link
                to={`/urls/${created.short_code}`}
                className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-300 px-4 py-2 text-sm font-semibold text-emerald-900 hover:bg-emerald-100"
              >
                View Analytics
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
