"""Database persistence helpers for the 5-agent research pipeline."""
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app import models
from schemas.agent_outputs import AnalysisOutput, HypothesisOutput, SourceItem
from services.events import append_progress_event


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_research_session(
    db: Session,
    user_id: int,
    topic: str,
) -> models.ResearchSession:
    session = models.ResearchSession(
        user_id=user_id,
        topic=topic,
        query=topic,
        status="queued",
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def mark_session_running(
    db: Session,
    session_id: int,
    agent: str = "Planner",
) -> Optional[models.ResearchSession]:
    session = db.query(models.ResearchSession).filter(models.ResearchSession.id == session_id).first()
    if not session:
        return None
    session.status = "running"
    session.current_agent = agent
    if session.started_at is None:
        session.started_at = _utcnow()
    session.error = None
    db.commit()
    db.refresh(session)
    return session


def set_current_agent(db: Session, session_id: int, agent: str) -> None:
    session = db.query(models.ResearchSession).filter(models.ResearchSession.id == session_id).first()
    if session:
        session.current_agent = agent
        db.commit()


def save_planner_queries(
    db: Session,
    session_id: int,
    queries: list[str],
) -> list[models.ResearchQuery]:
    session = db.query(models.ResearchSession).filter(models.ResearchSession.id == session_id).first()
    if session:
        session.plan = list(queries)
    rows: list[models.ResearchQuery] = []
    for idx, q in enumerate(queries):
        row = models.ResearchQuery(session_id=session_id, position=idx, query=q)
        db.add(row)
        rows.append(row)
    db.commit()
    for row in rows:
        db.refresh(row)
    return rows


def save_sources(
    db: Session,
    session_id: int,
    sources: list[SourceItem],
) -> list[models.Source]:
    rows: list[models.Source] = []
    for src in sources:
        row = models.Source(
            session_id=session_id,
            source_key=src.source_key,
            type=src.type,
            title=src.title,
            url=src.url,
            authors=src.authors,
            published_date=src.published_date,
            snippet=src.snippet,
        )
        db.add(row)
        rows.append(row)

    session = db.query(models.ResearchSession).filter(models.ResearchSession.id == session_id).first()
    if session:
        session.papers_count = len(rows)

    db.commit()
    for row in rows:
        db.refresh(row)
    return rows


def save_findings(
    db: Session,
    session_id: int,
    analysis: AnalysisOutput,
    sources_by_key: dict[str, models.Source],
) -> list[models.Finding]:
    finding_rows: list[models.Finding] = []
    for idx, item in enumerate(analysis.items):
        finding = models.Finding(
            session_id=session_id,
            kind=item.kind,
            statement=item.statement,
            position=idx,
        )
        db.add(finding)
        finding_rows.append(finding)

    db.flush()

    for finding, item in zip(finding_rows, analysis.items):
        for key in item.source_keys:
            src_row = sources_by_key.get(key)
            if src_row is not None:
                db.add(models.FindingSource(finding_id=finding.id, source_id=src_row.id))

    db.commit()
    for finding in finding_rows:
        db.refresh(finding)
    return finding_rows


def save_hypotheses(
    db: Session,
    session_id: int,
    output: HypothesisOutput,
    retrieved_evidence: list[dict[str, Any]],
) -> list[models.Hypothesis]:
    hyp_rows: list[models.Hypothesis] = []
    for idx, item in enumerate(output.hypotheses):
        hyp = models.Hypothesis(
            session_id=session_id,
            position=idx,
            statement=item.statement,
            independent_variable=item.independent_variable,
            dependent_variable=item.dependent_variable,
            verification_method=item.verification_method,
        )
        db.add(hyp)
        hyp_rows.append(hyp)

    db.flush()

    for hyp, item in zip(hyp_rows, output.hypotheses):
        valid_indices = [i for i in item.evidence_indices if 0 <= i < len(retrieved_evidence)]
        if not valid_indices and retrieved_evidence:
            valid_indices = list(range(len(retrieved_evidence)))
        seen_finding_ids: set[int] = set()
        for idx in valid_indices:
            ev = retrieved_evidence[idx]
            fid = int(ev["finding_id"])
            if fid in seen_finding_ids:
                continue
            seen_finding_ids.add(fid)
            db.add(
                models.HypothesisEvidence(
                    hypothesis_id=hyp.id,
                    finding_id=fid,
                    rank=int(ev["rank"]),
                    score=float(ev["score"]),
                )
            )

    db.commit()
    for hyp in hyp_rows:
        db.refresh(hyp)
    return hyp_rows


def save_synthesis_report(
    db: Session,
    session_id: int,
    markdown: str,
    original_json: dict[str, Any],
    elapsed_seconds: int,
) -> models.Report:
    report = models.Report(
        session_id=session_id,
        original_markdown=markdown,
        original_json=original_json,
        draft_doc=None,
        revision=0,
    )
    db.add(report)

    session = db.query(models.ResearchSession).filter(models.ResearchSession.id == session_id).first()
    if session:
        session.status = "completed"
        session.current_agent = "Synthesis"
        session.ai_analysis = markdown
        session.time_taken = f"{max(0, int(elapsed_seconds))}s"
        session.completed_at = _utcnow()
        session.error = None

    db.commit()
    db.refresh(report)
    return report


def mark_session_failed(db: Session, session_id: int, error_msg: str) -> None:
    db.rollback()
    session = db.query(models.ResearchSession).filter(models.ResearchSession.id == session_id).first()
    if session:
        session.status = "failed"
        session.error = error_msg
        session.completed_at = _utcnow()
        db.commit()


def reset_session_for_retry(db: Session, session_id: int) -> Optional[models.ResearchSession]:
    """Clear partial child outputs and reset session state to queued for retry."""
    session = db.query(models.ResearchSession).filter(models.ResearchSession.id == session_id).first()
    if not session:
        return None

    hyp_ids = [
        h_id
        for (h_id,) in db.query(models.Hypothesis.id)
        .filter(models.Hypothesis.session_id == session_id)
        .all()
    ]
    if hyp_ids:
        db.query(models.HypothesisEvidence).filter(
            models.HypothesisEvidence.hypothesis_id.in_(hyp_ids)
        ).delete(synchronize_session=False)

    finding_ids = [
        f_id
        for (f_id,) in db.query(models.Finding.id)
        .filter(models.Finding.session_id == session_id)
        .all()
    ]
    if finding_ids:
        db.query(models.FindingSource).filter(
            models.FindingSource.finding_id.in_(finding_ids)
        ).delete(synchronize_session=False)

    report_ids = [
        r_id
        for (r_id,) in db.query(models.Report.id)
        .filter(models.Report.session_id == session_id)
        .all()
    ]
    if report_ids:
        db.query(models.ReportVersion).filter(
            models.ReportVersion.report_id.in_(report_ids)
        ).delete(synchronize_session=False)

    db.query(models.Hypothesis).filter(models.Hypothesis.session_id == session_id).delete(
        synchronize_session=False
    )
    db.query(models.Finding).filter(models.Finding.session_id == session_id).delete(
        synchronize_session=False
    )
    db.query(models.Source).filter(models.Source.session_id == session_id).delete(
        synchronize_session=False
    )
    db.query(models.ResearchQuery).filter(models.ResearchQuery.session_id == session_id).delete(
        synchronize_session=False
    )
    db.query(models.Report).filter(models.Report.session_id == session_id).delete(
        synchronize_session=False
    )
    db.query(models.ProgressEvent).filter(models.ProgressEvent.session_id == session_id).delete(
        synchronize_session=False
    )

    session.status = "queued"
    session.current_agent = None
    session.plan = None
    session.error = None
    session.ai_analysis = None
    session.papers_count = 0
    session.time_taken = None
    session.started_at = None
    session.completed_at = None

    db.commit()
    db.refresh(session)
    return session


def cleanup_stale_running_sessions(db: Session) -> int:
    """Mark any sessions left in 'running' status from a prior process as 'failed'."""
    stale_sessions = (
        db.query(models.ResearchSession)
        .filter(models.ResearchSession.status == "running")
        .all()
    )
    if not stale_sessions:
        return 0

    msg = "Server restarted before completion"
    now = _utcnow()
    for session in stale_sessions:
        session.status = "failed"
        session.error = msg
        session.completed_at = now
        db.commit()
        append_progress_event(
            db,
            session.id,
            agent=session.current_agent or "System",
            status="failed",
            message=msg,
        )

    return len(stale_sessions)
