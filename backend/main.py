"""
ResearchPilot AI — Integrated Backend
Combines: FastAPI backend + AI Agents (Orchestrator) + Auth + Background Research & SSE Streaming
"""
import asyncio
from contextlib import asynccontextmanager, contextmanager
import os
import sys
from typing import Optional

# Ensure backend root is on sys.path for package imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv

load_dotenv(override=False)

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload
import uvicorn

from api import dashboard, reports
from api.deps_ownership import get_owned_session
from app import models
from app.database import SessionLocal, get_db
from app.routers import auth
from app.services.auth_service import get_current_user
from services import storage
from services.events import (
    append_progress_event,
    format_sse_event,
    get_events_after,
    register_session_waiter,
    unregister_session_waiter,
)
from services.persistence import (
    cleanup_stale_running_sessions,
    create_research_session,
    mark_session_failed,
    reset_session_for_retry,
)
from services.security import (
    chat_rate_limiter,
    get_cors_origins,
    install_error_handlers,
    research_rate_limiter,
    upload_rate_limiter,
    validate_topic,
)

# ─────────────────────────────────────────────────────────────────────────────
# Initialize the AI Orchestrator (agents layer)
# ─────────────────────────────────────────────────────────────────────────────
try:
    from agents.core.orchestrator import ResearchOrchestrator

    orchestrator: Optional[ResearchOrchestrator] = ResearchOrchestrator()
    print("[OK] Cognitive Core (Agents & FAISS) Loaded Successfully")
except Exception as e:
    print(f"[ERROR] Error Loading Orchestrator: {e}")
    orchestrator = None


@contextmanager
def _open_db_session():
    """Yield a DB session respecting FastAPI get_db dependency overrides in tests."""
    override = app.dependency_overrides.get(get_db)
    if override is not None:
        gen = override()
        db = next(gen)
        try:
            yield db
        finally:
            try:
                next(gen)
            except StopIteration:
                pass
    else:
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()


_background_tasks: set[asyncio.Task] = set()


async def _run_session_mission(session_id: int, topic: str) -> None:
    """Execute the 5-agent mission in a background task with its own DB session."""
    if orchestrator is None:
        with _open_db_session() as db:
            msg = "Orchestrator not initialized"
            mark_session_failed(db, session_id, msg)
            append_progress_event(db, session_id, "System", "failed", msg)
        return

    with _open_db_session() as db:
        try:
            await orchestrator.run_mission(session_id, topic, db)
        except Exception:
            # Failure status, error column, and failed ProgressEvent are already persisted
            # by ResearchOrchestrator.run_mission().
            pass


def _schedule_mission(session_id: int, topic: str) -> asyncio.Task:
    task = asyncio.create_task(_run_session_mission(session_id, topic))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task


@asynccontextmanager
async def lifespan(_app: FastAPI):
    with _open_db_session() as db:
        cleanup_stale_running_sessions(db)
    yield


# Create FastAPI Instance
app = FastAPI(title="ResearchPilot AI Core", lifespan=lifespan)
install_error_handlers(app)

# CORS — strict allowlist from FRONTEND_URL / CORS_ORIGINS (plus localhost in dev)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Auth, Reports & Dashboard Routers
app.include_router(auth.router)
app.include_router(reports.router)
app.include_router(dashboard.router)


# ─────────────────────────────────────────────────────────────────────────────
# REQUEST SCHEMAS
# ─────────────────────────────────────────────────────────────────────────────
class StartResearchRequest(BaseModel):
    topic: str
    upload_ids: list[int] = Field(default_factory=list, max_length=10)

    @field_validator("topic")
    @classmethod
    def validate_topic_field(cls, value: str) -> str:
        return validate_topic(value)


class ChatRequest(BaseModel):
    message: str


# ─────────────────────────────────────────────────────────────────────────────
# ROUTES
# ─────────────────────────────────────────────────────────────────────────────
@app.get("/")
async def root():
    return {"status": "online", "message": "ResearchPilot AI Core is running.", "docs": "/docs"}


@app.get("/api/v1/health")
async def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database health check failed",
        )
    return {"status": "online", "database": "ok", "message": "ResearchPilot AI Core is running.", "docs": "/docs"}


@app.post("/api/v1/upload", dependencies=[Depends(upload_rate_limiter)])
async def upload_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    row = await storage.upload_file_to_supabase(db, user_id=current_user.id, file=file)
    return {
        "id": row.id,
        "filename": row.filename,
        "mime_type": row.mime_type,
        "size": row.size,
        "storage_path": row.storage_path,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@app.get("/api/v1/uploads/{upload_id}/signed-url")
async def get_upload_signed_url(
    upload_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    return await storage.create_signed_download_url(
        db,
        upload_id=upload_id,
        user_id=current_user.id,
    )


@app.get("/api/v1/sessions")
async def get_sessions(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    sessions = (
        db.query(models.ResearchSession)
        .filter(models.ResearchSession.user_id == current_user.id)
        .order_by(models.ResearchSession.created_at.desc())
        .all()
    )

    result = []
    for s in sessions:
        result.append(
            {
                "id": s.id,
                "query": s.topic,
                "agents": 5,
                "papers": s.papers_count if s.papers_count else 0,
                "time": s.time_taken if s.time_taken else "0s",
                "status": s.status,
                "date": s.created_at.strftime("%Y-%m-%d %H:%M") if s.created_at else "Just now",
                "report": s.ai_analysis,
            }
        )
    return result


@app.delete("/api/v1/sessions/{session_id}")
async def delete_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    session = (
        db.query(models.ResearchSession)
        .filter(
            models.ResearchSession.id == session_id,
            models.ResearchSession.user_id == current_user.id,
        )
        .first()
    )

    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    db.delete(session)
    db.commit()
    return {"status": "success", "message": "Session deleted successfully"}


# ─────────────────────────────────────────────────────────────────────────────
# Background Research Workflow + Replayable SSE Endpoints
# ─────────────────────────────────────────────────────────────────────────────
@app.post("/research/attachments", dependencies=[Depends(upload_rate_limiter)])
async def upload_research_attachment(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    row = await storage.save_research_attachment(db, user_id=current_user.id, file=file)
    return {
        "id": row.id,
        "filename": row.filename,
        "mime_type": row.mime_type,
        "size": row.size,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@app.post("/research", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(research_rate_limiter)])
async def start_research(
    payload: StartResearchRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    unique_upload_ids = list(dict.fromkeys(payload.upload_ids or []))
    owned_uploads: list[models.Upload] = []
    if unique_upload_ids:
        owned_uploads = (
            db.query(models.Upload)
            .filter(
                models.Upload.id.in_(unique_upload_ids),
                models.Upload.user_id == current_user.id,
            )
            .all()
        )
        if len(owned_uploads) != len(unique_upload_ids):
            raise HTTPException(status_code=404, detail="Attachment not found")

    session = create_research_session(db, current_user.id, payload.topic)
    if owned_uploads:
        for up in owned_uploads:
            up.session_id = session.id
        db.commit()

    append_progress_event(
        db,
        session.id,
        agent="System",
        status="queued",
        message="Research session queued.",
    )
    _schedule_mission(session.id, payload.topic)
    return {"session_id": session.id}


@app.get("/research/{session_id}")
async def get_research_session(
    session: models.ResearchSession = Depends(get_owned_session),
):
    return {
        "id": session.id,
        "topic": session.topic,
        "status": session.status,
        "current_agent": session.current_agent,
        "error": session.error,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "started_at": session.started_at.isoformat() if session.started_at else None,
        "completed_at": session.completed_at.isoformat() if session.completed_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
    }


def _parse_last_event_id(header_val: Optional[str], query_val: Optional[int]) -> int:
    if header_val is not None and header_val.strip() != "":
        try:
            return max(0, int(header_val.strip()))
        except ValueError:
            return 0
    if query_val is not None:
        return max(0, int(query_val))
    return 0


@app.get("/research/{session_id}/events")
async def stream_research_events(
    request: Request,
    last_event_id: Optional[int] = Query(None),
    session: models.ResearchSession = Depends(get_owned_session),
):
    start_seq = _parse_last_event_id(request.headers.get("last-event-id"), last_event_id)
    session_id = session.id

    async def event_generator():
        last_seq = start_seq
        waiter = register_session_waiter(session_id)
        try:
            while True:
                waiter.clear()
                with _open_db_session() as stream_db:
                    events = get_events_after(stream_db, session_id, last_seq)
                    row = (
                        stream_db.query(models.ResearchSession)
                        .filter(models.ResearchSession.id == session_id)
                        .first()
                    )
                    current_status = row.status if row else "failed"

                for ev in events:
                    yield format_sse_event(ev)
                    last_seq = ev.seq

                if current_status in ("completed", "failed"):
                    with _open_db_session() as stream_db:
                        tail_events = get_events_after(stream_db, session_id, last_seq)
                    for ev in tail_events:
                        yield format_sse_event(ev)
                        last_seq = ev.seq
                    break

                if await request.is_disconnected():
                    break

                try:
                    await asyncio.wait_for(waiter.wait(), timeout=0.5)
                except asyncio.TimeoutError:
                    pass
        finally:
            unregister_session_waiter(session_id, waiter)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/research/{session_id}/sources")
async def get_session_sources(
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(models.Source)
        .filter(models.Source.session_id == session.id)
        .order_by(models.Source.id.asc())
        .all()
    )
    return [
        {
            "id": s.id,
            "source_key": s.source_key,
            "type": s.type,
            "title": s.title,
            "url": s.url,
            "authors": s.authors,
            "published_date": s.published_date,
            "snippet": s.snippet,
            "retrieved_at": s.retrieved_at.isoformat() if s.retrieved_at else None,
        }
        for s in rows
    ]


@app.get("/research/{session_id}/findings")
async def get_session_findings(
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(models.Finding)
        .options(joinedload(models.Finding.source_links).joinedload(models.FindingSource.source))
        .filter(models.Finding.session_id == session.id)
        .order_by(models.Finding.position.asc(), models.Finding.id.asc())
        .all()
    )
    return [
        {
            "id": f.id,
            "kind": f.kind,
            "statement": f.statement,
            "position": f.position,
            "source_keys": [link.source.source_key for link in f.source_links if link.source],
        }
        for f in rows
    ]


@app.get("/research/{session_id}/hypotheses")
async def get_session_hypotheses(
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(models.Hypothesis)
        .options(
            joinedload(models.Hypothesis.evidence_links).joinedload(
                models.HypothesisEvidence.finding
            )
        )
        .filter(models.Hypothesis.session_id == session.id)
        .order_by(models.Hypothesis.position.asc(), models.Hypothesis.id.asc())
        .all()
    )
    return [
        {
            "id": h.id,
            "position": h.position,
            "statement": h.statement,
            "independent_variable": h.independent_variable,
            "dependent_variable": h.dependent_variable,
            "verification_method": h.verification_method,
            "evidence": [
                {
                    "finding_id": link.finding_id,
                    "rank": link.rank,
                    "score": link.score,
                    "statement": link.finding.statement if link.finding else None,
                    "kind": link.finding.kind if link.finding else None,
                }
                for link in sorted(
                    h.evidence_links,
                    key=lambda ev: (ev.rank if ev.rank is not None else 999, ev.finding_id),
                )
            ],
        }
        for h in rows
    ]


@app.post("/research/{session_id}/retry", status_code=status.HTTP_202_ACCEPTED)
async def retry_research_session(
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    if session.status != "failed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only failed research sessions can be retried.",
        )

    reset_session_for_retry(db, session.id)
    append_progress_event(
        db,
        session.id,
        agent="System",
        status="queued",
        message="Research session re-queued for retry.",
    )
    _schedule_mission(session.id, session.topic)
    return {"session_id": session.id, "status": "queued"}


# ─────────────────────────────────────────────────────────────────────────────
# Chat Endpoint
# ─────────────────────────────────────────────────────────────────────────────
@app.post("/api/v1/chat", dependencies=[Depends(chat_rate_limiter)])
async def chat_with_pilot(
    request: ChatRequest,
    current_user: models.User = Depends(get_current_user),
):
    from agents.core.llm_client import get_shared_client

    client = get_shared_client()
    response = await asyncio.to_thread(
        client.generate,
        request.message,
        "You are Pilot Assistant, an AI built into the ResearchPilot dashboard to help users understand their research reports or answer quick questions. Keep answers concise, and use markdown where helpful.",
    )
    return {"response": response}


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000)
