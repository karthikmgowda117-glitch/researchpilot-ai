"""Phase 5 tests for dashboard summary, research history, deletion cascade, and account settings."""
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-dashboard-suite")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type, _compiler, **_kwargs):
    return "JSON"


from api.dashboard import router as dashboard_router  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.models import (  # noqa: E402
    Finding,
    Hypothesis,
    ProgressEvent,
    Report,
    ResearchQuery,
    ResearchSession,
    Source,
    Upload,
    User,
)
from app.routers import auth as auth_router  # noqa: E402
from app.services.auth_service import AuthService  # noqa: E402


@pytest.fixture()
def dashboard_test_env(tmp_path):
    """Create an isolated DB and FastAPI TestClient for dashboard and account tests."""
    raw_test_url = os.getenv("TEST_DATABASE_URL", "").strip()
    if raw_test_url:
        from alembic import command
        from alembic.config import Config
        from app.database import build_engine, normalize_database_url

        test_url = normalize_database_url(raw_test_url)
        alembic_cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
        alembic_cfg.attributes["sqlalchemy.url"] = test_url
        command.upgrade(alembic_cfg, "head")

        engine = build_engine(test_url)
        TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    else:
        db_file = tmp_path / "test_dashboard.db"
        engine = create_engine(
            f"sqlite:///{db_file}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(bind=engine)
        TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    app = FastAPI()
    app.include_router(auth_router.router)
    app.include_router(dashboard_router)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    db = TestingSessionLocal()

    try:
        user_a = User(
            email="alice@example.com",
            hashed_password=AuthService.get_password_hash("alice-secret-123"),
        )
        user_b = User(
            email="bob@example.com",
            hashed_password=AuthService.get_password_hash("bob-secret-123"),
        )
        user_empty = User(
            email="empty@example.com",
            hashed_password=AuthService.get_password_hash("empty-secret-123"),
        )
        db.add_all([user_a, user_b, user_empty])
        db.commit()
        db.refresh(user_a)
        db.refresh(user_b)
        db.refresh(user_empty)

        token_a = AuthService.create_access_token({"sub": str(user_a.id)})
        token_b = AuthService.create_access_token({"sub": str(user_b.id)})
        token_empty = AuthService.create_access_token({"sub": str(user_empty.id)})

        yield {
            "client": client,
            "db": db,
            "SessionLocal": TestingSessionLocal,
            "tmp_path": tmp_path,
            "user_a": user_a,
            "user_b": user_b,
            "user_empty": user_empty,
            "headers_a": {"Authorization": f"Bearer {token_a}"},
            "headers_b": {"Authorization": f"Bearer {token_b}"},
            "headers_empty": {"Authorization": f"Bearer {token_empty}"},
        }
    finally:
        db.close()
        app.dependency_overrides.clear()
        if raw_test_url:
            with engine.begin() as conn:
                conn.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE;"))
        engine.dispose()


def _seed_sessions_for_summary(db, user_a, user_b):
    base_time = datetime(2026, 1, 10, 12, 0, 0, tzinfo=timezone.utc)
    sessions_a = []
    for idx in range(6):
        status_val = "running" if idx == 5 else ("failed" if idx == 1 else "completed")
        s = ResearchSession(
            user_id=user_a.id,
            topic=f"Topic A #{idx}",
            query=f"Topic A #{idx}",
            status=status_val,
            current_agent="Search" if status_val == "running" else None,
            time_taken=f"{10 + idx}s" if status_val == "completed" else None,
            created_at=base_time + timedelta(minutes=idx),
            started_at=base_time + timedelta(minutes=idx) if status_val == "running" else None,
        )
        sessions_a.append(s)

    session_b = ResearchSession(
        user_id=user_b.id,
        topic="Bob Private Topic",
        query="Bob Private Topic",
        status="completed",
        created_at=base_time + timedelta(hours=1),
    )

    db.add_all([*sessions_a, session_b])
    db.commit()
    for s in [*sessions_a, session_b]:
        db.refresh(s)

    # Add reports, sources, and hypotheses scoped to user_a vs user_b
    db.add_all(
        [
            Report(session_id=sessions_a[0].id, original_markdown="# A0"),
            Report(session_id=sessions_a[2].id, original_markdown="# A2"),
            Report(session_id=session_b.id, original_markdown="# B0"),
            Source(session_id=sessions_a[0].id, source_key="S1", type="web", title="A Src 1"),
            Source(session_id=sessions_a[0].id, source_key="S2", type="arxiv", title="A Src 2"),
            Source(session_id=sessions_a[3].id, source_key="S1", type="web", title="A Src 3"),
            Source(session_id=session_b.id, source_key="S1", type="web", title="B Src 1"),
            Hypothesis(session_id=sessions_a[0].id, position=0, statement="Hyp A1"),
            Hypothesis(session_id=sessions_a[2].id, position=0, statement="Hyp A2"),
            Hypothesis(session_id=sessions_a[2].id, position=1, statement="Hyp A3"),
            Hypothesis(session_id=sessions_a[3].id, position=0, statement="Hyp A4"),
            Hypothesis(session_id=session_b.id, position=0, statement="Hyp B1"),
        ]
    )
    db.commit()
    return sessions_a, session_b


def test_dashboard_summary_per_user_counts_recent_and_running(dashboard_test_env):
    client = dashboard_test_env["client"]
    db = dashboard_test_env["db"]
    user_a = dashboard_test_env["user_a"]
    user_b = dashboard_test_env["user_b"]
    sessions_a, _ = _seed_sessions_for_summary(db, user_a, user_b)

    res_a = client.get("/dashboard/summary", headers=dashboard_test_env["headers_a"])
    assert res_a.status_code == 200
    data_a = res_a.json()
    assert data_a["sessions"] == 6
    assert data_a["reports"] == 2
    assert data_a["sources"] == 3
    assert data_a["hypotheses"] == 4
    assert len(data_a["recent"]) == 5
    # Ordered newest first: idx 5 down to idx 1
    assert [item["topic"] for item in data_a["recent"]] == [
        "Topic A #5",
        "Topic A #4",
        "Topic A #3",
        "Topic A #2",
        "Topic A #1",
    ]
    assert data_a["running"] is not None
    assert data_a["running"]["id"] == sessions_a[5].id
    assert data_a["running"]["topic"] == "Topic A #5"
    assert data_a["running"]["current_agent"] == "Search"

    # Empty user sees all zero counts and null running
    res_empty = client.get("/dashboard/summary", headers=dashboard_test_env["headers_empty"])
    assert res_empty.status_code == 200
    assert res_empty.json() == {
        "sessions": 0,
        "reports": 0,
        "sources": 0,
        "hypotheses": 0,
        "recent": [],
        "running": None,
    }


def test_research_list_pagination_search_and_status_filter(dashboard_test_env):
    client = dashboard_test_env["client"]
    db = dashboard_test_env["db"]
    user_a = dashboard_test_env["user_a"]
    user_b = dashboard_test_env["user_b"]

    base_time = datetime(2026, 2, 1, 9, 0, 0, tzinfo=timezone.utc)
    records = [
        ResearchSession(
            user_id=user_a.id,
            topic=f"Quantum Error Correction Part {i}",
            query=f"Quantum Error Correction Part {i}",
            status="completed" if i % 2 == 0 else "failed",
            created_at=base_time + timedelta(minutes=i),
        )
        for i in range(12)
    ]
    records.append(
        ResearchSession(
            user_id=user_a.id,
            topic="CRISPR Gene Editing Review",
            query="CRISPR Gene Editing Review",
            status="queued",
            created_at=base_time + timedelta(minutes=20),
        )
    )
    records.append(
        ResearchSession(
            user_id=user_b.id,
            topic="Quantum Error Correction Secret B",
            query="Quantum Error Correction Secret B",
            status="completed",
            created_at=base_time + timedelta(minutes=25),
        )
    )
    db.add_all(records)
    db.commit()

    # Page 1 and Page 2 pagination
    page1 = client.get("/research?page=1&page_size=10", headers=dashboard_test_env["headers_a"])
    assert page1.status_code == 200
    p1 = page1.json()
    assert p1["total"] == 13
    assert p1["page"] == 1
    assert p1["page_size"] == 10
    assert p1["total_pages"] == 2
    assert len(p1["items"]) == 10
    assert p1["items"][0]["topic"] == "CRISPR Gene Editing Review"

    page2 = client.get("/research?page=2&page_size=10", headers=dashboard_test_env["headers_a"])
    assert page2.status_code == 200
    p2 = page2.json()
    assert len(p2["items"]) == 3

    # Search filter (case-insensitive substring) scoped to user_a
    search_res = client.get(
        "/research?q=quantum&page_size=50",
        headers=dashboard_test_env["headers_a"],
    )
    assert search_res.status_code == 200
    s_data = search_res.json()
    assert s_data["total"] == 12
    assert all("Quantum" in item["topic"] for item in s_data["items"])
    assert all("Secret B" not in item["topic"] for item in s_data["items"])

    # Status filter + search combined
    filtered = client.get(
        "/research?q=quantum&status=failed&page_size=50",
        headers=dashboard_test_env["headers_a"],
    )
    assert filtered.status_code == 200
    f_data = filtered.json()
    assert f_data["total"] == 6
    assert all(item["status"] == "failed" for item in f_data["items"])

    queued = client.get("/research?status=queued", headers=dashboard_test_env["headers_a"])
    assert queued.status_code == 200
    assert queued.json()["total"] == 1
    assert queued.json()["items"][0]["topic"] == "CRISPR Gene Editing Review"

    all_status = client.get(
        "/research?status=all&page_size=50",
        headers=dashboard_test_env["headers_a"],
    )
    assert all_status.status_code == 200
    assert all_status.json()["total"] == 13


def test_delete_research_session_cascade_files_running_conflict_and_non_owner(
    dashboard_test_env,
):
    client = dashboard_test_env["client"]
    db = dashboard_test_env["db"]
    SessionLocal = dashboard_test_env["SessionLocal"]
    tmp_path = dashboard_test_env["tmp_path"]
    user_a = dashboard_test_env["user_a"]

    upload_file = tmp_path / "notes.pdf"
    upload_file.write_bytes(b"%PDF-1.4 sample")
    missing_file = tmp_path / "already_gone.pdf"

    owned_done = ResearchSession(
        user_id=user_a.id,
        topic="Deletable Session",
        query="Deletable Session",
        status="completed",
    )
    owned_running = ResearchSession(
        user_id=user_a.id,
        topic="Active Session",
        query="Active Session",
        status="running",
    )
    db.add_all([owned_done, owned_running])
    db.commit()
    db.refresh(owned_done)
    db.refresh(owned_running)

    db.add_all(
        [
            ResearchQuery(session_id=owned_done.id, position=0, query="q1"),
            Source(session_id=owned_done.id, source_key="S1", type="web", title="Source 1"),
            Finding(session_id=owned_done.id, kind="finding", statement="Finding 1", position=0),
            Hypothesis(session_id=owned_done.id, position=0, statement="Hypothesis 1"),
            Report(session_id=owned_done.id, original_markdown="# Report"),
            ProgressEvent(session_id=owned_done.id, seq=1, agent="System", status="completed"),
            Upload(
                user_id=user_a.id,
                session_id=owned_done.id,
                storage_path=str(upload_file),
                filename="notes.pdf",
                size=15,
            ),
            Upload(
                user_id=user_a.id,
                session_id=owned_done.id,
                storage_path=str(missing_file),
                filename="already_gone.pdf",
                size=0,
            ),
        ]
    )
    db.commit()

    # Non-owner gets 404
    non_owner = client.delete(
        f"/research/{owned_done.id}",
        headers=dashboard_test_env["headers_b"],
    )
    assert non_owner.status_code == 404

    # Running session gets 409 Conflict
    running_res = client.delete(
        f"/research/{owned_running.id}",
        headers=dashboard_test_env["headers_a"],
    )
    assert running_res.status_code == 409

    # Owner deletes completed session -> 204, disk upload deleted, child rows cascaded
    del_res = client.delete(
        f"/research/{owned_done.id}",
        headers=dashboard_test_env["headers_a"],
    )
    assert del_res.status_code == 204
    assert not upload_file.exists()

    verify_db = SessionLocal()
    try:
        assert verify_db.query(ResearchSession).filter_by(id=owned_done.id).first() is None
        assert verify_db.query(ResearchQuery).filter_by(session_id=owned_done.id).count() == 0
        assert verify_db.query(Source).filter_by(session_id=owned_done.id).count() == 0
        assert verify_db.query(Finding).filter_by(session_id=owned_done.id).count() == 0
        assert verify_db.query(Hypothesis).filter_by(session_id=owned_done.id).count() == 0
        assert verify_db.query(Report).filter_by(session_id=owned_done.id).count() == 0
        assert verify_db.query(ProgressEvent).filter_by(session_id=owned_done.id).count() == 0
        assert verify_db.query(Upload).filter_by(session_id=owned_done.id).count() == 0
    finally:
        verify_db.close()


def test_account_get_patch_and_password_change(dashboard_test_env):
    client = dashboard_test_env["client"]
    headers_a = dashboard_test_env["headers_a"]

    # GET /me requires auth
    assert client.get("/me").status_code == 401

    me_res = client.get("/me", headers=headers_a)
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "alice@example.com"

    # PATCH /me rejects email taken by another user with 409
    conflict_res = client.patch(
        "/me",
        json={"email": "bob@example.com"},
        headers=headers_a,
    )
    assert conflict_res.status_code == 409

    # PATCH /me updates email
    patch_res = client.patch(
        "/me",
        json={"email": "alice.updated@example.com"},
        headers=headers_a,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["email"] == "alice.updated@example.com"

    # POST /me/password rejects short new password
    short_pw = client.post(
        "/me/password",
        json={"current_password": "alice-secret-123", "new_password": "short"},
        headers=headers_a,
    )
    assert short_pw.status_code in (400, 422)

    # POST /me/password rejects wrong current password
    wrong_pw = client.post(
        "/me/password",
        json={"current_password": "wrong-password", "new_password": "new-valid-password-99"},
        headers=headers_a,
    )
    assert wrong_pw.status_code in (400, 401)

    # POST /me/password updates password hash and new password works on /auth/login
    ok_pw = client.post(
        "/me/password",
        json={"current_password": "alice-secret-123", "new_password": "new-valid-password-99"},
        headers=headers_a,
    )
    assert ok_pw.status_code == 200
    assert ok_pw.json()["status"] == "success"

    old_login = client.post(
        "/auth/login",
        data={"username": "alice.updated@example.com", "password": "alice-secret-123"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/auth/login",
        data={"username": "alice.updated@example.com", "password": "new-valid-password-99"},
    )
    assert new_login.status_code == 200
    assert "access_token" in new_login.json()
