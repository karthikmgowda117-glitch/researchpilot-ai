function formatSavedTime(ts) {
  if (!ts) return "";
  const date = ts instanceof Date ? ts : new Date(ts);
  if (Number.isNaN(date.getTime())) return String(ts);
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function SaveStatus({
  status,
  lastSavedAt,
  revision,
  conflictRevision,
  errorMessage,
  copied,
  onRetry,
  onReloadLatest,
  onCopyMyText,
}) {
  return (
    <div className="rp-save-status" role="status" aria-live="polite">
      {status === "unsaved" && (
        <span className="rp-save-pill rp-save-pill--unsaved">Unsaved changes</span>
      )}

      {status === "saving" && (
        <span className="rp-save-pill rp-save-pill--saving">Saving…</span>
      )}

      {(status === "saved" || status === "idle") && (
        <span className="rp-save-pill rp-save-pill--saved">
          {lastSavedAt ? `Saved at ${formatSavedTime(lastSavedAt)}` : "Saved"}
          {typeof revision === "number" ? ` · rev ${revision}` : ""}
        </span>
      )}

      {status === "failed" && (
        <span className="rp-save-pill rp-save-pill--failed">
          <span>Failed{errorMessage ? `: ${errorMessage}` : ""}</span>
          <button type="button" className="rp-save-action" onClick={onRetry}>
            Retry
          </button>
        </span>
      )}

      {status === "conflict" && (
        <div className="rp-conflict-banner" role="alert">
          <span>
            Conflict detected
            {conflictRevision != null ? ` (server at rev ${conflictRevision})` : ""}. Your edits
            were not overwritten.
          </span>
          <div className="rp-conflict-actions">
            <button type="button" className="rp-btn-ghost" onClick={onReloadLatest}>
              Reload latest
            </button>
            <button type="button" className="rp-btn-ghost" onClick={onCopyMyText}>
              {copied ? "Copied!" : "Copy my text"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default SaveStatus;
