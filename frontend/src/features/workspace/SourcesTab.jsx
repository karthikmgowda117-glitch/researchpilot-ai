import { Empty } from "../../components/states";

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
  if (Array.isArray(authors)) return authors.filter(Boolean).join(", ");
  if (typeof authors === "string") return authors.trim();
  return "";
}

export function SourcesTab({ sources = [] }) {
  if (!sources || sources.length === 0) {
    return (
      <Empty
        title="No sources recorded"
        description="Sources retrieved by Search and arXiv agents for this session will appear here."
      />
    );
  }

  return (
    <div className="rp-ws-list" aria-label="Sources and papers">
      {sources.map((src) => {
        const authors = formatAuthors(src.authors);
        const safeUrl = isSafeHttpUrl(src.url) ? src.url.trim() : "";

        return (
          <article key={src.id || src.source_key} className="rp-card rp-ws-card">
            <div className="rp-ws-card-head">
              <div className="rp-ws-badges">
                <span className="rp-citation-chip">[{src.source_key}]</span>
                {src.type && <span className="rp-badge rp-badge--type">{src.type}</span>}
              </div>
              {src.published_date && (
                <span className="rp-ws-meta-mono">{src.published_date}</span>
              )}
            </div>

            <h3 className="rp-ws-card-title">{src.title || "Untitled source"}</h3>

            {authors && <div className="rp-ws-meta-mono">Authors: {authors}</div>}

            {src.snippet && <p className="rp-ws-snippet">{src.snippet}</p>}

            {safeUrl && (
              <div className="rp-ws-card-footer">
                <a
                  href={safeUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="rp-btn-ghost"
                >
                  Open Source ↗
                </a>
              </div>
            )}
          </article>
        );
      })}
    </div>
  );
}

export default SourcesTab;
