"""Idempotent data migration script: SQLite (backend/test.db) -> PostgreSQL.

Preserves user and research_session IDs and password hashes, maps legacy status
values ('processing' -> 'running', 'pending' -> 'queued'), resets PostgreSQL
serial sequences, and prints source vs destination row counts.
"""
import argparse
import os
import sqlite3
import sys
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.database import _get_database_url, build_engine  # noqa: E402
from app.models import ResearchSession, User  # noqa: E402

STATUS_MAP = {
    "processing": "running",
    "pending": "queued",
    "queued": "queued",
    "running": "running",
    "completed": "completed",
    "failed": "failed",
}


def map_status(raw_status: Optional[str]) -> str:
    """Map legacy SQLite status values to PostgreSQL CHECK constraint values."""
    normalized = (raw_status or "queued").strip().lower()
    if normalized not in STATUS_MAP:
        raise ValueError(f"Unsupported research_session status: {raw_status!r}")
    return STATUS_MAP[normalized]


def parse_sqlite_timestamp(raw_ts) -> Optional[datetime]:
    """Parse SQLite timestamp strings into timezone-aware UTC datetimes."""
    if raw_ts is None:
        return None
    if isinstance(raw_ts, datetime):
        return raw_ts if raw_ts.tzinfo else raw_ts.replace(tzinfo=timezone.utc)
    if isinstance(raw_ts, str):
        cleaned = raw_ts.strip()
        if not cleaned:
            return None
        try:
            dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        except ValueError:
            dt = datetime.strptime(cleaned, "%Y-%m-%d %H:%M:%S")
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    raise ValueError(f"Unsupported timestamp value: {raw_ts!r}")


def reset_sequences(conn) -> None:
    """Reset PostgreSQL serial/identity sequences for migrated tables."""
    for table_name in ("users", "research_sessions"):
        conn.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), "
                f"COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM {table_name};"
            )
        )


def migrate_sqlite_to_postgres(
    sqlite_path: str,
    database_url: Optional[str] = None,
) -> dict:
    """Copy users and research_sessions from SQLite into PostgreSQL idempotently."""
    if not os.path.exists(sqlite_path):
        raise FileNotFoundError(f"SQLite database not found: {sqlite_path}")

    sqlite_conn = sqlite3.connect(sqlite_path)
    sqlite_conn.row_factory = sqlite3.Row
    try:
        user_rows = sqlite_conn.execute(
            "SELECT id, email, hashed_password FROM users ORDER BY id"
        ).fetchall()
        session_rows = sqlite_conn.execute(
            "SELECT id, user_id, topic, query, status, ai_analysis, papers_count, "
            "time_taken, created_at FROM research_sessions ORDER BY id"
        ).fetchall()
    finally:
        sqlite_conn.close()

    target_url = database_url or _get_database_url()
    pg_engine = build_engine(target_url)

    try:
        with pg_engine.begin() as conn:
            if user_rows:
                user_payloads = [
                    {
                        "id": row["id"],
                        "email": row["email"],
                        "hashed_password": row["hashed_password"],
                    }
                    for row in user_rows
                ]
                stmt = pg_insert(User.__table__).values(user_payloads).on_conflict_do_nothing()
                conn.execute(stmt)

            if session_rows:
                session_payloads = []
                for row in session_rows:
                    created_dt = parse_sqlite_timestamp(row["created_at"]) or datetime.now(
                        timezone.utc
                    )
                    session_payloads.append(
                        {
                            "id": row["id"],
                            "user_id": row["user_id"],
                            "topic": row["topic"] or row["query"] or "Untitled Research",
                            "query": row["query"],
                            "status": map_status(row["status"]),
                            "ai_analysis": row["ai_analysis"],
                            "papers_count": row["papers_count"] if row["papers_count"] is not None else 0,
                            "time_taken": row["time_taken"],
                            "created_at": created_dt,
                        }
                    )
                stmt = (
                    pg_insert(ResearchSession.__table__)
                    .values(session_payloads)
                    .on_conflict_do_nothing()
                )
                conn.execute(stmt)

            reset_sequences(conn)

            dest_users = conn.execute(select(func.count()).select_from(User)).scalar_one()
            dest_sessions = conn.execute(
                select(func.count()).select_from(ResearchSession)
            ).scalar_one()
    finally:
        pg_engine.dispose()

    stats = {
        "source_users": len(user_rows),
        "dest_users": dest_users,
        "source_sessions": len(session_rows),
        "dest_sessions": dest_sessions,
    }
    print(
        f"Migration complete: "
        f"users (sqlite={stats['source_users']} -> postgres={stats['dest_users']}), "
        f"research_sessions (sqlite={stats['source_sessions']} -> postgres={stats['dest_sessions']})"
    )
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Migrate users and research_sessions from SQLite to PostgreSQL."
    )
    parser.add_argument(
        "--sqlite-path",
        default=os.path.join(BACKEND_DIR, "test.db"),
        help="Path to the source SQLite database (default: backend/test.db).",
    )
    parser.add_argument(
        "--database-url",
        default=None,
        help="Optional target PostgreSQL URL override (defaults to DATABASE_URL env var).",
    )
    args = parser.parse_args()
    migrate_sqlite_to_postgres(args.sqlite_path, args.database_url)


if __name__ == "__main__":
    main()
