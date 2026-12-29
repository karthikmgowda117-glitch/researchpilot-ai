"""Report draft persistence, optimistic locking, and version history service."""
import copy
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models

MAX_DRAFT_BYTES = 512 * 1024  # 512 KB
AUTO_VERSION_INTERVAL = timedelta(minutes=10)


class ReportNotFoundError(Exception):
    """Raised when a session does not have a generated report."""


class VersionNotFoundError(Exception):
    """Raised when a requested report version number does not exist."""


class DraftTooLargeError(Exception):
    """Raised when a serialized draft exceeds MAX_DRAFT_BYTES."""


class EmptySnapshotError(Exception):
    """Raised when creating a manual snapshot with no draft content available."""


class RevisionConflictError(Exception):
    """Raised when optimistic locking detects a stale base_revision."""

    def __init__(self, current_revision: int):
        super().__init__(f"Draft conflict: current revision is {current_revision}.")
        self.current_revision = current_revision


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate_payload_size(doc: dict[str, Any]) -> None:
    serialized = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(serialized) > MAX_DRAFT_BYTES:
        raise DraftTooLargeError(
            f"Draft payload size ({len(serialized)} bytes) exceeds {MAX_DRAFT_BYTES} byte limit."
        )


def _next_version_no(db: Session, report_id: int) -> int:
    max_version = (
        db.query(func.max(models.ReportVersion.version_no))
        .filter(models.ReportVersion.report_id == report_id)
        .scalar()
    )
    return (max_version or 0) + 1


def _get_report(db: Session, session_id: int, for_update: bool = False) -> models.Report:
    query = db.query(models.Report).filter(models.Report.session_id == session_id)
    if for_update:
        query = query.with_for_update()
    report = query.first()
    if report is None:
        raise ReportNotFoundError("Report not found for this research session.")
    return report


def get_report_for_session(db: Session, session_id: int) -> models.Report:
    """Fetch the report row for an owned session or raise ReportNotFoundError."""
    return _get_report(db, session_id, for_update=False)


def save_draft(
    db: Session,
    session_id: int,
    draft_doc: dict[str, Any],
    base_revision: int,
    now: datetime | None = None,
) -> tuple[models.Report, models.ReportVersion | None]:
    """Save report draft with optimistic locking and 10-minute throttled auto-snapshot."""
    _validate_payload_size(draft_doc)

    report = _get_report(db, session_id, for_update=True)
    if report.revision != base_revision:
        raise RevisionConflictError(report.revision)

    ts = _ensure_utc(now) or datetime.now(timezone.utc)
    report.draft_doc = copy.deepcopy(draft_doc)
    report.revision = report.revision + 1
    report.updated_at = ts

    latest_auto = (
        db.query(models.ReportVersion)
        .filter(
            models.ReportVersion.report_id == report.id,
            models.ReportVersion.trigger == "auto",
        )
        .order_by(models.ReportVersion.version_no.desc())
        .first()
    )

    should_snapshot = latest_auto is None
    if latest_auto is not None:
        last_ts = _ensure_utc(latest_auto.created_at)
        if last_ts is None or (ts - last_ts) >= AUTO_VERSION_INTERVAL:
            should_snapshot = True

    auto_version: models.ReportVersion | None = None
    if should_snapshot:
        auto_version = models.ReportVersion(
            report_id=report.id,
            version_no=_next_version_no(db, report.id),
            doc=copy.deepcopy(draft_doc),
            trigger="auto",
            created_at=ts,
        )
        db.add(auto_version)

    db.commit()
    db.refresh(report)
    if auto_version is not None:
        db.refresh(auto_version)
    return report, auto_version


def list_versions(db: Session, session_id: int) -> list[models.ReportVersion]:
    """List report versions ordered from newest to oldest."""
    report = _get_report(db, session_id, for_update=False)
    return (
        db.query(models.ReportVersion)
        .filter(models.ReportVersion.report_id == report.id)
        .order_by(models.ReportVersion.version_no.desc())
        .all()
    )


def create_manual_version(
    db: Session,
    session_id: int,
    doc: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> models.ReportVersion:
    """Insert a manual version snapshot from explicit doc or current draft_doc."""
    report = _get_report(db, session_id, for_update=True)
    doc_to_save = doc if doc is not None else report.draft_doc
    if doc_to_save is None:
        raise EmptySnapshotError("No draft document available to snapshot.")
    _validate_payload_size(doc_to_save)

    ts = _ensure_utc(now) or datetime.now(timezone.utc)
    version = models.ReportVersion(
        report_id=report.id,
        version_no=_next_version_no(db, report.id),
        doc=copy.deepcopy(doc_to_save),
        trigger="manual",
        created_at=ts,
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return version


def get_version(db: Session, session_id: int, version_no: int) -> models.ReportVersion:
    """Fetch a single version snapshot by version_no."""
    report = _get_report(db, session_id, for_update=False)
    version = (
        db.query(models.ReportVersion)
        .filter(
            models.ReportVersion.report_id == report.id,
            models.ReportVersion.version_no == version_no,
        )
        .first()
    )
    if version is None:
        raise VersionNotFoundError(f"Version {version_no} not found.")
    return version


def restore_version(
    db: Session,
    session_id: int,
    version_no: int,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Atomically snapshot current draft as pre_restore and restore target version."""
    report = _get_report(db, session_id, for_update=True)
    target = (
        db.query(models.ReportVersion)
        .filter(
            models.ReportVersion.report_id == report.id,
            models.ReportVersion.version_no == version_no,
        )
        .first()
    )
    if target is None:
        raise VersionNotFoundError(f"Version {version_no} not found.")

    ts = _ensure_utc(now) or datetime.now(timezone.utc)
    pre_restore_version_no: int | None = None
    if report.draft_doc is not None:
        pre_restore_version_no = _next_version_no(db, report.id)
        pre_restore = models.ReportVersion(
            report_id=report.id,
            version_no=pre_restore_version_no,
            doc=copy.deepcopy(report.draft_doc),
            trigger="pre_restore",
            created_at=ts,
        )
        db.add(pre_restore)
        db.flush()

    report.draft_doc = copy.deepcopy(target.doc)
    report.revision = report.revision + 1
    report.updated_at = ts

    db.commit()
    db.refresh(report)
    return {
        "draft_doc": report.draft_doc,
        "revision": report.revision,
        "restored_from": target.version_no,
        "pre_restore_version_no": pre_restore_version_no,
        "saved_at": report.updated_at,
    }
