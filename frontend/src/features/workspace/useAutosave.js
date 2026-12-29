import { useState, useEffect, useRef, useCallback } from "react";
import { API } from "../../config/api";

const AUTOSAVE_DELAY_MS = 2000;

export function useAutosave({
  sessionId,
  token,
  editor,
  initialRevision = 0,
  initialUpdatedAt = null,
  enabled = true,
  onRevisionChange,
  onReloadReport,
}) {
  const [status, setStatus] = useState(initialUpdatedAt ? "saved" : "idle");
  const [lastSavedAt, setLastSavedAt] = useState(initialUpdatedAt);
  const [revision, setRevision] = useState(initialRevision);
  const [conflictRevision, setConflictRevision] = useState(null);
  const [errorMessage, setErrorMessage] = useState("");
  const [copied, setCopied] = useState(false);

  const timerRef = useRef(null);
  const suppressUpdateRef = useRef(false);
  const revisionRef = useRef(initialRevision);
  const statusRef = useRef(status);
  const inFlightRef = useRef(false);
  const pendingAfterFlightRef = useRef(false);

  useEffect(() => {
    statusRef.current = status;
  }, [status]);

  useEffect(() => {
    revisionRef.current = revision;
    onRevisionChange?.(revision);
  }, [revision, onRevisionChange]);

  const clearTimer = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const runWithSuppressedUpdate = useCallback(
    (fn) => {
      clearTimer();
      suppressUpdateRef.current = true;
      try {
        fn();
      } finally {
        suppressUpdateRef.current = false;
      }
    },
    [clearTimer]
  );

  const markSaved = useCallback(
    (nextRevision, savedAt = new Date().toISOString()) => {
      clearTimer();
      pendingAfterFlightRef.current = false;
      revisionRef.current = nextRevision;
      setRevision(nextRevision);
      setLastSavedAt(savedAt);
      setConflictRevision(null);
      setErrorMessage("");
      setStatus("saved");
    },
    [clearTimer]
  );

  const performSave = useCallback(async () => {
    if (!enabled || !sessionId || !editor) return;
    if (statusRef.current === "conflict") return;

    if (inFlightRef.current) {
      pendingAfterFlightRef.current = true;
      return;
    }

    clearTimer();
    inFlightRef.current = true;
    setStatus("saving");
    setErrorMessage("");

    try {
      const headers = {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      };
      const res = await fetch(`${API}/research/${sessionId}/report/draft`, {
        method: "PUT",
        headers,
        body: JSON.stringify({
          draft_doc: editor.getJSON(),
          base_revision: revisionRef.current,
        }),
      });

      if (res.status === 409) {
        let serverRev = null;
        try {
          const conflictBody = await res.json();
          serverRev = conflictBody?.revision ?? conflictBody?.detail?.revision ?? null;
        } catch {
          serverRev = null;
        }
        pendingAfterFlightRef.current = false;
        setConflictRevision(serverRev);
        setStatus("conflict");
        setErrorMessage("A newer version was saved elsewhere.");
        return;
      }

      if (!res.ok) {
        let detail = `Save failed (${res.status})`;
        try {
          const errBody = await res.json();
          if (errBody?.detail) detail = String(errBody.detail);
        } catch {
          // Use fallback detail
        }
        setStatus("failed");
        setErrorMessage(detail);
        return;
      }

      const data = await res.json();
      const nextRev = data?.revision ?? revisionRef.current + 1;
      const savedAt = data?.saved_at || new Date().toISOString();
      revisionRef.current = nextRev;
      setRevision(nextRev);
      setLastSavedAt(savedAt);
      setConflictRevision(null);
      setErrorMessage("");

      if (pendingAfterFlightRef.current) {
        pendingAfterFlightRef.current = false;
        setStatus("unsaved");
        timerRef.current = setTimeout(() => {
          performSave();
        }, AUTOSAVE_DELAY_MS);
      } else {
        setStatus("saved");
      }
    } catch (err) {
      setStatus("failed");
      setErrorMessage(err?.message || "Network error while saving draft.");
    } finally {
      inFlightRef.current = false;
    }
  }, [enabled, sessionId, editor, token, clearTimer]);

  useEffect(() => {
    if (!editor || !enabled) return undefined;

    const handleUpdate = () => {
      if (suppressUpdateRef.current) return;
      if (statusRef.current === "conflict") return;

      setStatus("unsaved");
      setErrorMessage("");
      clearTimer();
      timerRef.current = setTimeout(() => {
        performSave();
      }, AUTOSAVE_DELAY_MS);
    };

    editor.on("update", handleUpdate);
    return () => {
      editor.off("update", handleUpdate);
      clearTimer();
    };
  }, [editor, enabled, clearTimer, performSave]);

  const hasUnsavedWork =
    status === "unsaved" ||
    status === "saving" ||
    status === "failed" ||
    status === "conflict";

  useEffect(() => {
    if (!hasUnsavedWork) return undefined;

    const handleBeforeUnload = (e) => {
      e.preventDefault();
      e.returnValue = "";
    };

    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => {
      window.removeEventListener("beforeunload", handleBeforeUnload);
    };
  }, [hasUnsavedWork]);

  const reloadLatest = useCallback(async () => {
    if (!sessionId || !editor) return;
    clearTimer();
    setErrorMessage("");
    try {
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      const res = await fetch(`${API}/research/${sessionId}/report`, { headers });
      if (!res.ok) {
        throw new Error(`Unable to reload latest report (${res.status})`);
      }
      const latest = await res.json();
      runWithSuppressedUpdate(() => {
        if (latest.draft_doc) {
          editor.commands.setContent(latest.draft_doc);
        } else {
          editor.commands.setContent(latest.original_markdown || "", {
            contentType: "markdown",
          });
        }
      });
      markSaved(latest.revision ?? 0, latest.updated_at || new Date().toISOString());
      onReloadReport?.(latest);
    } catch (err) {
      setErrorMessage(err?.message || "Failed to reload latest draft.");
    }
  }, [sessionId, editor, token, clearTimer, runWithSuppressedUpdate, markSaved, onReloadReport]);

  const copyMyText = useCallback(async () => {
    if (!editor) return false;
    const text =
      typeof editor.getMarkdown === "function"
        ? editor.getMarkdown()
        : editor.getText();
    try {
      if (navigator?.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
        return true;
      }
    } catch {
      // Clipboard blocked or unavailable
    }
    return false;
  }, [editor]);

  return {
    status,
    lastSavedAt,
    revision,
    conflictRevision,
    errorMessage,
    copied,
    hasUnsavedWork,
    saveNow: performSave,
    retry: performSave,
    reloadLatest,
    copyMyText,
    markSaved,
    runWithSuppressedUpdate,
  };
}

export default useAutosave;
