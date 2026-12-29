import { useState } from "react";
import { API } from "../../config/api";

function formatTimestamp(ts) {
  if (!ts) return "—";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return String(ts);
  return d.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function extractReadableText(node) {
  if (!node) return "";
  if (node.type === "text") return node.text || "";
  if (node.type === "citation") return `[${node.attrs?.key || ""}]`;
  if (!Array.isArray(node.content)) return "";
  const joined = node.content.map(extractReadableText).join(
    node.type === "doc" ? "\n\n" : node.type === "tableRow" ? " | " : ""
  );
  return joined;
}

const TRIGGER_LABELS = {
  manual: "manual",
  auto: "auto",
  pre_restore: "pre_restore",
};

export function VersionHistory({
  sessionId,
  token,
  editor,
  versions,
  loadingVersions,
  onVersionsRefresh,
  onRestored,
  disabled = false,
}) {
  const [savingSnapshot, setSavingSnapshot] = useState(false);
  const [restoringNo, setRestoringNo] = useState(null);
  const [inspectingVersion, setInspectingVersion] = useState(null);
  const [inspectLoadingNo, setInspectLoadingNo] = useState(null);
  const [actionError, setActionError] = useState("");

  const authHeaders = token ? { Authorization: `Bearer ${token}` } : {};

  const handleManualSave = async () => {
    if (!sessionId || !editor || savingSnapshot || disabled) return;
    setSavingSnapshot(true);
    setActionError("");
    try {
      const res = await fetch(`${API}/research/${sessionId}/report/versions`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders,
        },
        body: JSON.stringify({ doc: editor.getJSON() }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body?.detail || `Failed to save snapshot (${res.status})`);
      }
      await onVersionsRefresh?.();
    } catch (err) {
      setActionError(err?.message || "Could not create manual snapshot.");
    } finally {
      setSavingSnapshot(false);
    }
  };

  const handleInspect = async (versionNo) => {
    if (!sessionId || inspectLoadingNo != null) return;
    setInspectLoadingNo(versionNo);
    setActionError("");
    try {
      const res = await fetch(`${API}/research/${sessionId}/report/versions/${versionNo}`, {
        headers: authHeaders,
      });
      if (!res.ok) {
        throw new Error(`Could not load version v${versionNo} (${res.status})`);
      }
      const data = await res.json();
      setInspectingVersion(data);
    } catch (err) {
      setActionError(err?.message || "Failed to load version preview.");
    } finally {
      setInspectLoadingNo(null);
    }
  };

  const handleRestore = async (versionNo) => {
    if (!sessionId || restoringNo != null || disabled) return;
    setRestoringNo(versionNo);
    setActionError("");
    try {
      const res = await fetch(
        `${API}/research/${sessionId}/report/versions/${versionNo}/restore`,
        {
          method: "POST",
          headers: authHeaders,
        }
      );
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body?.detail || `Failed to restore v${versionNo} (${res.status})`);
      }
      const data = await res.json();
      setInspectingVersion(null);
      await onRestored?.(data);
    } catch (err) {
      setActionError(err?.message || "Failed to restore version.");
    } finally {
      setRestoringNo(null);
    }
  };

  const previewMarkdown = inspectingVersion?.doc
    ? editor?.markdown?.serialize
      ? editor.markdown.serialize(inspectingVersion.doc)
      : extractReadableText(inspectingVersion.doc)
    : "";

  return (
    <aside className="rp-version-panel" aria-label="Version history">
      <div className="rp-version-header">
        <div className="rp-panel-title">Version History</div>
        <button
          type="button"
          className="rp-btn-ghost"
          disabled={disabled || savingSnapshot || !editor}
          onClick={handleManualSave}
        >
          {savingSnapshot ? "Saving…" : "Manual Save"}
        </button>
      </div>

      {actionError && (
        <div role="alert" className="rp-inline-error">
          {actionError}
        </div>
      )}

      {inspectingVersion && (
        <div className="rp-version-preview" role="region" aria-label={`Preview version ${inspectingVersion.version_no}`}>
          <div className="rp-version-preview-head">
            <span>
              Preview v{inspectingVersion.version_no} ({inspectingVersion.trigger})
            </span>
            <button
              type="button"
              className="rp-outline-move"
              aria-label="Close version preview"
              onClick={() => setInspectingVersion(null)}
            >
              ✕
            </button>
          </div>
          <pre className="rp-version-preview-body">{previewMarkdown}</pre>
          <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "0.5rem" }}>
            <button
              type="button"
              className="rp-btn"
              disabled={disabled || restoringNo != null}
              onClick={() => handleRestore(inspectingVersion.version_no)}
            >
              Restore v{inspectingVersion.version_no}
            </button>
          </div>
        </div>
      )}

      {loadingVersions ? (
        <p className="rp-panel-empty">Loading versions…</p>
      ) : !versions || versions.length === 0 ? (
        <p className="rp-panel-empty">
          No snapshots yet. Autosave creates one every 10 minutes or click Manual Save.
        </p>
      ) : (
        <ul className="rp-version-list">
          {versions.map((ver) => (
            <li key={ver.version_no} className="rp-version-item">
              <div className="rp-version-meta">
                <div className="rp-version-row">
                  <span className="rp-version-no">v{ver.version_no}</span>
                  <span className={`rp-trigger-badge rp-trigger-badge--${ver.trigger}`}>
                    {TRIGGER_LABELS[ver.trigger] || ver.trigger}
                  </span>
                </div>
                <span className="rp-version-time">{formatTimestamp(ver.created_at)}</span>
              </div>
              <div className="rp-version-actions">
                <button
                  type="button"
                  className="rp-btn-ghost"
                  disabled={inspectLoadingNo === ver.version_no}
                  onClick={() => handleInspect(ver.version_no)}
                >
                  {inspectLoadingNo === ver.version_no ? "…" : "Inspect"}
                </button>
                <button
                  type="button"
                  className="rp-btn-ghost"
                  disabled={disabled || restoringNo != null}
                  onClick={() => handleRestore(ver.version_no)}
                >
                  {restoringNo === ver.version_no ? "Restoring…" : "Restore"}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}

export default VersionHistory;
