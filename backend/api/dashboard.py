"""Dashboard summary, research history, session deletion, and account settings endpoints."""
import math
import os
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.deps_ownership import get_owned_session
from app import models
from app.database import get_db
from app.services.auth_service import AuthService, get_current_user


router = APIRouter(tags=["dashboard"])


class UpdateAccountRequest(BaseModel):
    email: EmailStr


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    """Serialize a datetime to ISO 8601 format, or return None."""
    return dt.isoformat() if dt is not None else None


@router.get("/dashboard/summary")
def get_dashboard_summary(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Return SQL-aggregated counts, up to 5 recent sessions, and any active running session."""
    sessions_sq = (
        select(func.count(models.ResearchSession.id))
        .where(models.ResearchSession.user_id == current_user.id)
        .scalar_subquery()
    )
    reports_sq = (
        select(func.count(models.Report.id))
        .select_from(models.Report)
        .join(models.ResearchSession, models.Report.session_id == models.ResearchSession.id)
        .where(models.ResearchSession.user_id == current_user.id)
        .scalar_subquery()
    )
    sources_sq = (
        select(func.count(models.Source.id))
        .select_from(models.Source)
        .join(models.ResearchSession, models.Source.session_id == models.ResearchSession.id)
        .where(models.ResearchSession.user_id == current_user.id)
        .scalar_subquery()
    )
    hypotheses_sq = (
        select(func.count(models.Hypothesis.id))
        .select_from(models.Hypothesis)
        .join(models.ResearchSession, models.Hypothesis.session_id == models.ResearchSession.id)
        .where(models.ResearchSession.user_id == current_user.id)
        .scalar_subquery()
    )

    counts = db.execute(
        select(
            sessions_sq.label("sessions"),
            reports_sq.label("reports"),
            sources_sq.label("sources"),
            hypotheses_sq.label("hypotheses"),
        )
    ).one()

    recent_rows = (
        db.query(models.ResearchSession)
        .filter(models.ResearchSession.user_id == current_user.id)
        .order_by(models.ResearchSession.created_at.desc(), models.ResearchSession.id.desc())
        .limit(5)
        .all()
    )

    running_row = (
        db.query(models.ResearchSession)
        .filter(
            models.ResearchSession.user_id == current_user.id,
            models.ResearchSession.status == "running",
        )
        .order_by(models.ResearchSession.created_at.desc(), models.ResearchSession.id.desc())
        .first()
    )

    return {
        "sessions": int(counts.sessions or 0),
        "reports": int(counts.reports or 0),
        "sources": int(counts.sources or 0),
        "hypotheses": int(counts.hypotheses or 0),
        "recent": [
            {
                "id": s.id,
                "topic": s.topic,
                "status": s.status,
                "current_agent": s.current_agent,
                "created_at": _iso(s.created_at),
                "time_taken": s.time_taken,
            }
            for s in recent_rows
        ],
        "running": (
            {
                "id": running_row.id,
                "topic": running_row.topic,
                "status": running_row.status,
                "current_agent": running_row.current_agent,
                "started_at": _iso(running_row.started_at),
            }
            if running_row is not None
            else None
        ),
    }


@router.get("/research")
def list_research_sessions(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    status_param: Optional[str] = Query(None, alias="status"),
    q: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Return paginated, searchable, status-filtered research sessions owned by current_user."""
    query = db.query(models.ResearchSession).filter(
        models.ResearchSession.user_id == current_user.id
    )

    if status_param is not None and status_param.strip() and status_param.strip().lower() != "all":
        query = query.filter(models.ResearchSession.status == status_param.strip())

    if q is not None and q.strip():
        escaped = (
            q.strip()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        query = query.filter(models.ResearchSession.topic.ilike(f"%{escaped}%", escape="\\"))

    total = query.count()
    total_pages = math.ceil(total / page_size) if total > 0 else 0

    rows = (
        query.order_by(models.ResearchSession.created_at.desc(), models.ResearchSession.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return {
        "items": [
            {
                "id": s.id,
                "topic": s.topic,
                "status": s.status,
                "current_agent": s.current_agent,
                "created_at": _iso(s.created_at),
                "completed_at": _iso(s.completed_at),
                "time_taken": s.time_taken,
            }
            for s in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.delete("/research/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_research_session(
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    """Delete an owned non-running session, its stored upload files, and cascaded child rows."""
    if session.status == "running":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete a running research session.",
        )

    for upload in list(session.uploads):
        if upload.storage_path and os.path.exists(upload.storage_path):
            try:
                os.remove(upload.storage_path)
            except OSError:
                pass

    db.delete(session)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me")
def get_account(current_user: models.User = Depends(get_current_user)):
    """Return the authenticated user's id and email."""
    return {"id": current_user.id, "email": current_user.email}


@router.patch("/me")
def update_account(
    payload: UpdateAccountRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Update the authenticated user's email after checking uniqueness."""
    new_email = str(payload.email).strip()
    conflict = (
        db.query(models.User)
        .filter(
            models.User.email == new_email,
            models.User.id != current_user.id,
        )
        .first()
    )
    if conflict is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered to another account.",
        )

    current_user.email = new_email
    db.commit()
    db.refresh(current_user)
    return {"id": current_user.id, "email": current_user.email}


@router.post("/me/password")
def change_password(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Verify current password and update the authenticated user's password hash."""
    if not AuthService.verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    current_user.hashed_password = AuthService.get_password_hash(payload.new_password)
    db.commit()
    return {"status": "success", "message": "Password updated successfully"}
