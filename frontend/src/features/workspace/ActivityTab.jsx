import { useState, useEffect, useCallback } from "react";
import { API } from "../../config/api";
import { Loading, Empty, ErrorState } from "../../components/states";

function sortEventsBySeq(events) {
  const byKey = new Map();
  events.forEach((ev, idx) => {
    const key = ev?.seq != null ? `seq-${ev.seq}` : `idx-${idx}`;
    byKey.set(key, ev);
  });
  return Array.from(byKey.values()).sort((a, b) => (a?.seq ?? 0) - (b?.seq ?? 0));
}

function formatEventTime(ts) {
  if (!ts) return "";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return String(ts);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function ActivityTab({ sessionId, token }) {
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadEvents = useCallback(
    async (signal) => {
      if (!sessionId) {
        setEvents([]);
        setLoading(false);
        return;
      }

      setLoading(true);
      setError("");
      setEvents([]);

      try {
        const headers = token ? { Authorization: `Bearer ${token}` } : {};
        const res = await fetch(`${API}/research/${sessionId}/events`, {
          headers,
          signal,
        });

        if (res.status === 404) {
          setEvents([]);
          setLoading(false);
          return;
        }

        if (!res.ok) {
          throw new Error(`Unable to load agent activity (${res.status})`);
        }

        const contentType = res.headers?.get?.("content-type") || "";
        if (contentType.includes("text/event-stream") && res.body?.getReader) {
          const reader = res.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          const collected = [];

          setLoading(false);
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split("\n");
            buffer = lines.pop() || "";

            for (const rawLine of lines) {
              const line = rawLine.trim();
              if (!line.startsWith("data:")) continue;
              const jsonText = line.slice(5).trim();
              if (!jsonText) continue;
              try {
                const parsed = JSON.parse(jsonText);
                if (parsed && (parsed.agent || parsed.seq != null || parsed.message || parsed.msg)) {
                  collected.push(parsed);
                }
              } catch {
                // Ignore malformed event chunks
              }
            }
            if (collected.length > 0) {
              setEvents(sortEventsBySeq(collected));
            }
          }
          if (buffer.trim().startsWith("data:")) {
            try {
              const parsed = JSON.parse(buffer.trim().slice(5).trim());
              if (parsed && (parsed.agent || parsed.seq != null || parsed.message || parsed.msg)) {
                collected.push(parsed);
                setEvents(sortEventsBySeq(collected));
              }
            } catch {
              // Ignore trailing incomplete chunk
            }
          }
        } else {
          const data = await res.json();
          const list = Array.isArray(data) ? data : Array.isArray(data?.events) ? data.events : [];
          setEvents(sortEventsBySeq(list));
          setLoading(false);
        }
      } catch (err) {
        if (err?.name === "AbortError") return;
        setError(err?.message || "Failed to load agent activity.");
        setLoading(false);
      }
    },
    [sessionId, token]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadEvents(controller.signal);
    return () => controller.abort();
  }, [loadEvents]);

  if (loading) {
    return <Loading label="Loading agent activity timeline..." />;
  }

  if (error) {
    return (
      <ErrorState
        title="Could not load activity"
        message={error}
        onRetry={() => loadEvents(undefined)}
      />
    );
  }

  if (events.length === 0) {
    return (
      <Empty
        title="No agent activity recorded"
        description="Stored pipeline progress events for this session will appear here in sequence order."
      />
    );
  }

  return (
    <ol className="rp-activity-timeline" aria-label="Agent activity timeline">
      {events.map((ev, index) => (
        <li key={ev.seq ?? index} className="rp-card rp-activity-item">
          <div className="rp-ws-card-head">
            <div className="rp-ws-badges">
              {ev.seq != null && <span className="rp-ws-meta-mono">#{ev.seq}</span>}
              <span className="rp-activity-agent">{ev.agent || "Agent"}</span>
              {ev.status && (
                <span
                  className={`rp-badge ${
                    ev.status === "completed" || ev.status === "done"
                      ? "rp-badge--completed"
                      : ev.status === "failed" || ev.status === "error"
                        ? "rp-badge--gap"
                        : "rp-badge--processing"
                  }`}
                >
                  {ev.status}
                </span>
              )}
            </div>
            {ev.created_at && (
              <span className="rp-ws-meta-mono">{formatEventTime(ev.created_at)}</span>
            )}
          </div>
          {(ev.message || ev.msg) && (
            <p className="rp-ws-statement">{ev.message || ev.msg}</p>
          )}
        </li>
      ))}
    </ol>
  );
}

export default ActivityTab;
