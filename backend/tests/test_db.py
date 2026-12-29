"""PostgreSQL schema, constraints, triggers, RLS, migration, and API integration tests.

Requires TEST_DATABASE_URL pointing to a dedicated test PostgreSQL database.
Refuses to run if TEST_DATABASE_URL is missing or matches DATABASE_URL.
"""
import os
import sqlite3
import sys

import pytest
from alembic import command
from alembic.config import Config
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

# Load backend/.env without overriding explicit environment variables.
load_dotenv(os.path.join(BACKEND_DIR, ".env"), override=False)

from app.database import (  # noqa: E402
    _get_connect_args,
    _get_database_url,
    build_engine,
    get_db,
    normalize_database_url,
)
from app.models import (  # noqa: E402
    Finding,
    FindingSource,
    Hypothesis,
    HypothesisEvidence,
    ProgressEvent,
    Report,
    ReportVersion,
    ResearchQuery,
    ResearchSession,
    Source,
    Upload,
    User,
)
from scripts.migrate_sqlite import migrate_sqlite_to_postgres  # noqa: E402

APP_TABLES = [
    "users",
    "research_sessions",
    "research_queries",
    "sources",
    "findings",
    "finding_sources",
    "hypotheses",
    "hypothesis_evidence",
    "reports",
    "report_versions",
    "progress_events",
    "uploads",
]


def _get_validated_test_url() -> str:
    raw_test_url = os.getenv("TEST_DATABASE_URL", "").strip()
    if not raw_test_url:
        raise RuntimeError(
            "TEST_DATABASE_URL is not set. Set TEST_DATABASE_URL to a dedicated "
            "PostgreSQL test database before running backend/tests/test_db.py."
        )

    test_url = normalize_database_url(raw_test_url)
    if not test_url.startswith("postgresql+psycopg://"):
        raise RuntimeError("TEST_DATABASE_URL must be a PostgreSQL connection string.")

    raw_prod_url = os.getenv("DATABASE_URL", "").strip()
    if raw_prod_url:
        prod_url = normalize_database_url(raw_prod_url)
        if raw_test_url == raw_prod_url or test_url == prod_url:
            raise RuntimeError(
                "Refusing to run tests: TEST_DATABASE_URL must NOT equal DATABASE_URL."
            )

    return test_url


@pytest.fixture(scope="session")
def test_db_context():
    """Apply Alembic migrations cleanly to TEST_DATABASE_URL for the test session."""
    test_url = _get_validated_test_url()
    alembic_cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    alembic_cfg.attributes["sqlalchemy.url"] = test_url

    # Start from a clean schema on the test database.
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")

    engine = build_engine(test_url)
    SessionTesting = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    try:
        yield {
            "url": test_url,
            "engine": engine,
            "SessionLocal": SessionTesting,
            "alembic_cfg": alembic_cfg,
        }
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(test_db_context):
    """Provide a clean ORM session and truncate user/session tables after each test."""
    SessionTesting = test_db_context["SessionLocal"]
    session = SessionTesting()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        with test_db_context["engine"].begin() as conn:
            conn.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE;"))


def test_database_url_normalization_and_missing_check(monkeypatch):
    with pytest.raises(RuntimeError):
        normalize_database_url("")

    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError):
        _get_database_url()

    assert (
        normalize_database_url("postgres://u:p@host:5432/db")
        == "postgresql+psycopg://u:p@host:5432/db"
    )
    assert (
        normalize_database_url("postgresql://u:p@host:5432/db")
        == "postgresql+psycopg://u:p@host:5432/db"
    )
    assert _get_connect_args("postgresql+psycopg://u:p@host:5432/db") == {"sslmode": "require"}
    assert _get_connect_args("postgresql+psycopg://u:p@host:5432/db?sslmode=require") == {}


def test_alembic_upgrade_downgrade_rls_and_trigger(test_db_context):
    engine = test_db_context["engine"]
    alembic_cfg = test_db_context["alembic_cfg"]

    try:
        with engine.connect() as conn:
            existing_tables = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = 'public';"
                    )
                )
            }
            for table in APP_TABLES + ["alembic_version"]:
                assert table in existing_tables, f"Missing table: {table}"

            rls_rows = dict(
                conn.execute(
                    text(
                        "SELECT c.relname, c.relrowsecurity "
                        "FROM pg_class c "
                        "JOIN pg_namespace n ON n.oid = c.relnamespace "
                        "WHERE n.nspname = 'public' AND c.relkind = 'r';"
                    )
                ).fetchall()
            )
            for table in APP_TABLES + ["alembic_version"]:
                assert rls_rows.get(table) is True, f"RLS not enabled on {table}"

            policies = conn.execute(
                text(
                    "SELECT tablename, policyname FROM pg_policies "
                    "WHERE schemaname = 'public';"
                )
            ).fetchall()
            assert policies == []

        # Verify downgrade drops all app tables and trigger function cleanly.
        command.downgrade(alembic_cfg, "base")
        with engine.connect() as conn:
            remaining_tables = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = 'public';"
                    )
                )
            }
            for table in APP_TABLES:
                assert table not in remaining_tables

            fn_exists = conn.execute(
                text(
                    "SELECT COUNT(*) FROM pg_proc "
                    "WHERE proname = 'prevent_report_original_mutation';"
                )
            ).scalar_one()
            assert fn_exists == 0
    finally:
        command.upgrade(alembic_cfg, "head")


def test_foreign_key_indexes_and_composite_index(test_db_context):
    engine = test_db_context["engine"]
    expected_indexed_fk_columns = {
        ("research_sessions", "user_id"),
        ("research_queries", "session_id"),
        ("sources", "session_id"),
        ("findings", "session_id"),
        ("finding_sources", "finding_id"),
        ("finding_sources", "source_id"),
        ("hypotheses", "session_id"),
        ("hypothesis_evidence", "hypothesis_id"),
        ("hypothesis_evidence", "finding_id"),
        ("reports", "session_id"),
        ("report_versions", "report_id"),
        ("progress_events", "session_id"),
        ("uploads", "user_id"),
        ("uploads", "session_id"),
    }

    with engine.connect() as conn:
        index_rows = conn.execute(
            text(
                "SELECT tablename, indexname, indexdef "
                "FROM pg_indexes WHERE schemaname = 'public';"
            )
        ).fetchall()

    index_defs_by_table = {}
    index_names = set()
    for tablename, indexname, indexdef in index_rows:
        index_names.add(indexname)
        index_defs_by_table.setdefault(tablename, []).append(indexdef)

    assert "ix_research_sessions_user_created" in index_names
    assert any(
        "user_id, created_at DESC" in idx_def
        for idx_def in index_defs_by_table.get("research_sessions", [])
    )

    for table, col in expected_indexed_fk_columns:
        defs = index_defs_by_table.get(table, [])
        assert any(f"({col})" in d or f"({col}," in d for d in defs), (
            f"Missing index on FK {table}.{col}"
        )


def test_check_and_unique_constraints(db_session):
    user = User(email="constraints@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()

    # Invalid session status rejected
    bad_session = ResearchSession(user_id=user.id, topic="Bad", status="processing")
    db_session.add(bad_session)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    user = User(email="constraints@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()
    session = ResearchSession(user_id=user.id, topic="Good", status="queued")
    db_session.add(session)
    db_session.flush()

    # Invalid source type rejected
    db_session.add(Source(session_id=session.id, source_key="k1", type="invalid"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Re-create base user + session cleanly for unique constraint checks
    user = User(email="constraints@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()
    session = ResearchSession(user_id=user.id, topic="Good", status="running")
    db_session.add(session)
    db_session.flush()

    # Duplicate (session_id, source_key) rejected
    db_session.add(Source(session_id=session.id, source_key="s1", type="web", url="https://a.com"))
    db_session.flush()
    db_session.add(Source(session_id=session.id, source_key="s1", type="web", url="https://b.com"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Re-create base user + session for url uniqueness & null urls
    user = User(email="constraints2@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()
    session = ResearchSession(user_id=user.id, topic="Good2", status="completed")
    db_session.add(session)
    db_session.flush()

    # Multiple NULL urls allowed for uploads; duplicate non-null url rejected
    db_session.add(Source(session_id=session.id, source_key="u1", type="upload", url=None))
    db_session.add(Source(session_id=session.id, source_key="u2", type="upload", url=None))
    db_session.add(Source(session_id=session.id, source_key="w1", type="web", url="https://dup.com"))
    db_session.flush()
    db_session.add(Source(session_id=session.id, source_key="w2", type="web", url="https://dup.com"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Findings check constraint, Report unique session_id, ReportVersion trigger & unique, ProgressEvent unique
    user = User(email="constraints3@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()
    session = ResearchSession(user_id=user.id, topic="Good3", status="failed")
    db_session.add(session)
    db_session.flush()

    db_session.add(Finding(session_id=session.id, kind="invalid", statement="bad"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    user = User(email="constraints4@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()
    session = ResearchSession(user_id=user.id, topic="Good4", status="completed")
    db_session.add(session)
    db_session.flush()

    report = Report(session_id=session.id, original_markdown="# Title")
    db_session.add(report)
    db_session.flush()

    db_session.add(Report(session_id=session.id, original_markdown="# Duplicate"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    user = User(email="constraints5@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()
    session = ResearchSession(user_id=user.id, topic="Good5", status="completed")
    db_session.add(session)
    db_session.flush()
    report = Report(session_id=session.id, original_markdown="# Title")
    db_session.add(report)
    db_session.flush()

    db_session.add(ReportVersion(report_id=report.id, version_no=1, doc={}, trigger="bad"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    user = User(email="constraints6@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()
    session = ResearchSession(user_id=user.id, topic="Good6", status="completed")
    db_session.add(session)
    db_session.flush()
    report = Report(session_id=session.id, original_markdown="# Title")
    db_session.add(report)
    db_session.flush()
    db_session.add(ReportVersion(report_id=report.id, version_no=1, doc={}, trigger="manual"))
    db_session.flush()
    db_session.add(ReportVersion(report_id=report.id, version_no=1, doc={}, trigger="auto"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    user = User(email="constraints7@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()
    session = ResearchSession(user_id=user.id, topic="Good7", status="running")
    db_session.add(session)
    db_session.flush()
    db_session.add(ProgressEvent(session_id=session.id, seq=1, agent="Planner", status="active"))
    db_session.flush()
    db_session.add(ProgressEvent(session_id=session.id, seq=1, agent="Search", status="active"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_on_delete_cascade_from_research_session(db_session):
    user = User(email="cascade@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()

    session = ResearchSession(user_id=user.id, topic="Cascade Test", status="completed")
    db_session.add(session)
    db_session.flush()

    rq = ResearchQuery(session_id=session.id, position=0, query="q1")
    src = Source(session_id=session.id, source_key="src1", type="arxiv", title="Paper")
    finding = Finding(session_id=session.id, kind="finding", statement="Fact 1", position=0)
    hyp = Hypothesis(session_id=session.id, position=0, statement="H1")
    rep = Report(session_id=session.id, original_markdown="# Report")
    ev = ProgressEvent(session_id=session.id, seq=1, agent="Planner", status="done")
    up = Upload(
        user_id=user.id,
        session_id=session.id,
        storage_path="/tmp/test.pdf",
        filename="test.pdf",
        mime_type="application/pdf",
        size=123,
    )
    db_session.add_all([rq, src, finding, hyp, rep, ev, up])
    db_session.flush()

    db_session.add(FindingSource(finding_id=finding.id, source_id=src.id))
    db_session.add(
        HypothesisEvidence(hypothesis_id=hyp.id, finding_id=finding.id, rank=1, score=0.95)
    )
    db_session.add(
        ReportVersion(report_id=rep.id, version_no=1, doc={"blocks": []}, trigger="manual")
    )
    db_session.commit()

    session_id = session.id
    # Execute raw SQL DELETE to verify PostgreSQL ON DELETE CASCADE directly.
    db_session.execute(
        text("DELETE FROM research_sessions WHERE id = :sid"),
        {"sid": session_id},
    )
    db_session.commit()

    child_tables = [
        "research_queries",
        "sources",
        "findings",
        "finding_sources",
        "hypotheses",
        "hypothesis_evidence",
        "reports",
        "report_versions",
        "progress_events",
        "uploads",
    ]
    for table in child_tables:
        count = db_session.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()
        assert count == 0, f"Expected 0 rows in {table} after session delete, got {count}"


def test_reports_immutability_trigger(db_session):
    user = User(email="trigger@example.com", hashed_password="hashed_pw")
    db_session.add(user)
    db_session.flush()

    session = ResearchSession(user_id=user.id, topic="Immutability", status="completed")
    db_session.add(session)
    db_session.flush()

    report = Report(
        session_id=session.id,
        original_markdown="# Original Markdown",
        original_json={"sections": [{"title": "Summary"}]},
        draft_doc={"blocks": []},
        revision=0,
    )
    db_session.add(report)
    db_session.commit()

    # Reject mutation to original_markdown
    with pytest.raises(DBAPIError) as exc_info:
        db_session.execute(
            text("UPDATE reports SET original_markdown = :md WHERE id = :rid"),
            {"md": "# Modified", "rid": report.id},
        )
        db_session.commit()
    assert "immutable" in str(exc_info.value).lower()
    db_session.rollback()

    # Reject mutation to original_json
    with pytest.raises(DBAPIError) as exc_info:
        db_session.execute(
            text("UPDATE reports SET original_json = CAST(:js AS jsonb) WHERE id = :rid"),
            {"js": '{"sections": []}', "rid": report.id},
        )
        db_session.commit()
    assert "immutable" in str(exc_info.value).lower()
    db_session.rollback()

    # Allow updates to draft_doc and revision
    db_session.execute(
        text(
            "UPDATE reports SET draft_doc = CAST(:draft AS jsonb), revision = :rev WHERE id = :rid"
        ),
        {"draft": '{"blocks": [{"text": "edited"}]}', "rev": 1, "rid": report.id},
    )
    db_session.commit()

    db_session.expire_all()
    refreshed = db_session.query(Report).filter(Report.id == report.id).one()
    assert refreshed.revision == 1
    assert refreshed.draft_doc == {"blocks": [{"text": "edited"}]}
    assert refreshed.original_markdown == "# Original Markdown"


def test_sqlite_migration_idempotency_and_sequence_reset(test_db_context, db_session, tmp_path):
    sqlite_path = tmp_path / "sample.db"
    conn = sqlite3.connect(sqlite_path)
    try:
        conn.execute(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR, hashed_password VARCHAR)"
        )
        conn.execute(
            "CREATE TABLE research_sessions ("
            "id INTEGER PRIMARY KEY, topic VARCHAR, query VARCHAR, status VARCHAR, "
            "ai_analysis TEXT, papers_count INTEGER, time_taken VARCHAR, "
            "created_at DATETIME DEFAULT CURRENT_TIMESTAMP, user_id INTEGER)"
        )
        conn.execute(
            "INSERT INTO users (id, email, hashed_password) VALUES "
            "(5, 'u5@example.com', 'hash5'), (10, 'u10@example.com', 'hash10')"
        )
        conn.execute(
            "INSERT INTO research_sessions "
            "(id, topic, query, status, ai_analysis, papers_count, time_taken, created_at, user_id) "
            "VALUES "
            "(12, 'Topic A', 'Topic A', 'processing', NULL, 0, NULL, '2026-05-06 14:19:37', 5), "
            "(20, 'Topic B', 'Topic B', 'pending', '# Done', 7, '4s', '2026-05-07 09:00:00', 10)"
        )
        conn.commit()
    finally:
        conn.close()

    test_url = test_db_context["url"]
    first_run = migrate_sqlite_to_postgres(str(sqlite_path), database_url=test_url)
    second_run = migrate_sqlite_to_postgres(str(sqlite_path), database_url=test_url)

    assert first_run == {
        "source_users": 2,
        "dest_users": 2,
        "source_sessions": 2,
        "dest_sessions": 2,
    }
    assert second_run == first_run

    s12 = db_session.query(ResearchSession).filter(ResearchSession.id == 12).one()
    s20 = db_session.query(ResearchSession).filter(ResearchSession.id == 20).one()
    assert s12.status == "running"
    assert s20.status == "queued"

    # Insert without explicit IDs to verify sequence reset prevents PK collisions.
    new_user = User(email="u11@example.com", hashed_password="hash11")
    db_session.add(new_user)
    db_session.flush()
    assert new_user.id == 11

    new_session = ResearchSession(user_id=new_user.id, topic="Topic C", status="queued")
    db_session.add(new_session)
    db_session.flush()
    assert new_session.id == 21
    db_session.commit()


def test_existing_auth_and_session_api_flow(test_db_context, db_session):
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    import main
    from services import security

    security.reset_rate_limits()
    SessionTesting = test_db_context["SessionLocal"]

    def override_get_db():
        db = SessionTesting()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(main.app)

        assert client.get("/").status_code == 200
        assert client.get("/api/v1/health").status_code == 200

        reg_resp = client.post(
            "/auth/register",
            json={"email": "apiuser@example.com", "password": "strong-password-123"},
        )
        assert reg_resp.status_code == 200
        reg_body = reg_resp.json()
        assert reg_body["token_type"] == "bearer"
        assert reg_body["access_token"]

        dup_resp = client.post(
            "/auth/register",
            json={"email": "apiuser@example.com", "password": "strong-password-123"},
        )
        assert dup_resp.status_code == 400

        login_resp = client.post(
            "/auth/login",
            data={"username": "apiuser@example.com", "password": "strong-password-123"},
        )
        assert login_resp.status_code == 200
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        me_resp = client.get("/auth/me", headers=headers)
        assert me_resp.status_code == 200
        me = me_resp.json()
        assert me["email"] == "apiuser@example.com"
        assert isinstance(me["id"], int)

        # Create a session and verify /api/v1/sessions + DELETE /api/v1/sessions/{id} contract
        sess = ResearchSession(
            user_id=me["id"],
            topic="Quantum Error Correction",
            query="Quantum Error Correction",
            status="completed",
            ai_analysis="# Brief",
            papers_count=4,
            time_taken="2s",
        )
        db_session.add(sess)
        db_session.commit()
        db_session.refresh(sess)

        list_resp = client.get("/api/v1/sessions", headers=headers)
        assert list_resp.status_code == 200
        items = list_resp.json()
        assert len(items) == 1
        assert items[0]["id"] == sess.id
        assert items[0]["query"] == "Quantum Error Correction"
        assert items[0]["agents"] == 5
        assert items[0]["papers"] == 4
        assert items[0]["time"] == "2s"
        assert items[0]["status"] == "completed"
        assert items[0]["report"] == "# Brief"

        del_resp = client.delete(f"/api/v1/sessions/{sess.id}", headers=headers)
        assert del_resp.status_code == 200
        assert del_resp.json()["status"] == "success"

        list_after = client.get("/api/v1/sessions", headers=headers)
        assert list_after.status_code == 200
        assert list_after.json() == []
    finally:
        main.app.dependency_overrides.clear()
