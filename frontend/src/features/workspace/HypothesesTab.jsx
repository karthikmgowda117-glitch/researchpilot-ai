import { Empty } from "../../components/states";

export function HypothesesTab({ hypotheses = [] }) {
  if (!hypotheses || hypotheses.length === 0) {
    return (
      <Empty
        title="No hypotheses recorded"
        description="Falsifiable hypotheses and supporting evidence links generated for this session will appear here."
      />
    );
  }

  return (
    <div className="rp-ws-list" aria-label="Research hypotheses">
      {hypotheses.map((hyp, index) => {
        const evidenceList = Array.isArray(hyp.evidence)
          ? hyp.evidence
          : Array.isArray(hyp.evidence_links)
            ? hyp.evidence_links
            : [];

        return (
          <article key={hyp.id || index} className="rp-card rp-ws-card">
            <div className="rp-ws-card-head">
              <span className="rp-badge rp-badge--type">
                Hypothesis #{(hyp.position ?? index) + 1}
              </span>
            </div>

            <h3 className="rp-ws-card-title">{hyp.statement}</h3>

            <dl className="rp-hyp-vars">
              {hyp.independent_variable && (
                <div className="rp-hyp-var">
                  <dt>Independent Variable</dt>
                  <dd>{hyp.independent_variable}</dd>
                </div>
              )}
              {hyp.dependent_variable && (
                <div className="rp-hyp-var">
                  <dt>Dependent Variable</dt>
                  <dd>{hyp.dependent_variable}</dd>
                </div>
              )}
              {hyp.verification_method && (
                <div className="rp-hyp-var rp-hyp-var--full">
                  <dt>Verification Method</dt>
                  <dd>{hyp.verification_method}</dd>
                </div>
              )}
            </dl>

            <div className="rp-hyp-evidence">
              <div className="rp-panel-title">Linked Evidence</div>
              {evidenceList.length === 0 ? (
                <p className="rp-panel-empty">No linked evidence records.</p>
              ) : (
                <ul className="rp-evidence-list">
                  {evidenceList.map((ev, eIdx) => (
                    <li key={ev.finding_id || eIdx} className="rp-evidence-item">
                      <div className="rp-ws-badges">
                        {ev.rank != null && (
                          <span className="rp-ws-meta-mono">Rank #{ev.rank}</span>
                        )}
                        {ev.score != null && (
                          <span className="rp-ws-meta-mono">
                            Score: {typeof ev.score === "number" ? ev.score.toFixed(3) : ev.score}
                          </span>
                        )}
                      </div>
                      <p className="rp-ws-statement">
                        {ev.statement || ev.finding?.statement || ""}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}

export default HypothesesTab;
