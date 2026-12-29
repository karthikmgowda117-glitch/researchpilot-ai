import { Empty } from "../../components/states";

function getSourceKeys(item) {
  if (Array.isArray(item?.source_keys)) return item.source_keys;
  if (Array.isArray(item?.sources)) {
    return item.sources.map((s) => (typeof s === "string" ? s : s?.source_key)).filter(Boolean);
  }
  return [];
}

function FindingSection({ title, items, badgeClass }) {
  return (
    <section className="rp-ws-section" aria-label={title}>
      <div className="rp-ws-section-head">
        <h3 className="rp-ws-section-title">{title}</h3>
        <span className="rp-ws-meta-mono">{items.length}</span>
      </div>
      {items.length === 0 ? (
        <div className="rp-card rp-ws-empty-inline">None identified in this session.</div>
      ) : (
        <div className="rp-ws-list">
          {items.map((item, idx) => {
            const keys = getSourceKeys(item);
            return (
              <article key={item.id || `${title}-${idx}`} className="rp-card rp-ws-card">
                <div className="rp-ws-card-head">
                  <span className={`rp-badge ${badgeClass}`}>{item.kind}</span>
                  {keys.length > 0 && (
                    <div className="rp-ws-badges">
                      {keys.map((k) => (
                        <span key={k} className="rp-citation-chip">
                          [{k}]
                        </span>
                      ))}
                    </div>
                  )}
                </div>
                <p className="rp-ws-statement">{item.statement}</p>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

export function FindingsTab({ findings = [] }) {
  if (!findings || findings.length === 0) {
    return (
      <Empty
        title="No findings or gaps recorded"
        description="Structured claims, contradictions, and knowledge gaps extracted during analysis will appear here."
      />
    );
  }

  const claimsAndFindings = findings.filter(
    (f) => f.kind === "finding" || f.kind === "claim"
  );
  const contradictions = findings.filter((f) => f.kind === "contradiction");
  const gaps = findings.filter((f) => f.kind === "gap");

  return (
    <div className="rp-ws-stack">
      <FindingSection
        title="Findings & Claims"
        items={claimsAndFindings}
        badgeClass="rp-badge--completed"
      />
      <FindingSection
        title="Contradictions"
        items={contradictions}
        badgeClass="rp-badge--processing"
      />
      <FindingSection
        title="Gaps"
        items={gaps}
        badgeClass="rp-badge--gap"
      />
    </div>
  );
}

export default FindingsTab;
