import React, { useCallback, useEffect, useState } from "react";
import { Check, Copy, KeyRound, Plus, ShieldAlert, Trash2 } from "lucide-react";
import { EmptyState } from "../components/EmptyState";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { useToast } from "../context/ToastContext";
import { api, ApiError } from "../lib/api";
import type { ApiKeyCreated, ApiKeyItem } from "../types/api";

export function ApiKeysPage() {
  const { pushToast } = useToast();
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [expiresDays, setExpiresDays] = useState("90");
  const [creating, setCreating] = useState(false);
  const [newlyCreated, setNewlyCreated] = useState<ApiKeyCreated | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listApiKeys();
      setKeys(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load API keys");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    try {
      const res = await api.createApiKey({
        name: name.trim(),
        expires_in_days: expiresDays ? Number(expiresDays) : undefined,
      });
      setNewlyCreated(res);
      setName("");
      setCopied(false);
      pushToast("API key generated", "success", "Copy it now — it will not be shown again.");
      void load();
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : "Failed to create API key", "error");
    } finally {
      setCreating(false);
    }
  };

  const handleRevoke = async (key: ApiKeyItem) => {
    try {
      await api.revokeApiKey(key.id);
      pushToast("API key revoked", "success", key.name);
      void load();
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : "Failed to revoke API key", "error");
    }
  };

  const copyNewKey = async () => {
    if (!newlyCreated) return;
    await navigator.clipboard.writeText(newlyCreated.api_key);
    setCopied(true);
    pushToast("API key copied to clipboard", "success");
  };

  return (
    <div className="max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">API Key Management</h1>
        <p className="mt-1 text-sm text-slate-500">
          Authenticate programmatic requests using <code className="text-xs">X-API-Key</code>. Keys
          are HMAC-SHA256 hashed at rest and shown only once upon creation.
        </p>
      </div>

      {/* Create Key Form */}
      <form
        onSubmit={handleCreate}
        className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm flex flex-wrap items-end gap-4"
      >
        <div className="flex-1 min-w-[200px]">
          <label htmlFor="key-name" className="block text-sm font-medium text-slate-700">
            Key Name
          </label>
          <input
            id="key-name"
            type="text"
            required
            minLength={2}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="CI Pipeline / Backend Service"
            className="mt-1.5 block w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm"
          />
        </div>

        <div className="w-44">
          <label htmlFor="key-exp" className="block text-sm font-medium text-slate-700">
            Expiration
          </label>
          <select
            id="key-exp"
            value={expiresDays}
            onChange={(e) => setExpiresDays(e.target.value)}
            className="mt-1.5 block w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="30">30 days</option>
            <option value="90">90 days</option>
            <option value="365">1 year</option>
            <option value="">No expiration</option>
          </select>
        </div>

        <button
          type="submit"
          disabled={creating}
          className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
        >
          <Plus className="h-4 w-4" />
          Generate Key
        </button>
      </form>

      {/* One-time reveal banner */}
      {newlyCreated && (
        <div className="rounded-2xl border border-amber-300 bg-amber-50 p-5 shadow-sm">
          <div className="flex items-start gap-3">
            <ShieldAlert className="h-5 w-5 text-amber-600 shrink-0 mt-0.5" />
            <div className="flex-1 min-w-0">
              <h2 className="text-sm font-bold text-amber-950">
                Save your API key now — it will never be displayed again
              </h2>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <code className="rounded-lg bg-white border border-amber-200 px-3 py-1.5 text-xs font-mono text-slate-900 break-all">
                  {newlyCreated.api_key}
                </code>
                <button
                  type="button"
                  onClick={copyNewKey}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-amber-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-800"
                >
                  {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                  {copied ? "Copied" : "Copy"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Existing Keys */}
      {loading ? (
        <LoadingState label="Loading API keys..." />
      ) : error ? (
        <ErrorBanner message={error} onRetry={load} />
      ) : keys.length === 0 ? (
        <EmptyState
          icon={<KeyRound className="h-5 w-5" />}
          title="No API keys generated yet"
          description="Generate an API key above to authenticate automated scripts or services."
        />
      ) : (
        <div className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase text-slate-500">
              <tr>
                <th className="px-5 py-3.5">Name</th>
                <th className="px-5 py-3.5">Prefix</th>
                <th className="px-5 py-3.5">Status</th>
                <th className="px-5 py-3.5">Last Used</th>
                <th className="px-5 py-3.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {keys.map((k) => (
                <tr key={k.id}>
                  <td className="px-5 py-4 font-medium text-slate-900">{k.name}</td>
                  <td className="px-5 py-4 font-mono text-xs text-slate-600">{k.key_prefix}•••</td>
                  <td className="px-5 py-4">
                    {k.is_active ? (
                      <span className="inline-flex rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
                        Active
                      </span>
                    ) : (
                      <span className="inline-flex rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-500">
                        Revoked
                      </span>
                    )}
                  </td>
                  <td className="px-5 py-4 text-xs text-slate-500">
                    {k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "Never"}
                  </td>
                  <td className="px-5 py-4 text-right">
                    {k.is_active && (
                      <button
                        type="button"
                        onClick={() => handleRevoke(k)}
                        className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-semibold text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Revoke
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
