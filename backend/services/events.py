"""ProgressEvent persistence, monotonic sequencing, and SSE notification helpers."""
import asyncio
from collections import defaultdict
import json
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models

_session_waiters: dict[int, set[asyncio.Event]] = defaultdict(set)


def register_session_waiter(session_id: int) -> asyncio.Event:
    ev = asyncio.Event()
    _session_waiters[session_id].add(ev)
    return ev


def unregister_session_waiter(session_id: int, ev: asyncio.Event) -> None:
    waiters = _session_waiters.get(session_id)
    if not waiters:
        return
    waiters.discard(ev)
    if not waiters:
        _session_waiters.pop(session_id, None)


def notify_session_waiters(session_id: int) -> None:
    for ev in list(_session_waiters.get(session_id, ())):
        ev.set()


def append_progress_event(
    db: Session,
    session_id: int,
    agent: str,
    status: str,
    message: Optional[str] = None,
) -> models.ProgressEvent:
    """Append a monotonic ProgressEvent row and commit immediately for SSE readers."""
    max_seq = (
        db.query(func.max(models.ProgressEvent.seq))
        .filter(models.ProgressEvent.session_id == session_id)
        .scalar()
        or 0
    )
    event = models.ProgressEvent(
        session_id=session_id,
        seq=int(max_seq) + 1,
        agent=agent,
        status=status,
        message=message,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    notify_session_waiters(session_id)
    return event


def get_events_after(
    db: Session,
    session_id: int,
    last_seq: int = 0,
) -> list[models.ProgressEvent]:
    """Return ordered ProgressEvent rows for session_id with seq > last_seq."""
    return (
        db.query(models.ProgressEvent)
        .filter(
            models.ProgressEvent.session_id == session_id,
            models.ProgressEvent.seq > last_seq,
        )
        .order_by(models.ProgressEvent.seq.asc())
        .all()
    )


def serialize_progress_event(event: models.ProgressEvent) -> dict:
    return {
        "seq": event.seq,
        "agent": event.agent,
        "status": event.status,
        "message": event.message,
        "at": event.created_at.isoformat() if event.created_at else None,
    }


def format_sse_event(event: models.ProgressEvent) -> str:
    payload = json.dumps(serialize_progress_event(event))
    return f"id: {event.seq}\ndata: {payload}\n\n"
