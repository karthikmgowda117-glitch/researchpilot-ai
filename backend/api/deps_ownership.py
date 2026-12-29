"""Ownership dependency ensuring users can only access their own ResearchSessions."""
from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.services.auth_service import get_current_user


def get_owned_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> models.ResearchSession:
    session = (
        db.query(models.ResearchSession)
        .filter(
            models.ResearchSession.id == session_id,
            models.ResearchSession.user_id == current_user.id,
        )
        .first()
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research session not found",
        )
    return session
