import { useState, useEffect, useCallback, useMemo } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { API } from "../config/api";
import { Loading, Empty, ErrorState } from "../components/states";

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
        color: "#fca5a5",
      },
    };
  }
  return { className: "rp-badge rp-badge--processing" };
}

export const Dashboard = () => {
  const { user, token } = useAuth();
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const fetchSummary = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      const res = await fetch(`${API}/dashboard/summary`, { headers });
      if (!res.ok) {
        throw new Error(`Unable to load dashboard summary (${res.status})`);
      }
      const data = await res.json();
      setSummary({
        sessions: Number(data?.sessions ?? 0),
        reports: Number(data?.reports ?? 0),
        sources: Number(data?.sources ?? 0),
        hypotheses: Number(data?.hypotheses ?? 0),
        recent: Array.isArray(data?.recent) ? data.recent : [],
        running: data?.running || null,
      });
    } catch (err) {
      setError(err.message || "Failed to fetch dashboard summary.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    fetchSummary();
  }, [fetchSummary]);

  const stats = useMemo(() => {
    if (!summary) return [];
    return [
      { label: "Sessions", value: String(summary.sessions), icon: "◎", color: "#6366f1" },
      { label: "Reports", value: String(summary.reports), icon: "◈", color: "#8b5cf6" },
      { label: "Sources", value: String(summary.sources), icon: "✦", color: "#e879f9" },
      { label: "Hypotheses", value: String(summary.hypotheses), icon: "⬢", color: "#a78bfa" },
    ];
  }, [summary]);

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
          <div className="rp-eyebrow">Research Intelligence Dashboard</div>
          <h1 className="rp-page-title">
            Welcome back,{" "}
            <span className="shimmer-text">{user?.name || "Researcher"}</span>
          </h1>
          <p className="rp-page-subtitle">
            Monitor your autonomous 5-agent research sessions and recent briefs.
          </p>
        </div>
        <Link to="/research/new" className="rp-btn">
          New Research →
        </Link>
      </div>

      {loading ? (
        <Loading label="Loading dashboard summary..." />
      ) : error ? (
        <ErrorState
          title="Could not load dashboard"
          message={error}
          onRetry={fetchSummary}
        />
      ) : !summary || summary.sessions === 0 ? (
        <Empty
          title="No research briefs yet"
          description="Launch your first 5-agent autonomous research mission to generate a structured brief."
          actionLabel="Start New Research"
          actionTo="/research/new"
        />
      ) : (
        <>
          {summary.running && (
            <section
              aria-label="Running research session"
              className="rp-card"
              style={{
                marginBottom: "1.5rem",
                borderColor: "rgba(99, 102, 241, 0.45)",
                background:
                  "linear-gradient(135deg, rgba(99, 102, 241, 0.14), rgba(124, 58, 237, 0.08))",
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
                    fontSize: "0.7rem",
                    fontFamily: "var(--font-m)",
                    textTransform: "uppercase",
                    letterSpacing: "0.1em",
                    color: "var(--lavender)",
                    marginBottom: "0.3rem",
                  }}
                >
                  Active Research Running
                  {summary.running.current_agent
                    ? ` · ${summary.running.current_agent} Agent`
                    : ""}
                </div>
                <div
                  style={{
                    fontSize: "0.95rem",
                    fontWeight: 700,
                    color: "var(--text-bright)",
                    lineHeight: 1.4,
                  }}
                >
                  {summary.running.topic}
                </div>
              </div>
              <Link
                to={`/research/new?session_id=${summary.running.id}`}
                className="rp-btn"
              >
                View Live Progress →
              </Link>
            </section>
          )}

          <div className="rp-stats-grid">
            {stats.map((stat) => (
              <div key={stat.label} className="rp-card">
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    marginBottom: "0.75rem",
                  }}
                >
                  <span style={{ fontSize: 18, color: stat.color }} aria-hidden="true">
                    {stat.icon}
                  </span>
                  <span
                    style={{
                      width: 8,
                      height: 8,
                      borderRadius: "50%",
                      background: stat.color,
                    }}
                  />
                </div>
                <div
                  style={{
                    fontSize: "1.75rem",
                    fontWeight: 800,
                    letterSpacing: "-0.02em",
                    marginBottom: 4,
                  }}
                >
                  {stat.value}
                </div>
                <div
                  style={{
                    fontSize: "0.72rem",
                    color: "var(--text-muted)",
                    fontFamily: "var(--font-m)",
                  }}
                >
                  {stat.label}
                </div>
              </div>
            ))}
          </div>

          <section aria-labelledby="recent-briefs-heading">
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                marginBottom: "1rem",
                gap: "0.75rem",
              }}
            >
              <h2 id="recent-briefs-heading" style={{ fontSize: "1rem", fontWeight: 700 }}>
                Recent Research Briefs
              </h2>
              <Link
                to="/history"
                style={{
                  fontSize: "0.75rem",
                  color: "var(--lavender)",
                  fontFamily: "var(--font-m)",
                  textDecoration: "none",
                }}
              >
                View all →
              </Link>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
              {summary.recent.map((brief) => {
                const badge = getBadgeStyle(brief.status);
                return (
                  <Link
                    key={brief.id}
                    to={`/workspace/${brief.id}`}
                    className="rp-card"
                    style={{
                      textDecoration: "none",
                      color: "inherit",
                      display: "flex",
                      flexWrap: "wrap",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: "0.85rem",
                    }}
                  >
                    <div style={{ minWidth: 0, flex: "1 1 240px" }}>
                      <div
                        style={{
                          fontSize: "0.9rem",
                          fontWeight: 600,
                          marginBottom: "0.4rem",
                          lineHeight: 1.4,
                          color: "var(--text-bright)",
                        }}
                      >
                        {brief.topic}
                      </div>
                      <div
                        style={{
                          display: "flex",
                          flexWrap: "wrap",
                          gap: "0.9rem",
                          fontSize: "0.68rem",
                          color: "var(--text-muted)",
                          fontFamily: "var(--font-m)",
                        }}
                      >
                        <span>{brief.time_taken || "—"}</span>
                        <span>{formatDate(brief.created_at)}</span>
                        {brief.current_agent && <span>Agent: {brief.current_agent}</span>}
                      </div>
                    </div>
                    <span className={badge.className} style={badge.style}>
                      {brief.status || "queued"}
                    </span>
                  </Link>
                );
              })}
            </div>
          </section>
        </>
      )}
    </div>
  );
};

export default Dashboard;
