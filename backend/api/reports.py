"""Report draft, optimistic save, and version history API endpoints."""
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.deps_ownership import get_owned_session
from app import models
from app.database import get_db
from services import versions as version_service


router = APIRouter(prefix="/research", tags=["reports"])


class ReportResponse(BaseModel):
    original_markdown: str
    draft_doc: Optional[dict[str, Any]] = None
    revision: int
    updated_at: datetime


class DraftSaveRequest(BaseModel):
    draft_doc: dict[str, Any]
    base_revision: int


class DraftSaveResponse(BaseModel):
    revision: int
    saved_at: datetime


class ManualVersionRequest(BaseModel):
    doc: Optional[dict[str, Any]] = None


class VersionSummaryResponse(BaseModel):
    version_no: int
    trigger: str
    created_at: datetime


class VersionDetailResponse(BaseModel):
    version_no: int
    doc: dict[str, Any]
    trigger: str
    created_at: datetime


class RestoreResponse(BaseModel):
    draft_doc: dict[str, Any]
    revision: int
    restored_from: int
    pre_restore_version_no: Optional[int] = None
    saved_at: datetime


@router.get("/{session_id}/report", response_model=ReportResponse)
def get_report(
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    """Fetch the original markdown and editable draft for an owned research session."""
    try:
        report = version_service.get_report_for_session(db, session.id)
    except version_service.ReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return ReportResponse(
        original_markdown=report.original_markdown,
        draft_doc=report.draft_doc,
        revision=report.revision,
        updated_at=report.updated_at,
    )


@router.put("/{session_id}/report/draft", response_model=DraftSaveResponse)
def save_report_draft(
    payload: DraftSaveRequest,
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    """Save report draft with optimistic locking and 10-minute auto-versioning."""
    try:
        report, _ = version_service.save_draft(
            db,
            session.id,
            draft_doc=payload.draft_doc,
            base_revision=payload.base_revision,
        )
    except version_service.DraftTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except version_service.ReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except version_service.RevisionConflictError as exc:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "detail": str(exc),
                "revision": exc.current_revision,
            },
        )

    return DraftSaveResponse(revision=report.revision, saved_at=report.updated_at)


@router.get("/{session_id}/report/versions", response_model=list[VersionSummaryResponse])
def list_report_versions(
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    """List saved versions for a session report ordered by version_no DESC."""
    try:
        items = version_service.list_versions(db, session.id)
    except version_service.ReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return [
        VersionSummaryResponse(
            version_no=v.version_no,
            trigger=v.trigger,
            created_at=v.created_at,
        )
        for v in items
    ]


@router.post(
    "/{session_id}/report/versions",
    response_model=VersionSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_manual_report_version(
    payload: Optional[ManualVersionRequest] = Body(default=None),
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    """Create an explicit manual version snapshot."""
    try:
        version = version_service.create_manual_version(
            db,
            session.id,
            doc=payload.doc if payload else None,
        )
    except version_service.ReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except version_service.EmptySnapshotError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except version_service.DraftTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc

    return VersionSummaryResponse(
        version_no=version.version_no,
        trigger=version.trigger,
        created_at=version.created_at,
    )


@router.get("/{session_id}/report/versions/{version_no}", response_model=VersionDetailResponse)
def get_report_version(
    version_no: int,
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    """Fetch full document JSON for a single report version."""
    try:
        version = version_service.get_version(db, session.id, version_no)
    except (version_service.ReportNotFoundError, version_service.VersionNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return VersionDetailResponse(
        version_no=version.version_no,
        doc=version.doc,
        trigger=version.trigger,
        created_at=version.created_at,
    )


@router.post(
    "/{session_id}/report/versions/{version_no}/restore",
    response_model=RestoreResponse,
)
def restore_report_version(
    version_no: int,
    session: models.ResearchSession = Depends(get_owned_session),
    db: Session = Depends(get_db),
):
    """Atomically snapshot current draft as pre_restore and restore target version."""
    try:
        result = version_service.restore_version(db, session.id, version_no)
    except (version_service.ReportNotFoundError, version_service.VersionNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return RestoreResponse(**result)
