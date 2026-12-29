"""ResearchOrchestrator: fixed 5-agent sequential pipeline with per-session FAISS."""
import time
from typing import Optional

from sqlalchemy.orm import Session

from agents.core.memory import AgentMemory
from agents.logic.analysis_agent import AnalysisAgent
from agents.logic.hypothesis_agent import HypothesisAgent
from agents.logic.planner_agent import PlannerAgent
from agents.logic.search_agent import SearchAgent
from agents.logic.synthesis_agent import SynthesisAgent
from app import models
from schemas.agent_outputs import SourceItem
from services.events import append_progress_event
from services.storage import extract_upload_context
from services.persistence import (
    mark_session_failed,
    mark_session_running,
    save_findings,
    save_hypotheses,
    save_planner_queries,
    save_sources,
    save_synthesis_report,
    set_current_agent,
)


class ResearchOrchestrator:
    """Executes the exact 5-agent research pipeline:
    1. PlannerAgent
    2. SearchAgent
    3. AnalysisAgent
    4. HypothesisAgent (only agent querying per-session AgentMemory/FAISS)
    5. SynthesisAgent
    """

    def __init__(
        self,
        *,
        planner: Optional[PlannerAgent] = None,
        searcher: Optional[SearchAgent] = None,
        analyzer: Optional[AnalysisAgent] = None,
        hypothesizer: Optional[HypothesisAgent] = None,
        synthesizer: Optional[SynthesisAgent] = None,
    ):
        self.planner = planner or PlannerAgent()
        self.searcher = searcher or SearchAgent()
        self.analyzer = analyzer or AnalysisAgent()
        self.hypothesizer = hypothesizer or HypothesisAgent()
        self.synthesizer = synthesizer or SynthesisAgent()

    async def run_mission(
        self,
        session_id: int,
        topic: str,
        db: Session,
    ) -> models.Report:
        start_time = time.monotonic()
        current_agent = "Planner"

        try:
            mark_session_running(db, session_id, agent="Planner")

            # 1. PlannerAgent
            append_progress_event(
                db, session_id, "Planner", "active", "Planning research sub-queries..."
            )
            plan_output = await self.planner.agenerate_plan_output(topic)
            save_planner_queries(db, session_id, plan_output.queries)
            append_progress_event(
                db,
                session_id,
                "Planner",
                "completed",
                f"Planned {len(plan_output.queries)} search queries.",
            )

            # 2. SearchAgent (Tavily + arXiv)
            current_agent = "Search"
            set_current_agent(db, session_id, "Search")
            append_progress_event(
                db,
                session_id,
                "Search",
                "active",
                f"Searching Tavily and arXiv across {len(plan_output.queries)} queries...",
            )
            search_batch = await self.searcher.asearch_queries(
                plan_output.queries,
                on_warning=lambda msg: append_progress_event(
                    db, session_id, "Search", "warning", msg
                ),
            )
            attached_uploads = (
                db.query(models.Upload)
                .filter(models.Upload.session_id == session_id)
                .order_by(models.Upload.id.asc())
                .all()
            )
            combined_sources = list(search_batch.sources)
            if attached_uploads:
                upload_items: list[SourceItem] = []
                for up in attached_uploads:
                    context_text = await extract_upload_context(up)
                    upload_items.append(
                        SourceItem(
                            source_key="S0",
                            type="upload",
                            title=up.filename,
                            url=None,
                            authors=["User Upload"],
                            published_date=up.created_at.date().isoformat() if up.created_at else None,
                            snippet=context_text,
                        )
                    )
                merged = upload_items + combined_sources
                combined_sources = [
                    src.model_copy(update={"source_key": f"S{idx + 1}"})
                    for idx, src in enumerate(merged)
                ]

            source_rows = save_sources(db, session_id, combined_sources)
            sources_by_key = {row.source_key: row for row in source_rows}
            append_progress_event(
                db,
                session_id,
                "Search",
                "completed",
                (
                    f"Loaded {len(attached_uploads)} attached file(s) and collected {len(source_rows)} total sources."
                    if attached_uploads
                    else f"Collected {len(source_rows)} unique sources."
                ),
            )

            # 3. AnalysisAgent
            current_agent = "Analysis"
            set_current_agent(db, session_id, "Analysis")
            append_progress_event(
                db,
                session_id,
                "Analysis",
                "active",
                f"Analyzing {len(source_rows)} sources...",
            )
            analysis_output = await self.analyzer.aanalyze_sources(
                topic, combined_sources
            )
            finding_rows = save_findings(db, session_id, analysis_output, sources_by_key)
            append_progress_event(
                db,
                session_id,
                "Analysis",
                "completed",
                f"Extracted {len(finding_rows)} structured findings.",
            )

            # 4. HypothesisAgent (fresh per-session AgentMemory; ONLY Hypothesis queries FAISS)
            current_agent = "Hypothesis"
            set_current_agent(db, session_id, "Hypothesis")
            append_progress_event(
                db,
                session_id,
                "Hypothesis",
                "active",
                "Indexing session findings and generating falsifiable hypotheses...",
            )
            session_memory = AgentMemory()
            for f_row in finding_rows:
                session_memory.add_finding(f_row.id, f_row.statement, kind=f_row.kind)
            retrieved_evidence = session_memory.retrieve_relevant_with_scores(topic, k=3)

            hypothesis_output = await self.hypothesizer.agenerate_hypotheses_structured(
                topic, retrieved_evidence
            )
            hypothesis_rows = save_hypotheses(
                db, session_id, hypothesis_output, retrieved_evidence
            )
            append_progress_event(
                db,
                session_id,
                "Hypothesis",
                "completed",
                f"Generated {len(hypothesis_rows)} falsifiable hypotheses.",
            )

            # 5. SynthesisAgent
            current_agent = "Synthesis"
            set_current_agent(db, session_id, "Synthesis")
            append_progress_event(
                db,
                session_id,
                "Synthesis",
                "active",
                "Synthesizing grounded research report...",
            )
            synthesis_output = await self.synthesizer.asynthesize_structured(
                topic, source_rows, finding_rows, hypothesis_rows
            )
            original_json = {
                "topic": topic,
                "markdown": synthesis_output.report_markdown,
                "queries": list(plan_output.queries),
                "sources": [
                    {
                        "source_key": s.source_key,
                        "type": s.type,
                        "title": s.title,
                        "url": s.url,
                        "authors": s.authors,
                        "published_date": s.published_date,
                    }
                    for s in source_rows
                ],
                "findings": [
                    {
                        "id": f.id,
                        "kind": f.kind,
                        "statement": f.statement,
                        "source_keys": item.source_keys,
                    }
                    for f, item in zip(finding_rows, analysis_output.items)
                ],
                "hypotheses": [
                    {
                        "id": h.id,
                        "statement": h.statement,
                        "independent_variable": h.independent_variable,
                        "dependent_variable": h.dependent_variable,
                        "verification_method": h.verification_method,
                    }
                    for h in hypothesis_rows
                ],
            }
            elapsed_seconds = int(time.monotonic() - start_time)
            report_row = save_synthesis_report(
                db,
                session_id,
                synthesis_output.report_markdown,
                original_json,
                elapsed_seconds,
            )
            append_progress_event(
                db,
                session_id,
                "Synthesis",
                "completed",
                "Research report synthesis complete.",
            )
            return report_row

        except Exception as exc:
            mark_session_failed(db, session_id, str(exc))
            append_progress_event(db, session_id, current_agent, "failed", str(exc))
            raise
