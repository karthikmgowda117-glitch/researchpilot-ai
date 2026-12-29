import { useState, useMemo } from "react";
import { useEditor, EditorContent } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { Markdown } from "@tiptap/markdown";
import { Table, TableRow, TableHeader, TableCell } from "@tiptap/extension-table";

import { CitationNode } from "./CitationNode";
import { Toolbar } from "./Toolbar";
import { OutlinePanel } from "./OutlinePanel";
import { SaveStatus } from "./SaveStatus";
import { VersionHistory } from "./VersionHistory";
import { useAutosave } from "./useAutosave";

function isSafeHttpUrl(value) {
  if (typeof value !== "string" || !value.trim()) return false;
  try {
    const parsed = new URL(value.trim());
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

function formatAuthors(authors) {
  if (Array.isArray(authors)) {
    return authors.filter(Boolean).join(", ");
  }
  if (typeof authors === "string") {
    return authors.trim();
  }
  return "";
}

function buildMarkdownExport(bodyMarkdown, sources = []) {
  const trimmed = (bodyMarkdown || "").trim();
  if (!sources || sources.length === 0) {
    return trimmed ? `${trimmed}\n` : "";
  }

  const lines = sources.map((src) => {
    const key = src.source_key || "Source";
    const title = src.title || "Untitled source";
    const authors = formatAuthors(src.authors);
    const date = src.published_date ? ` (${src.published_date})` : "";
    const url = isSafeHttpUrl(src.url) ? ` — ${src.url.trim()}` : "";
    const authorPart = authors ? ` — ${authors}` : "";
    return `- **[${key}]** ${title}${authorPart}${date}${url}`;
  });

  return `${trimmed}\n\n## References\n\n${lines.join("\n")}\n`;
}

export function ReportEditor({
  sessionId,
  token,
  report,
  sources = [],
  versions = [],
  loadingVersions = false,
  onVersionsRefresh,
  onReportReloaded,
}) {
  const [selectedCitationKey, setSelectedCitationKey] = useState(null);
  const [showOriginal, setShowOriginal] = useState(false);

  const sourcesByKey = useMemo(() => {
    const map = new Map();
    for (const s of sources) {
      if (s?.source_key) {
        map.set(s.source_key, s);
      }
    }
    return map;
  }, [sources]);

  const initialContent = report?.draft_doc
    ? report.draft_doc
    : report?.original_markdown || "";
  const initialContentType = report?.draft_doc ? undefined : "markdown";

  const editor = useEditor({
    extensions: [
      StarterKit,
      Markdown,
      Table.configure({ resizable: false }),
      TableRow,
      TableHeader,
      TableCell,
      CitationNode.configure({
        onSelect: (key) => {
          setSelectedCitationKey((prev) => (prev === key ? null : key));
        },
      }),
    ],
    content: initialContent,
    ...(initialContentType ? { contentType: initialContentType } : {}),
  });

  const autosave = useAutosave({
    sessionId,
    token,
    editor,
    initialRevision: report?.revision ?? 0,
    initialUpdatedAt: report?.updated_at ?? null,
    enabled: Boolean(sessionId) && !report?.isLegacyFallback,
    onReloadReport: onReportReloaded,
  });

  const handleRestored = async (restoreData) => {
    if (!editor || !restoreData) return;
    autosave.runWithSuppressedUpdate(() => {
      if (restoreData.draft_doc) {
        editor.commands.setContent(restoreData.draft_doc);
      }
    });
    autosave.markSaved(restoreData.revision, restoreData.saved_at);
    await onVersionsRefresh?.();
  };

  const handleExportMarkdown = () => {
    const bodyMd =
      editor && typeof editor.getMarkdown === "function"
        ? editor.getMarkdown()
        : report?.original_markdown || "";
    const fullMarkdown = buildMarkdownExport(bodyMd, sources);
    const blob = new Blob([fullMarkdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `research-report-${sessionId || "draft"}.md`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const selectedSource = selectedCitationKey
    ? sourcesByKey.get(selectedCitationKey) || null
    : null;

  const selectedAuthors = selectedSource ? formatAuthors(selectedSource.authors) : "";
  const selectedSafeUrl =
    selectedSource && isSafeHttpUrl(selectedSource.url) ? selectedSource.url.trim() : "";

  return (
    <div className="rp-editor-shell">
      <div className="rp-editor-topbar">
        <SaveStatus
          status={autosave.status}
          lastSavedAt={autosave.lastSavedAt}
          revision={autosave.revision}
          conflictRevision={autosave.conflictRevision}
          errorMessage={autosave.errorMessage}
          copied={autosave.copied}
          onRetry={autosave.retry}
          onReloadLatest={autosave.reloadLatest}
          onCopyMyText={autosave.copyMyText}
        />

        <div className="rp-editor-actions">
          <button
            type="button"
            className="rp-btn-ghost"
            aria-pressed={showOriginal}
            onClick={() => setShowOriginal((prev) => !prev)}
          >
            {showOriginal ? "Back to Draft Editor" : "Original AI Report"}
          </button>
          <button type="button" className="rp-btn-ghost" onClick={handleExportMarkdown}>
            Export .md
          </button>
        </div>
      </div>

      {selectedCitationKey && (
        <div
          className="rp-citation-popover"
          role="dialog"
          aria-label={`Citation details for ${selectedCitationKey}`}
        >
          <div className="rp-citation-popover-head">
            <span className="rp-citation-popover-key">[{selectedCitationKey}]</span>
            <button
              type="button"
              className="rp-outline-move"
              aria-label="Close citation details"
              onClick={() => setSelectedCitationKey(null)}
            >
              ✕
            </button>
          </div>
          {selectedSource ? (
            <div className="rp-citation-popover-body">
              <div className="rp-citation-popover-title">
                {selectedSource.title || "Untitled source"}
              </div>
              {selectedAuthors && (
                <div className="rp-citation-popover-meta">Authors: {selectedAuthors}</div>
              )}
              {selectedSource.published_date && (
                <div className="rp-citation-popover-meta">
                  Published: {selectedSource.published_date}
                </div>
              )}
              {selectedSafeUrl && (
                <a
                  href={selectedSafeUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="rp-citation-popover-link"
                >
                  {selectedSafeUrl} ↗
                </a>
              )}
            </div>
          ) : (
            <div className="rp-citation-popover-meta">
              No source metadata found for [{selectedCitationKey}].
            </div>
          )}
        </div>
      )}

      <div className="rp-editor-grid">
        <OutlinePanel editor={editor} disabled={showOriginal} />

        <div className="rp-editor-main">
          {showOriginal ? (
            <section className="rp-original-view" aria-label="Original AI Report">
              <div className="rp-original-banner">
                Original AI Report (Read-only)
              </div>
              <pre className="rp-report-pre">{report?.original_markdown || ""}</pre>
            </section>
          ) : null}

          <div style={{ display: showOriginal ? "none" : "block" }}>
            <Toolbar editor={editor} />
            <div className="rp-editor-surface">
              <EditorContent editor={editor} />
            </div>
          </div>
        </div>

        <VersionHistory
          sessionId={sessionId}
          token={token}
          editor={editor}
          versions={versions}
          loadingVersions={loadingVersions}
          onVersionsRefresh={onVersionsRefresh}
          onRestored={handleRestored}
          disabled={Boolean(report?.isLegacyFallback)}
        />
      </div>
    </div>
  );
}

export default ReportEditor;
