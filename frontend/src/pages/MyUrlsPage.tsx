import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  BarChart2,
  Copy,
  Edit3,
  ExternalLink,
  Link2,
  Plus,
  Power,
  Search,
  Trash2,
} from "lucide-react";
import { EmptyState } from "../components/EmptyState";
import { ErrorBanner, LoadingState } from "../components/LoadingState";
import { StatusBadge } from "../components/StatusBadge";
import { useToast } from "../context/ToastContext";
import { api, ApiError } from "../lib/api";
import type { PaginatedUrls, ShortUrl } from "../types/api";

export function MyUrlsPage() {
  const { pushToast } = useToast();
  const [data, setData] = useState<PaginatedUrls | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortOrder, setSortOrder] = useState("desc");
  const [page, setPage] = useState(1);

  const [editing, setEditing] = useState<ShortUrl | null>(null);
  const [editLongUrl, setEditLongUrl] = useState("");
  const [editTitle, setEditTitle] = useState("");
  const [editRedirectType, setEditRedirectType] = useState<301 | 302 | 307 | 308>(307);
  const [savingEdit, setSavingEdit] = useState(false);

  const [deleting, setDeleting] = useState<ShortUrl | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listUrls({
        page,
        page_size: 10,
        search: search.trim() || undefined,
        status: statusFilter,
        sort_by: sortBy,
        sort_order: sortOrder,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load URLs");
    } finally {
      setLoading(false);
    }
  }, [page, search, statusFilter, sortBy, sortOrder]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCopy = async (url: ShortUrl) => {
    await navigator.clipboard.writeText(url.short_url);
    pushToast("Short link copied", "success", url.short_url);
  };

  const handleToggleStatus = async (url: ShortUrl) => {
    try {
      await api.toggleUrlStatus(url.short_code, !url.is_active);
      pushToast(
        url.is_active ? "Link disabled" : "Link enabled",
        "success",
        `/${url.short_code}`
      );
      void load();
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : "Failed to update link status", "error");
    }
  };

  const openEdit = (url: ShortUrl) => {
    setEditing(url);
    setEditLongUrl(url.long_url);
    setEditTitle(url.title || "");
    setEditRedirectType(url.redirect_type);
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setSavingEdit(true);
    try {
      await api.updateUrl(editing.short_code, {
        long_url: editLongUrl.trim(),
        title: editTitle.trim(),
        redirect_type: editRedirectType,
      });
      pushToast("URL updated & cache invalidated", "success", `/${editing.short_code}`);
      setEditing(null);
      void load();
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : "Failed to update URL", "error");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDelete = async () => {
    if (!deleting) return;
    try {
      await api.deleteUrl(deleting.short_code);
      pushToast("URL deleted", "success", `/${deleting.short_code}`);
      setDeleting(null);
      void load();
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : "Failed to delete URL", "error");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">My URLs</h1>
          <p className="mt-1 text-sm text-slate-500">
            Search, filter, edit, enable/disable, and manage your shortened links.
          </p>
        </div>
        <Link
          to="/create"
          className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-700"
        >
          <Plus className="h-4 w-4" />
          New Short URL
        </Link>
      </div>

      {/* Filters Bar */}
      <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search by code, URL, or title..."
            className="w-full rounded-xl border border-slate-300 pl-9 pr-3.5 py-2 text-sm focus:border-brand-600 focus:outline-none"
          />
        </div>

        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
        >
          <option value="all">All Statuses</option>
          <option value="active">Active</option>
          <option value="disabled">Disabled</option>
          <option value="expired">Expired</option>
        </select>

        <select
          aria-label="Sort by field"
          value={`${sortBy}:${sortOrder}`}
          onChange={(e) => {
            const [sb, so] = e.target.value.split(":");
            setSortBy(sb);
            setSortOrder(so);
            setPage(1);
          }}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
        >
          <option value="created_at:desc">Newest first</option>
          <option value="created_at:asc">Oldest first</option>
          <option value="click_count:desc">Most clicks</option>
          <option value="click_count:asc">Fewest clicks</option>
          <option value="expires_at:asc">Expiring soonest</option>
        </select>
      </div>

      {loading ? (
        <LoadingState label="Loading your links..." />
      ) : error ? (
        <ErrorBanner message={error} onRetry={load} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={<Link2 className="h-5 w-5" />}
          title="No matching URLs found"
          description="Try clearing your filters or create a new shortened URL."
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
        <div className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3.5">Short Link</th>
                  <th className="px-5 py-3.5">Destination</th>
                  <th className="px-5 py-3.5">Status</th>
                  <th className="px-5 py-3.5">Clicks</th>
                  <th className="px-5 py-3.5">Created</th>
                  <th className="px-5 py-3.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50/70">
                    <td className="px-5 py-4 whitespace-nowrap">
                      <div className="flex items-center gap-2">
                        <Link
                          to={`/urls/${u.short_code}`}
                          className="font-mono font-semibold text-brand-600 hover:underline"
                        >
                          /{u.short_code}
                        </Link>
                        {u.is_custom_alias && (
                          <span className="rounded bg-brand-50 px-1.5 py-0.5 text-[10px] font-semibold text-brand-700">
                            ALIAS
                          </span>
                        )}
                      </div>
                      <span className="text-xs text-slate-400">HTTP {u.redirect_type}</span>
                    </td>
                    <td className="px-5 py-4 max-w-xs">
                      {u.title && (
                        <p className="truncate font-medium text-slate-900">{u.title}</p>
                      )}
                      <p className="truncate text-xs text-slate-500">{u.long_url}</p>
                    </td>
                    <td className="px-5 py-4 whitespace-nowrap">
                      <StatusBadge isActive={u.is_active} expiresAt={u.expires_at} />
                    </td>
                    <td className="px-5 py-4 whitespace-nowrap font-semibold text-slate-900">
                      {u.click_count.toLocaleString()}
                    </td>
                    <td className="px-5 py-4 whitespace-nowrap text-xs text-slate-500">
                      {new Date(u.created_at).toLocaleDateString()}
                    </td>
                    <td className="px-5 py-4 whitespace-nowrap text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => handleCopy(u)}
                          title="Copy short link"
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                        >
                          <Copy className="h-4 w-4" />
                        </button>
                        <a
                          href={u.short_url}
                          target="_blank"
                          rel="noreferrer"
                          title="Open short URL"
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                        >
                          <ExternalLink className="h-4 w-4" />
                        </a>
                        <Link
                          to={`/urls/${u.short_code}`}
                          title="Analytics & details"
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-brand-600"
                        >
                          <BarChart2 className="h-4 w-4" />
                        </Link>
                        <button
                          type="button"
                          onClick={() => openEdit(u)}
                          title="Edit URL"
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                        >
                          <Edit3 className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleToggleStatus(u)}
                          title={u.is_active ? "Disable link" : "Enable link"}
                          className={`rounded-lg p-1.5 hover:bg-slate-100 ${
                            u.is_active ? "text-emerald-600" : "text-slate-400"
                          }`}
                        >
                          <Power className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleting(u)}
                          title="Delete URL"
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="flex items-center justify-between border-t border-slate-200 px-5 py-3 text-xs text-slate-600">
            <span>
              Page {data.page} of {data.total_pages} ({data.total} total)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 font-medium disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= data.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 font-medium disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Edit Modal */}
      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl">
            <h2 className="text-lg font-bold text-slate-900">
              Edit /{editing.short_code}
            </h2>
            <form onSubmit={handleSaveEdit} className="mt-4 space-y-4">
              <div>
                <label className="block text-sm font-medium text-slate-700">Destination URL</label>
                <input
                  type="url"
                  required
                  value={editLongUrl}
                  onChange={(e) => setEditLongUrl(e.target.value)}
                  className="mt-1 block w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-slate-700">Title</label>
                <input
                  type="text"
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="mt-1 block w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-slate-700">Redirect Type</label>
                <select
                  value={editRedirectType}
                  onChange={(e) =>
                    setEditRedirectType(Number(e.target.value) as 301 | 302 | 307 | 308)
                  }
                  className="mt-1 block w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value={307}>307 Temporary</option>
                  <option value={302}>302 Found</option>
                  <option value={301}>301 Permanent</option>
                  <option value={308}>308 Permanent</option>
                </select>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditing(null)}
                  className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingEdit}
                  className="rounded-xl bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700 disabled:opacity-60"
                >
                  {savingEdit ? "Saving..." : "Save Changes"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Modal */}
      {deleting && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-xl">
            <h2 className="text-lg font-bold text-slate-900">Delete /{deleting.short_code}?</h2>
            <p className="mt-2 text-sm text-slate-600">
              This immediately invalidates the Redis cache and disables redirection for this link.
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeleting(null)}
                className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleDelete}
                className="rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700"
              >
                Delete Link
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
