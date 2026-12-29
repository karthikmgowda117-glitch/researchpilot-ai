import { useState, useEffect, useCallback } from "react";
import { Link, useParams } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { API } from "../config/api";
import { Loading, Empty, ErrorState } from "../components/states";
import {
  ReportEditor,
  SourcesTab,
  FindingsTab,
  HypothesesTab,
  ActivityTab,
} from "../features/workspace";

const WORKSPACE_TABS = [
  { id: "report", label: "Report Editor" },
  { id: "sources", label: "Sources & Papers" },
  { id: "findings", label: "Findings & Gaps" },
  { id: "hypotheses", label: "Hypotheses" },
  { id: "activity", label: "Agent Activity" },
];

function normalizeSession(raw) {
  if (!raw || typeof raw !== "object") return null;
  return {
    id: raw.id,
    topic: raw.topic || raw.query || "Untitled Research",
    query: raw.query || raw.topic || "Untitled Research",
    status: raw.status || "queued",
    agents: raw.agents ?? 5,
    papers: raw.papers ?? raw.papers_count ?? 0,
    time: raw.time || raw.time_taken || "—",
    date: raw.date || (raw.created_at ? String(raw.created_at).slice(0, 16).replace("T", " ") : ""),
    report: raw.report ?? raw.ai_analysis ?? null,
  };
}

function normalizeList(payload, key, itemPredicate) {
  let rawList = [];
  if (Array.isArray(payload)) {
    rawList = payload;
  } else if (payload && Array.isArray(payload[key])) {
    rawList = payload[key];
  }
  return itemPredicate ? rawList.filter(itemPredicate) : rawList;
}

export const Workspace = () => {
  const { sessionId } = useParams();
  const { token } = useAuth();

  const [activeTab, setActiveTab] = useState("report");
  const [activeSession, setActiveSession] = useState(null);
  const [notFound, setNotFound] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [report, setReport] = useState(null);
  const [sources, setSources] = useState([]);
  const [findings, setFindings] = useState([]);
  const [hypotheses, setHypotheses] = useState([]);
  const [versions, setVersions] = useState([]);
  const [loadingVersions, setLoadingVersions] = useState(false);

  const refreshVersions = useCallback(
    async (targetId) => {
      const sid = targetId ?? activeSession?.id;
      if (!sid) return;
      setLoadingVersions(true);
      try {
        const res = await fetch(`${API}/research/${sid}/report/versions`, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        });
        if (!res.ok) {
          setVersions([]);
          return;
        }
        const data = await res.json();
        setVersions(
          normalizeList(data, "versions", (v) => v && typeof v === "object" && "version_no" in v)
        );
      } catch {
        setVersions([]);
      } finally {
        setLoadingVersions(false);
      }
    },
    [activeSession?.id, token]
  );

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError("");
    setNotFound(false);

    try {
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      let resolvedSession = null;

      if (sessionId) {
        const res = await fetch(`${API}/research/${sessionId}`, { headers });
        if (res.status === 404) {
          setActiveSession(null);
          setNotFound(true);
          setLoading(false);
          return;
        }
        if (!res.ok) {
          throw new Error(`Unable to load workspace (${res.status})`);
        }
        const data = await res.json();
        if (Array.isArray(data)) {
          const found = data.find((s) => String(s.id) === String(sessionId));
          resolvedSession = normalizeSession(found);
          if (!resolvedSession) {
            setActiveSession(null);
            setNotFound(true);
            setLoading(false);
            return;
          }
        } else {
          resolvedSession = normalizeSession(data);
        }
      } else {
        const res = await fetch(`${API}/api/v1/sessions`, { headers });
        if (!res.ok) {
          throw new Error(`Unable to load workspace (${res.status})`);
        }
        const list = await res.json();
        const sessions = Array.isArray(list) ? list : [];
        const completed = sessions.find((s) => s.status === "completed") || null;
        resolvedSession = normalizeSession(completed);
      }

      setActiveSession(resolvedSession);
      if (!resolvedSession) {
        setReport(null);
        setSources([]);
        setFindings([]);
        setHypotheses([]);
        setVersions([]);
        setLoading(false);
        return;
      }

      const sid = resolvedSession.id;
      const [reportRes, sourcesRes, findingsRes, hypothesesRes, versionsRes] =
        await Promise.allSettled([
          fetch(`${API}/research/${sid}/report`, { headers }),
          fetch(`${API}/research/${sid}/sources`, { headers }),
          fetch(`${API}/research/${sid}/findings`, { headers }),
          fetch(`${API}/research/${sid}/hypotheses`, { headers }),
          fetch(`${API}/research/${sid}/report/versions`, { headers }),
        ]);

      let nextReport = null;
      if (reportRes.status === "fulfilled" && reportRes.value.ok) {
        const reportData = await reportRes.value.json().catch(() => null);
        if (
          reportData &&
          !Array.isArray(reportData) &&
          typeof reportData.original_markdown === "string"
        ) {
          nextReport = reportData;
        }
      }
      if (!nextReport && resolvedSession.report) {
        nextReport = {
          original_markdown: resolvedSession.report,
          draft_doc: null,
          revision: 0,
          updated_at: null,
          isLegacyFallback: true,
        };
      }
      setReport(nextReport);

      if (sourcesRes.status === "fulfilled" && sourcesRes.value.ok) {
        const srcData = await sourcesRes.value.json().catch(() => []);
        setSources(
          normalizeList(srcData, "sources", (s) => s && typeof s === "object" && "source_key" in s)
        );
      } else {
        setSources([]);
      }

      if (findingsRes.status === "fulfilled" && findingsRes.value.ok) {
        const findData = await findingsRes.value.json().catch(() => []);
        setFindings(
          normalizeList(
            findData,
            "findings",
            (f) => f && typeof f === "object" && "kind" in f && "statement" in f
          )
        );
      } else {
        setFindings([]);
      }

      if (hypothesesRes.status === "fulfilled" && hypothesesRes.value.ok) {
        const hypData = await hypothesesRes.value.json().catch(() => []);
        setHypotheses(
          normalizeList(
            hypData,
            "hypotheses",
            (h) => h && typeof h === "object" && "statement" in h && !("kind" in h)
          )
        );
      } else {
        setHypotheses([]);
      }

      if (versionsRes.status === "fulfilled" && versionsRes.value.ok) {
        const verData = await versionsRes.value.json().catch(() => []);
        setVersions(
          normalizeList(
            verData,
            "versions",
            (v) => v && typeof v === "object" && "version_no" in v
          )
        );
      } else {
        setVersions([]);
      }
    } catch (err) {
      setError(err?.message || "Failed to load research workspace.");
    } finally {
      setLoading(false);
    }
  }, [sessionId, token]);

  useEffect(() => {
    setActiveTab("report");
    loadWorkspace();
  }, [loadWorkspace]);

  const tabCounts = {
    sources: sources.length,
    findings: findings.length,
    hypotheses: hypotheses.length,
  };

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
          <div className="rp-eyebrow">Research Workspace</div>
          <h1 className="rp-page-title">
            {sessionId ? `Session #${sessionId}` : "Latest Research Brief"}
          </h1>
          <p className="rp-page-subtitle">
            Edit report drafts, verify cited sources, inspect findings & hypotheses, and review agent activity.
          </p>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.6rem" }}>
          <Link to="/history" className="rp-btn-ghost">
            All Sessions
          </Link>
          <Link to="/research/new" className="rp-btn">
            New Research →
          </Link>
        </div>
      </div>

      {loading ? (
        <Loading label="Loading research workspace..." />
      ) : error ? (
        <ErrorState
          title="Could not load workspace"
          message={error}
          onRetry={loadWorkspace}
        />
      ) : !activeSession || notFound ? (
        sessionId ? (
          <Empty
            title="Research session not found"
            description="This session does not exist or may have been deleted."
            actionLabel="Back to Research History"
            actionTo="/history"
          />
        ) : (
          <Empty
            title="No completed research briefs yet"
            description="Complete a research mission to inspect its full synthesized brief here."
            actionLabel="Start New Research"
            actionTo="/research/new"
          />
        )
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "1.15rem" }}>
          <div className="rp-card">
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                justifyContent: "space-between",
                alignItems: "flex-start",
                gap: "0.85rem",
                marginBottom: "0.85rem",
              }}
            >
              <h2
                style={{
                  fontSize: "1.15rem",
                  fontWeight: 700,
                  lineHeight: 1.35,
                  color: "var(--text-bright)",
                  flex: "1 1 240px",
                }}
              >
                {activeSession.query}
              </h2>
              <span
                className={`rp-badge ${
                  activeSession.status === "completed"
                    ? "rp-badge--completed"
                    : activeSession.status === "failed"
                      ? "rp-badge--gap"
                      : "rp-badge--processing"
                }`}
              >
                {activeSession.status}
              </span>
            </div>

            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                gap: "1.1rem",
                fontSize: "0.72rem",
                color: "var(--text-muted)",
                fontFamily: "var(--font-m)",
              }}
            >
              <span>Session ID: {activeSession.id}</span>
              <span>Agents: {activeSession.agents}</span>
              <span>Sources: {sources.length || activeSession.papers}</span>
              <span>Duration: {activeSession.time}</span>
              {activeSession.date && <span>Date: {activeSession.date}</span>}
            </div>
          </div>

          <div className="rp-ws-tabs" role="tablist" aria-label="Workspace views">
            {WORKSPACE_TABS.map((tab) => {
              const isSelected = activeTab === tab.id;
              const count = tabCounts[tab.id];
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  className={`rp-ws-tab${isSelected ? " rp-ws-tab--active" : ""}`}
                  onClick={() => setActiveTab(tab.id)}
                >
                  <span>{tab.label}</span>
                  {typeof count === "number" && (
                    <span className="rp-ws-tab-count">{count}</span>
                  )}
                </button>
              );
            })}
          </div>

          <div role="tabpanel" aria-label={WORKSPACE_TABS.find((t) => t.id === activeTab)?.label}>
            {activeTab === "report" && (
              report ? (
                <ReportEditor
                  key={`${activeSession.id}-${report.isLegacyFallback ? "legacy" : "db"}`}
                  sessionId={activeSession.id}
                  token={token}
                  report={report}
                  sources={sources}
                  versions={versions}
                  loadingVersions={loadingVersions}
                  onVersionsRefresh={() => refreshVersions(activeSession.id)}
                  onReportReloaded={(latest) => setReport(latest)}
                />
              ) : (
                <Empty
                  title="Report not available yet"
                  description="This research session has not produced a final synthesized report yet."
                  actionLabel="Run New Research"
                  actionTo="/research/new"
                />
              )
            )}

            {activeTab === "sources" && <SourcesTab sources={sources} />}
            {activeTab === "findings" && <FindingsTab findings={findings} />}
            {activeTab === "hypotheses" && <HypothesesTab hypotheses={hypotheses} />}
            {activeTab === "activity" && (
              <ActivityTab sessionId={activeSession.id} token={token} />
            )}
          </div>
        </div>
      )}
    </div>
  );
};

export default Workspace;
