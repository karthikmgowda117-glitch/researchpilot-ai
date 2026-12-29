import { useState, useRef, useEffect, useCallback } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { motion as Motion } from "framer-motion";
import { useAuth } from "../context/useAuth";
import { API, RESEARCH_AGENTS } from "../config/api";

const MAX_RECONNECT_ATTEMPTS = 5;
const BASE_RETRY_DELAY_MS = 500;

function parseSseFrame(rawFrame) {
  const lines = rawFrame.split("\n");
  let eventId = null;
  const dataLines = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("id:")) {
      const parsed = Number.parseInt(line.slice(3).trim(), 10);
      if (!Number.isNaN(parsed)) {
        eventId = parsed;
      }
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trimStart());
    }
  }

  if (dataLines.length === 0) return null;
  try {
    const payload = JSON.parse(dataLines.join("\n"));
    if (eventId !== null && payload && payload.seq === undefined) {
      payload.seq = eventId;
    }
    return payload;
  } catch {
    return null;
  }
}

export const NewResearch = () => {
  const { token } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialSessionParam = searchParams.get("session_id");

  const [query, setQuery] = useState("");
  const [sessionId, setSessionId] = useState(() =>
    initialSessionParam ? Number.parseInt(initialSessionParam, 10) || null : null
  );
  const [sessionStatus, setSessionStatus] = useState("idle");
  const [generating, setGenerating] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [agentUpdates, setAgentUpdates] = useState([]);
  const [errorMsg, setErrorMsg] = useState("");
  const [attachments, setAttachments] = useState([]);

  const fileInputRef = useRef(null);
  const abortRef = useRef(null);
  const reconnectTimerRef = useRef(null);
  const lastSeqRef = useRef(0);
  const mountedRef = useRef(true);

  const stopStreaming = useCallback(() => {
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
  }, []);

  const appendEvent = useCallback((evt) => {
    if (!evt) return;
    if (typeof evt.seq === "number" && evt.seq > lastSeqRef.current) {
      lastSeqRef.current = evt.seq;
    }
    setAgentUpdates((prev) => {
      if (typeof evt.seq === "number" && prev.some((item) => item.seq === evt.seq)) {
        return prev;
      }
      return [...prev, evt];
    });
  }, []);

  const streamEvents = useCallback(
    async (targetSessionId, attempt = 0) => {
      if (!token || !targetSessionId || !mountedRef.current) return;

      if (abortRef.current) {
        abortRef.current.abort();
      }
      const controller = new AbortController();
      abortRef.current = controller;

      const headers = {
        Authorization: `Bearer ${token}`,
      };
      if (lastSeqRef.current > 0) {
        headers["Last-Event-ID"] = String(lastSeqRef.current);
      }

      let sawTerminal = false;

      try {
        const res = await fetch(`${API}/research/${targetSessionId}/events`, {
          method: "GET",
          headers,
          signal: controller.signal,
        });

        if (!res.ok) {
          throw new Error(`Event stream error (${res.status})`);
        }
        if (!res.body || typeof res.body.getReader !== "function") {
          throw new Error("ReadableStream not supported by response");
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
          let sepIdx = buffer.indexOf("\n\n");
          while (sepIdx !== -1) {
            const rawFrame = buffer.slice(0, sepIdx);
            buffer = buffer.slice(sepIdx + 2);
            const parsed = parseSseFrame(rawFrame);
            if (parsed) {
              appendEvent(parsed);
              if (parsed.status === "failed") {
                sawTerminal = true;
                setSessionStatus("failed");
                setErrorMsg(parsed.message || "Research workflow failed.");
                setGenerating(false);
              } else if (parsed.agent === "Synthesis" && parsed.status === "completed") {
                sawTerminal = true;
                setSessionStatus("completed");
                setGenerating(false);
              }
            }
            sepIdx = buffer.indexOf("\n\n");
          }
        }

        if (buffer.trim()) {
          const trailing = parseSseFrame(buffer);
          if (trailing) {
            appendEvent(trailing);
            if (trailing.status === "failed") {
              sawTerminal = true;
              setSessionStatus("failed");
              setErrorMsg(trailing.message || "Research workflow failed.");
              setGenerating(false);
            } else if (trailing.agent === "Synthesis" && trailing.status === "completed") {
              sawTerminal = true;
              setSessionStatus("completed");
              setGenerating(false);
            }
          }
        }

        if (!sawTerminal && !controller.signal.aborted && mountedRef.current) {
          if (attempt < MAX_RECONNECT_ATTEMPTS) {
            const delay = Math.min(4000, BASE_RETRY_DELAY_MS * 2 ** attempt);
            reconnectTimerRef.current = setTimeout(() => {
              if (mountedRef.current) {
                streamEvents(targetSessionId, attempt + 1);
              }
            }, delay);
          } else {
            setGenerating(false);
            setErrorMsg("Lost connection to research stream.");
          }
        }
      } catch (err) {
        if (controller.signal.aborted || !mountedRef.current) return;
        if (attempt < MAX_RECONNECT_ATTEMPTS) {
          const delay = Math.min(4000, BASE_RETRY_DELAY_MS * 2 ** attempt);
          reconnectTimerRef.current = setTimeout(() => {
            if (mountedRef.current) {
              streamEvents(targetSessionId, attempt + 1);
            }
          }, delay);
        } else {
          setGenerating(false);
          setSessionStatus("failed");
          setErrorMsg(err?.message || "Failed to stream research updates.");
        }
      }
    },
    [token, appendEvent]
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopStreaming();
    };
  }, [stopStreaming]);

  useEffect(() => {
    if (!initialSessionParam || !token) return;
    const parsedId = Number.parseInt(initialSessionParam, 10);
    if (!parsedId) return;

    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(`${API}/research/${parsedId}`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!res.ok || cancelled) return;
        const data = await res.json();
        if (cancelled) return;

        setSessionId(data.id);
        setSessionStatus(data.status);
        if (data.topic) {
          setQuery((prev) => prev || data.topic);
        }
        if (data.status === "failed") {
          setErrorMsg(data.error || "Research workflow failed.");
          setGenerating(false);
          streamEvents(data.id, 0);
        } else if (data.status === "completed") {
          setGenerating(false);
          streamEvents(data.id, 0);
        } else {
          setGenerating(true);
          streamEvents(data.id, 0);
        }
      } catch {
        // Ignore resume lookup error; user can start a new session
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [initialSessionParam, token, streamEvents]);

  const handleFilesSelected = async (fileList) => {
    if (!fileList || !token) return;
    const files = Array.from(fileList);
    for (const file of files) {
      const localId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      setAttachments((prev) => [
        ...prev,
        {
          localId,
          id: null,
          filename: file.name,
          mimeType: file.type,
          size: file.size,
          status: "uploading",
          error: "",
        },
      ]);

      try {
        const formData = new FormData();
        formData.append("file", file);
        const res = await fetch(`${API}/research/attachments`, {
          method: "POST",
          headers: {
            Authorization: `Bearer ${token}`,
          },
          body: formData,
        });
        const body = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(body.detail || `Upload failed (${res.status})`);
        }
        setAttachments((prev) =>
          prev.map((item) =>
            item.localId === localId
              ? { ...item, id: body.id, status: "ready", mimeType: body.mime_type || item.mimeType }
              : item
          )
        );
      } catch (err) {
        setAttachments((prev) =>
          prev.map((item) =>
            item.localId === localId
              ? { ...item, status: "error", error: err?.message || "Upload failed" }
              : item
          )
        );
      }
    }
  };

  const removeAttachment = (localId) => {
    setAttachments((prev) => prev.filter((item) => item.localId !== localId));
  };

  const handleGenerate = async () => {
    const trimmed = query.trim();
    const stillUploading = attachments.some((a) => a.status === "uploading");
    if (!trimmed || generating || stillUploading || !token) return;

    stopStreaming();
    lastSeqRef.current = 0;
    setGenerating(true);
    setErrorMsg("");
    setAgentUpdates([]);
    setSessionStatus("queued");

    const uploadIds = attachments
      .filter((a) => a.status === "ready" && typeof a.id === "number")
      .map((a) => a.id);

    const payload = uploadIds.length > 0
      ? { topic: trimmed, upload_ids: uploadIds }
      : { topic: trimmed };

    try {
      const res = await fetch(`${API}/research`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || `Failed to start research (${res.status})`);
      }

      const { session_id: newSessionId } = await res.json();
      setSessionId(newSessionId);
      setSearchParams({ session_id: String(newSessionId) }, { replace: true });
      streamEvents(newSessionId, 0);
    } catch (err) {
      setGenerating(false);
      setSessionStatus("failed");
      setErrorMsg(err?.message || "Could not start research session.");
    }
  };

  const handleRetry = async () => {
    if (!sessionId || retrying || !token) return;
    stopStreaming();
    setRetrying(true);
    setErrorMsg("");

    try {
      const res = await fetch(`${API}/research/${sessionId}/retry`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
        },
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || `Failed to retry session (${res.status})`);
      }
      lastSeqRef.current = 0;
      setAgentUpdates([]);
      setSessionStatus("queued");
      setGenerating(true);
      streamEvents(sessionId, 0);
    } catch (err) {
      setErrorMsg(err?.message || "Retry request failed.");
    } finally {
      setRetrying(false);
    }
  };

  return (
    <div>
      <div className="rp-page-header">
        <div className="rp-eyebrow">5-Agent Research Pipeline</div>
        <h1 className="rp-page-title">New Research Mission</h1>
        <p className="rp-page-subtitle">
          Enter a question and optionally attach files, PDFs, or images to run Planner, Search (Tavily + arXiv), Analysis, Hypothesis, and Synthesis.
        </p>
      </div>

      <div className="rp-query-bar" style={{ marginBottom: "0.75rem" }}>
        <span
          aria-hidden="true"
          style={{ color: "rgba(99,102,241,0.7)", fontSize: 18, display: "flex", alignItems: "center" }}
        >
          ◎
        </span>
        <input
          aria-label="Research question"
          className="rp-query-input"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && handleGenerate()}
          placeholder="Ask a research question — e.g., 'What are the mechanisms of CRISPR off-target editing?'"
        />
        <button
          type="button"
          onClick={handleGenerate}
          disabled={!query.trim() || generating}
          className={`rp-btn${query.trim() && !generating ? " shimmer-btn" : ""}`}
        >
          {generating ? (
            <span style={{ display: "flex", alignItems: "center", gap: 7 }}>
              <svg
                width="13"
                height="13"
                viewBox="0 0 44 44"
                aria-hidden="true"
                style={{ animation: "rotateSpin 0.8s linear infinite" }}
              >
                <circle cx="22" cy="22" r="18" fill="none" stroke="rgba(255,255,255,0.35)" strokeWidth="4" />
                <circle
                  cx="22"
                  cy="22"
                  r="18"
                  fill="none"
                  stroke="#fff"
                  strokeWidth="4"
                  strokeDasharray="110"
                  strokeDashoffset="78"
                  strokeLinecap="round"
                />
              </svg>
              Generating...
            </span>
          ) : (
            "Generate Brief →"
          )}
        </button>
      </div>

      <div style={{ marginBottom: "1.5rem", display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.6rem" }}>
        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept=".pdf,.txt,.md,.markdown,.csv,.json,.png,.jpg,.jpeg,.webp"
          style={{ display: "none" }}
          onChange={(e) => {
            if (e.target.files?.length) {
              handleFilesSelected(e.target.files);
              e.target.value = "";
            }
          }}
        />
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          disabled={generating}
          className="rp-btn-secondary"
          style={{ padding: "0.45rem 0.85rem", fontSize: "0.78rem" }}
        >
          + Attach PDF, File, or Image
        </button>
        <span style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
          PDF, TXT, MD, CSV, JSON, PNG, JPG, WEBP (max 10 MB)
        </span>
        {attachments.map((att) => (
          <span
            key={att.localId}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "0.3rem 0.65rem",
              borderRadius: 999,
              fontSize: "0.75rem",
              border: `1px solid ${att.status === "error" ? "rgba(220,38,38,0.4)" : "rgba(79,70,229,0.22)"}`,
              background: att.status === "error" ? "rgba(220,38,38,0.08)" : "rgba(79,70,229,0.08)",
              color: att.status === "error" ? "#b91c1c" : "var(--text-primary)",
            }}
          >
            <span>{att.status === "uploading" ? "⏳" : att.status === "error" ? "⚠" : "📎"}</span>
            <span>{att.filename}</span>
            {att.error && <span style={{ fontSize: "0.7rem" }}>({att.error})</span>}
            <button
              type="button"
              aria-label={`Remove ${att.filename}`}
              onClick={() => removeAttachment(att.localId)}
              style={{
                background: "none",
                border: "none",
                cursor: "pointer",
                color: "inherit",
                fontWeight: 700,
                padding: "0 2px",
              }}
            >
              ×
            </button>
          </span>
        ))}
      </div>

      {generating && (
        <Motion.div
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          style={{
            marginBottom: "1.5rem",
            padding: "1rem 1.2rem",
            background: "rgba(99,102,241,0.06)",
            border: "1px solid rgba(99,102,241,0.2)",
            borderRadius: 11,
          }}
        >
          <div style={{ display: "flex", gap: "1.25rem", overflowX: "auto", paddingBottom: 4 }}>
            {RESEARCH_AGENTS.map((agent, i) => (
              <div
                key={agent.id}
                style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}
              >
                <Motion.div
                  animate={{ opacity: [0.4, 1, 0.4] }}
                  transition={{ duration: 1.2 + i * 0.2, repeat: Infinity, delay: i * 0.3 }}
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: "50%",
                    background: agent.color,
                    boxShadow: `0 0 8px ${agent.color}`,
                  }}
                />
                <span
                  style={{
                    fontSize: "0.72rem",
                    color: "var(--text-primary)",
                    fontFamily: "var(--font-m)",
                  }}
                >
                  {agent.label}
                </span>
              </div>
            ))}
          </div>
        </Motion.div>
      )}

      {agentUpdates.length > 0 && (
        <section style={{ marginBottom: "1.75rem" }} aria-label="Live Agent Feed">
          <h2 style={{ fontSize: "1rem", fontWeight: 700, letterSpacing: "0.01em", marginBottom: "0.85rem" }}>
            Live Agent Feed
          </h2>
          <div
            className="rp-card"
            style={{
              display: "flex",
              flexDirection: "column",
              gap: 8,
              maxHeight: 280,
              overflowY: "auto",
            }}
          >
            {agentUpdates.map((u, i) => (
              <div
                key={u.seq ?? i}
                style={{
                  fontSize: "0.76rem",
                  fontFamily: "var(--font-m)",
                  color:
                    u.status === "failed"
                      ? "#b91c1c"
                      : u.status === "warning"
                      ? "#b45309"
                      : "var(--text-primary)",
                  display: "flex",
                  flexWrap: "wrap",
                  gap: 8,
                  alignItems: "center",
                }}
              >
                <span style={{ color: "var(--purple)", fontWeight: 700, minWidth: 92 }}>
                  {u.agent || "Agent"}
                </span>
                <span style={{ opacity: 0.65, minWidth: 74 }}>[{u.status || "update"}]</span>
                <span>{u.message || u.msg || JSON.stringify(u)}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {sessionStatus === "failed" && (
        <section
          aria-label="Research Failure"
          className="rp-card"
          style={{
            marginBottom: "1.5rem",
            borderColor: "rgba(239, 68, 68, 0.35)",
            background: "rgba(239, 68, 68, 0.06)",
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "1rem",
          }}
        >
          <div>
            <h2 style={{ fontSize: "0.95rem", fontWeight: 700, color: "#b91c1c", marginBottom: 4 }}>
              Research Session Failed
            </h2>
            <p style={{ fontSize: "0.8rem", fontFamily: "var(--font-m)", color: "var(--text-primary)" }}>
              {errorMsg || "An error occurred during execution."}
            </p>
          </div>
          {sessionId && (
            <button
              type="button"
              onClick={handleRetry}
              disabled={retrying}
              className="rp-btn"
            >
              {retrying ? "Retrying..." : "Retry Research"}
            </button>
          )}
        </section>
      )}

      {sessionStatus === "completed" && sessionId && (
        <section
          aria-label="Research Report"
          className="rp-card"
          style={{
            borderColor: "rgba(16, 185, 129, 0.35)",
            background: "rgba(16, 185, 129, 0.06)",
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "1rem",
          }}
        >
          <div>
            <h2 style={{ fontSize: "1rem", fontWeight: 700, color: "#047857", marginBottom: 4 }}>
              Research Complete
            </h2>
            <p style={{ fontSize: "0.8rem", fontFamily: "var(--font-m)", color: "var(--text-primary)" }}>
              Session #{sessionId} has persisted sources, findings, hypotheses, and the synthesized report.
            </p>
          </div>
          <Link to={`/workspace/${sessionId}`} className="rp-btn">
            Open in Workspace →
          </Link>
        </section>
      )}
    </div>
  );
};

export default NewResearch;
