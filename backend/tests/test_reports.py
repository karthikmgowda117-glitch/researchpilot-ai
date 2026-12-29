"""Phase 4 tests for report drafts, optimistic locking, and version history."""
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

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-reports-suite")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type, _compiler, **_kwargs):
    return "JSON"


from api.reports import router as reports_router  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.models import Report, ReportVersion, ResearchSession, User  # noqa: E402
from app.routers import auth as auth_router  # noqa: E402
from app.services.auth_service import AuthService  # noqa: E402
from services import versions as version_service  # noqa: E402


def _make_doc(text: str) -> dict:
    return {
        "type": "doc",
        "content": [
            {
                "type": "heading",
                "attrs": {"level": 1},
                "content": [{"type": "text", "text": "Research Report"}],
            },
            {
                "type": "paragraph",
                "content": [{"type": "text", "text": text}],
            },
        ],
    }


@pytest.fixture()
def report_test_env(tmp_path):
    """Create an isolated database and FastAPI TestClient for report API tests."""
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
        db_file = tmp_path / "test_reports.db"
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
    app.include_router(reports_router)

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
            email="owner_a@example.com",
            hashed_password=AuthService.get_password_hash("password-a-123"),
        )
        user_b = User(
            email="other_b@example.com",
            hashed_password=AuthService.get_password_hash("password-b-123"),
        )
        db.add_all([user_a, user_b])
        db.commit()
        db.refresh(user_a)
        db.refresh(user_b)

        session_a = ResearchSession(
            user_id=user_a.id,
            topic="Topological Quantum Error Correction",
            query="Topological Quantum Error Correction",
            status="completed",
            ai_analysis="# Original Report\n\nInitial findings [S1].",
        )
        session_no_report = ResearchSession(
            user_id=user_a.id,
            topic="Pending Session",
            query="Pending Session",
            status="running",
        )
        db.add_all([session_a, session_no_report])
        db.commit()
        db.refresh(session_a)
        db.refresh(session_no_report)

        report_a = Report(
            session_id=session_a.id,
            original_markdown="# Original Report\n\nInitial findings [S1].",
            original_json={"sections": ["Original Report"]},
            draft_doc=None,
            revision=0,
        )
        db.add(report_a)
        db.commit()
        db.refresh(report_a)

        token_a = AuthService.create_access_token({"sub": str(user_a.id)})
        token_b = AuthService.create_access_token({"sub": str(user_b.id)})

        yield {
            "client": client,
            "db": db,
            "SessionLocal": TestingSessionLocal,
            "user_a": user_a,
            "user_b": user_b,
            "headers_a": {"Authorization": f"Bearer {token_a}"},
            "headers_b": {"Authorization": f"Bearer {token_b}"},
            "session_a": session_a,
            "session_no_report": session_no_report,
            "report_a": report_a,
        }
    finally:
        db.close()
        app.dependency_overrides.clear()
        if raw_test_url:
            with engine.begin() as conn:
                conn.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE;"))
        engine.dispose()


def test_get_report_and_404_when_missing(report_test_env):
    client = report_test_env["client"]
    headers = report_test_env["headers_a"]
    sid = report_test_env["session_a"].id
    missing_sid = report_test_env["session_no_report"].id

    resp = client.get(f"/research/{sid}/report", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["original_markdown"] == "# Original Report\n\nInitial findings [S1]."
    assert body["draft_doc"] is None
    assert body["revision"] == 0
    assert body["updated_at"]

    missing_resp = client.get(f"/research/{missing_sid}/report", headers=headers)
    assert missing_resp.status_code == 404


def test_put_draft_increments_revision_and_preserves_original(report_test_env):
    client = report_test_env["client"]
    headers = report_test_env["headers_a"]
    db = report_test_env["db"]
    sid = report_test_env["session_a"].id

    doc1 = _make_doc("Edited draft v1")
    resp1 = client.put(
        f"/research/{sid}/report/draft",
        headers=headers,
        json={"draft_doc": doc1, "base_revision": 0},
    )
    assert resp1.status_code == 200
    assert resp1.json()["revision"] == 1
    assert resp1.json()["saved_at"]

    get_resp = client.get(f"/research/{sid}/report", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["draft_doc"] == doc1
    assert get_resp.json()["revision"] == 1
    assert get_resp.json()["original_markdown"] == "# Original Report\n\nInitial findings [S1]."

    db.expire_all()
    db_report = db.query(Report).filter(Report.session_id == sid).one()
    assert db_report.original_markdown == "# Original Report\n\nInitial findings [S1]."
    assert db_report.original_json == {"sections": ["Original Report"]}


def test_put_draft_409_conflict_on_stale_base_revision(report_test_env):
    client = report_test_env["client"]
    headers = report_test_env["headers_a"]
    sid = report_test_env["session_a"].id

    doc1 = _make_doc("Authoritative revision 1")
    ok_resp = client.put(
        f"/research/{sid}/report/draft",
        headers=headers,
        json={"draft_doc": doc1, "base_revision": 0},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["revision"] == 1

    stale_doc = _make_doc("Stale concurrent edit")
    conflict_resp = client.put(
        f"/research/{sid}/report/draft",
        headers=headers,
        json={"draft_doc": stale_doc, "base_revision": 0},
    )
    assert conflict_resp.status_code == 409
    assert conflict_resp.json()["revision"] == 1
    assert "conflict" in conflict_resp.json()["detail"].lower()

    # Verify authoritative draft was NOT overwritten
    current = client.get(f"/research/{sid}/report", headers=headers).json()
    assert current["draft_doc"] == doc1
    assert current["revision"] == 1


def test_put_draft_413_payload_limit(report_test_env):
    client = report_test_env["client"]
    headers = report_test_env["headers_a"]
    sid = report_test_env["session_a"].id

    oversized_doc = _make_doc("x" * (520 * 1024))
    resp = client.put(
        f"/research/{sid}/report/draft",
        headers=headers,
        json={"draft_doc": oversized_doc, "base_revision": 0},
    )
    assert resp.status_code == 413


def test_auto_version_10_minute_throttle_and_manual_snapshot(report_test_env):
    client = report_test_env["client"]
    headers = report_test_env["headers_a"]
    db = report_test_env["db"]
    sid = report_test_env["session_a"].id
    report_id = report_test_env["report_a"].id

    # Manual snapshot with no draft yet fails with 400
    empty_manual = client.post(f"/research/{sid}/report/versions", headers=headers)
    assert empty_manual.status_code == 400

    # First draft save creates auto v1
    r1 = client.put(
        f"/research/{sid}/report/draft",
        headers=headers,
        json={"draft_doc": _make_doc("Auto snapshot 1"), "base_revision": 0},
    )
    assert r1.status_code == 200

    # Second draft save immediately after does NOT create another auto snapshot
    r2 = client.put(
        f"/research/{sid}/report/draft",
        headers=headers,
        json={"draft_doc": _make_doc("Within 10 minutes"), "base_revision": 1},
    )
    assert r2.status_code == 200

    versions = client.get(f"/research/{sid}/report/versions", headers=headers).json()
    assert len(versions) == 1
    assert versions[0]["version_no"] == 1
    assert versions[0]["trigger"] == "auto"

    # Manual snapshot creates v2
    m1 = client.post(f"/research/{sid}/report/versions", headers=headers)
    assert m1.status_code == 201
    assert m1.json()["version_no"] == 2
    assert m1.json()["trigger"] == "manual"

    # Backdate auto v1 by 11 minutes -> next draft save creates auto v3
    auto_v1 = (
        db.query(ReportVersion)
        .filter(ReportVersion.report_id == report_id, ReportVersion.version_no == 1)
        .one()
    )
    auto_v1.created_at = datetime.now(timezone.utc) - timedelta(minutes=11)
    db.commit()

    r3 = client.put(
        f"/research/{sid}/report/draft",
        headers=headers,
        json={"draft_doc": _make_doc("After 11 minutes"), "base_revision": 2},
    )
    assert r3.status_code == 200

    versions_after = client.get(f"/research/{sid}/report/versions", headers=headers).json()
    assert [v["version_no"] for v in versions_after] == [3, 2, 1]
    assert [v["trigger"] for v in versions_after] == ["auto", "manual", "auto"]

    detail = client.get(f"/research/{sid}/report/versions/2", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["doc"] == _make_doc("Within 10 minutes")


def test_restore_creates_pre_restore_snapshot_and_is_reversible(report_test_env):
    client = report_test_env["client"]
    headers = report_test_env["headers_a"]
    sid = report_test_env["session_a"].id

    doc_v1 = _make_doc("Version 1 content")
    doc_v2 = _make_doc("Version 2 content")

    assert (
        client.put(
            f"/research/{sid}/report/draft",
            headers=headers,
            json={"draft_doc": doc_v1, "base_revision": 0},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/research/{sid}/report/versions",
            headers=headers,
            json={"doc": doc_v1},
        ).status_code
        == 201
    )
    assert (
        client.put(
            f"/research/{sid}/report/draft",
            headers=headers,
            json={"draft_doc": doc_v2, "base_revision": 1},
        ).status_code
        == 200
    )

    # Restore v1 -> should snapshot doc_v2 as pre_restore v3 and load doc_v1
    restore_resp = client.post(f"/research/{sid}/report/versions/1/restore", headers=headers)
    assert restore_resp.status_code == 200
    restore_body = restore_resp.json()
    assert restore_body["draft_doc"] == doc_v1
    assert restore_body["revision"] == 3
    assert restore_body["restored_from"] == 1
    assert restore_body["pre_restore_version_no"] == 3

    # Reversible: restore the pre_restore v3 -> brings back doc_v2 and creates pre_restore v4
    revert_resp = client.post(f"/research/{sid}/report/versions/3/restore", headers=headers)
    assert revert_resp.status_code == 200
    assert revert_resp.json()["draft_doc"] == doc_v2
    assert revert_resp.json()["revision"] == 4
    assert revert_resp.json()["pre_restore_version_no"] == 4

    versions = client.get(f"/research/{sid}/report/versions", headers=headers).json()
    assert versions[0]["trigger"] == "pre_restore"
    assert versions[1]["trigger"] == "pre_restore"


def test_restore_is_atomic_on_commit_failure(report_test_env, monkeypatch):
    db = report_test_env["db"]
    sid = report_test_env["session_a"].id

    doc_v1 = _make_doc("Initial saved doc")
    doc_v2 = _make_doc("Current draft before failed restore")
    version_service.save_draft(db, sid, doc_v1, base_revision=0)
    version_service.save_draft(db, sid, doc_v2, base_revision=1)

    original_commit = db.commit

    def failing_commit():
        raise RuntimeError("Simulated commit failure")

    monkeypatch.setattr(db, "commit", failing_commit)
    with pytest.raises(RuntimeError, match="Simulated commit failure"):
        version_service.restore_version(db, sid, 1)

    monkeypatch.setattr(db, "commit", original_commit)
    db.rollback()
    db.expire_all()

    report = db.query(Report).filter(Report.session_id == sid).one()
    versions = version_service.list_versions(db, sid)
    assert report.draft_doc == doc_v2
    assert report.revision == 2
    assert len(versions) == 1
    assert all(v.trigger != "pre_restore" for v in versions)


def test_ownership_isolation_returns_404_for_other_user(report_test_env):
    client = report_test_env["client"]
    headers_a = report_test_env["headers_a"]
    headers_b = report_test_env["headers_b"]
    sid = report_test_env["session_a"].id

    # Seed a version as owner A
    client.put(
        f"/research/{sid}/report/draft",
        headers=headers_a,
        json={"draft_doc": _make_doc("Owner private draft"), "base_revision": 0},
    )

    # User B receives 404 across all report & version endpoints
    assert client.get(f"/research/{sid}/report", headers=headers_b).status_code == 404
    assert (
        client.put(
            f"/research/{sid}/report/draft",
            headers=headers_b,
            json={"draft_doc": _make_doc("Hijack"), "base_revision": 1},
        ).status_code
        == 404
    )
    assert client.get(f"/research/{sid}/report/versions", headers=headers_b).status_code == 404
    assert client.post(f"/research/{sid}/report/versions", headers=headers_b).status_code == 404
    assert client.get(f"/research/{sid}/report/versions/1", headers=headers_b).status_code == 404
    assert (
        client.post(f"/research/{sid}/report/versions/1/restore", headers=headers_b).status_code
        == 404
    )
