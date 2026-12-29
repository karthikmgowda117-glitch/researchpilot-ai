import { useState, useEffect, useCallback } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { API } from "../config/api";
import { Loading, Empty, ErrorState } from "../components/states";

const STATUS_OPTIONS = [
  { value: "all", label: "All statuses" },
  { value: "queued", label: "Queued" },
  { value: "running", label: "Running" },
  { value: "completed", label: "Completed" },
  { value: "failed", label: "Failed" },
];

function formatDate(iso) {
  if (!iso) return "—";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return "—";
  return parsed.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function getBadgeStyle(status) {
  if (status === "completed") {
    return { className: "rp-badge rp-badge--completed" };
  }
  if (status === "failed") {
    return {
      className: "rp-badge",
      style: {
        background: "rgba(239, 68, 68, 0.12)",
        border: "1px solid rgba(239, 68, 68, 0.35)",
        color: "#b91c1c",
      },
    };
  }
  return { className: "rp-badge rp-badge--processing" };
}

export const History = () => {
  const { token } = useAuth();
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [statusFilter, setStatusFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [deleteError, setDeleteError] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);

  const fetchHistory = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      const url = `${API}/research?page=${page}&status=${encodeURIComponent(
        statusFilter
      )}&q=${encodeURIComponent(searchQuery)}`;
      const res = await fetch(url, { headers });
      if (!res.ok) {
        throw new Error(`Unable to load history (${res.status})`);
      }
      const data = await res.json();
      setItems(Array.isArray(data?.items) ? data.items : []);
      setTotal(Number(data?.total ?? 0));
      setTotalPages(Number(data?.total_pages ?? 0));
    } catch (err) {
      setError(err.message || "Failed to load research history.");
    } finally {
      setLoading(false);
    }
  }, [token, page, statusFilter, searchQuery]);

  useEffect(() => {
    fetchHistory();
  }, [fetchHistory]);

  const handleSearchChange = (e) => {
    setSearchQuery(e.target.value);
    setPage(1);
    setConfirmDeleteId(null);
  };

  const handleStatusChange = (e) => {
    setStatusFilter(e.target.value);
    setPage(1);
    setConfirmDeleteId(null);
  };

  const handleClearFilters = () => {
    setSearchQuery("");
    setStatusFilter("all");
    setPage(1);
    setConfirmDeleteId(null);
  };

  const handleConfirmDelete = async (sessionId) => {
    setDeleteError("");
    setDeletingId(sessionId);
    try {
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      const res = await fetch(`${API}/research/${sessionId}`, {
        method: "DELETE",
        headers,
      });
      if (!res.ok) {
        let detail = `Failed to delete session (${res.status})`;
        try {
          const payload = await res.json();
          if (payload?.detail) detail = payload.detail;
        } catch {
          // ignore non-JSON error body
        }
        throw new Error(detail);
      }
      setConfirmDeleteId(null);
      if (items.length === 1 && page > 1) {
        setPage((prev) => Math.max(1, prev - 1));
      } else {
        await fetchHistory();
      }
    } catch (err) {
      setDeleteError(err.message || "Could not delete session.");
    } finally {
      setDeletingId(null);
    }
  };

  const hasFilters = statusFilter !== "all" || searchQuery.trim() !== "";

  return (
    <div>
      <div
        className="rp-page-header"
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "flex-end",
          gap: "1rem",
        }}
      >
        <div>
          <div className="rp-eyebrow">Session Archive</div>
          <h1 className="rp-page-title">Research History</h1>
          <p className="rp-page-subtitle">
            Search, filter, open, or delete your saved research missions.
          </p>
        </div>
        <Link to="/research/new" className="rp-btn">
          New Research →
        </Link>
      </div>

      <div
        className="rp-card"
        style={{
          marginBottom: "1.25rem",
          display: "flex",
          flexWrap: "wrap",
          gap: "0.75rem",
          alignItems: "center",
        }}
      >
        <input
          type="search"
          aria-label="Search research topics"
          placeholder="Search topics..."
          value={searchQuery}
          onChange={handleSearchChange}
          style={{
            flex: "1 1 240px",
            minWidth: 0,
            padding: "0.58rem 0.85rem",
            borderRadius: 9,
            border: "1px solid var(--border-subtle)",
            background: "rgba(252, 249, 244, 0.92)",
            color: "var(--text-bright)",
            fontFamily: "var(--font-m)",
            fontSize: "0.82rem",
          }}
        />
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={handleStatusChange}
          style={{
            padding: "0.58rem 0.85rem",
            borderRadius: 9,
            border: "1px solid var(--border-subtle)",
            background: "rgba(252, 249, 244, 0.95)",
            color: "var(--text-bright)",
            fontFamily: "var(--font-m)",
            fontSize: "0.82rem",
          }}
        >
          {STATUS_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        {hasFilters && (
          <button type="button" onClick={handleClearFilters} className="rp-btn-ghost">
            Clear Filters
          </button>
        )}
      </div>

      {deleteError && (
        <div
          role="alert"
          className="rp-card"
          style={{
            marginBottom: "1rem",
            borderColor: "rgba(239,68,68,0.35)",
            color: "#b91c1c",
            fontSize: "0.8rem",
            fontFamily: "var(--font-m)",
          }}
        >
          {deleteError}
        </div>
      )}

      {loading ? (
        <Loading label="Loading research history..." />
      ) : error ? (
        <ErrorState
          title="Could not load history"
          message={error}
          onRetry={fetchHistory}
        />
      ) : items.length === 0 ? (
        hasFilters ? (
          <Empty
            title="No matching research sessions"
            description="No saved sessions match your current search query or status filter."
            actionLabel="Clear Filters"
            onAction={handleClearFilters}
          />
        ) : (
          <Empty
            title="No research history yet"
            description="Once you run a research query, your saved sessions will appear here."
            actionLabel="Start New Research"
            actionTo="/research/new"
          />
        )
      ) : (
        <>
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            {items.map((session) => {
              const badge = getBadgeStyle(session.status);
              const isRunning = session.status === "running";
              const isConfirming = confirmDeleteId === session.id;
              const isDeleting = deletingId === session.id;

              return (
                <article
                  key={session.id}
                  className="rp-card"
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    gap: "0.75rem",
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      flexWrap: "wrap",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: "1rem",
                    }}
                  >
                    <div style={{ minWidth: 0, flex: "1 1 260px" }}>
                      <div
                        style={{
                          fontSize: "0.92rem",
                          fontWeight: 600,
                          marginBottom: "0.45rem",
                          lineHeight: 1.4,
                          color: "var(--text-bright)",
                        }}
                      >
                        {session.topic}
                      </div>
                      <div
                        style={{
                          display: "flex",
                          flexWrap: "wrap",
                          alignItems: "center",
                          gap: "0.85rem",
                          fontSize: "0.7rem",
                          color: "var(--text-muted)",
                          fontFamily: "var(--font-m)",
                        }}
                      >
                        <span className={badge.className} style={badge.style}>
                          {session.status || "queued"}
                        </span>
                        <span>{formatDate(session.created_at)}</span>
                        <span>{session.time_taken || "—"}</span>
                        {session.current_agent && <span>Agent: {session.current_agent}</span>}
                      </div>
                    </div>

                    <div style={{ display: "flex", flexWrap: "wrap", gap: "0.55rem" }}>
                      <Link to={`/workspace/${session.id}`} className="rp-btn-ghost">
                        Open in Workspace
                      </Link>
                      <button
                        type="button"
                        onClick={() => {
                          setDeleteError("");
                          setConfirmDeleteId(session.id);
                        }}
                        disabled={isRunning || isDeleting}
                        title={
                          isRunning
                            ? "Running sessions cannot be deleted"
                            : "Delete research session"
                        }
                        className="rp-btn-danger"
                      >
                        {isDeleting ? "Deleting..." : "Delete"}
                      </button>
                    </div>
                  </div>

                  {isConfirming && (
                    <div
                      role="region"
                      aria-label={`Confirm deletion of ${session.topic}`}
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: "0.75rem",
                        padding: "0.65rem 0.85rem",
                        borderRadius: 10,
                        border: "1px solid rgba(239, 68, 68, 0.35)",
                        background: "rgba(239, 68, 68, 0.08)",
                        fontSize: "0.78rem",
                        fontFamily: "var(--font-m)",
                      }}
                    >
                      <span style={{ color: "#991b1b" }}>
                        Delete this session and all associated sources, hypotheses, and reports?
                      </span>
                      <div style={{ display: "flex", gap: "0.5rem" }}>
                        <button
                          type="button"
                          onClick={() => handleConfirmDelete(session.id)}
                          disabled={isDeleting}
                          className="rp-btn-danger"
                        >
                          {isDeleting ? "Deleting..." : "Confirm Delete"}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          disabled={isDeleting}
                          className="rp-btn-ghost"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>

          <div
            style={{
              marginTop: "1.25rem",
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "space-between",
              alignItems: "center",
              gap: "0.75rem",
              fontFamily: "var(--font-m)",
              fontSize: "0.78rem",
              color: "var(--text-muted)",
            }}
          >
            <span>
              Page {page} of {Math.max(1, totalPages)} ({total} total)
            </span>
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <button
                type="button"
                className="rp-btn-ghost"
                onClick={() => setPage((prev) => Math.max(1, prev - 1))}
                disabled={page <= 1}
              >
                Previous
              </button>
              <button
                type="button"
                className="rp-btn-ghost"
                onClick={() => setPage((prev) => prev + 1)}
                disabled={page >= totalPages}
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
};

export default History;
