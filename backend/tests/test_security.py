"""Phase 6 security hardening tests: ownership, CORS, rate-limiting, validation, sanitization,
consistent error payloads, log redaction, DB health checks, and private Supabase Storage.
"""
import faulthandler
import io
import logging
import os
import sys

if sys.platform == "win32" and faulthandler.is_enabled():
    faulthandler.disable()

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("SECRET_KEY", "test-only-jwt-secret-key-do-not-use-in-prod")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test_placeholder")

from app import models  # noqa: E402
from app.database import Base, build_engine, get_db, normalize_database_url  # noqa: E402
from app.services.auth_service import AuthService  # noqa: E402
import main  # noqa: E402
from services import security, storage  # noqa: E402


@pytest.fixture(scope="module")
def sec_db_context(tmp_path_factory):
    raw_test_url = os.getenv("TEST_DATABASE_URL", "").strip()
    if raw_test_url:
        from alembic import command
        from alembic.config import Config

        test_url = normalize_database_url(raw_test_url)
        raw_prod = os.getenv("DATABASE_URL", "").strip()
        if raw_prod and normalize_database_url(raw_prod) == test_url:
            raise RuntimeError("TEST_DATABASE_URL must not match DATABASE_URL")

        alembic_cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
        alembic_cfg.attributes["sqlalchemy.url"] = test_url
        command.upgrade(alembic_cfg, "head")
        engine = build_engine(test_url)
        SessionTesting = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        yield {"is_postgres": True, "engine": engine, "SessionLocal": SessionTesting}
        engine.dispose()
        return

    @compiles(JSONB, "sqlite")
    def _compile_jsonb_sqlite(_type, _compiler, **_kw):
        return "JSON"

    db_file = tmp_path_factory.mktemp("sqlite_security") / "security.db"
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
    SessionTesting = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    yield {"is_postgres": False, "engine": engine, "SessionLocal": SessionTesting}
    engine.dispose()


@pytest.fixture()
def sec_env(sec_db_context):
    security.reset_rate_limits()
    SessionTesting = sec_db_context["SessionLocal"]

    def _override_get_db():
        db = SessionTesting()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = _override_get_db
    db = SessionTesting()
    try:
        user_a = models.User(
            email="sec_owner@example.com",
            hashed_password=AuthService.get_password_hash("StrongPass!123"),
        )
        user_b = models.User(
            email="sec_other@example.com",
            hashed_password=AuthService.get_password_hash("StrongPass!456"),
        )
        db.add_all([user_a, user_b])
        db.commit()
        db.refresh(user_a)
        db.refresh(user_b)

        session_a = models.ResearchSession(
            user_id=user_a.id,
            topic="Private Quantum Research",
            query="Private Quantum Research",
            status="failed",
            error="Simulated failure for retry route test",
            ai_analysis="# Secret Brief",
        )
        db.add(session_a)
        db.commit()
        db.refresh(session_a)

        report_a = models.Report(
            session_id=session_a.id,
            original_markdown="# Secret Brief\n\nDetails [S1].",
            original_json={"topic": "Private Quantum Research"},
            draft_doc={"type": "doc", "content": []},
            revision=1,
        )
        db.add(report_a)
        db.commit()
        db.refresh(report_a)

        version_a = models.ReportVersion(
            report_id=report_a.id,
            version_no=1,
            doc={"type": "doc", "content": []},
            trigger="manual",
        )
        upload_a = models.Upload(
            user_id=user_a.id,
            session_id=session_a.id,
            storage_path=f"users/{user_a.id}/secret.pdf",
            filename="secret.pdf",
            mime_type="application/pdf",
            size=1024,
        )
        db.add_all([version_a, upload_a])
        db.commit()
        db.refresh(upload_a)

        token_a = AuthService.create_access_token({"sub": str(user_a.id)})
        token_b = AuthService.create_access_token({"sub": str(user_b.id)})

        yield {
            "db": db,
            "user_a": user_a,
            "user_b": user_b,
            "headers_a": {"Authorization": f"Bearer {token_a}"},
            "headers_b": {"Authorization": f"Bearer {token_b}"},
            "session_a": session_a,
            "upload_a": upload_a,
        }
    finally:
        security.reset_rate_limits()
        db.close()
        main.app.dependency_overrides.clear()
        with sec_db_context["engine"].begin() as conn:
            if sec_db_context["is_postgres"]:
                conn.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE;"))
            else:
                conn.execute(text("DELETE FROM users;"))


# ─────────────────────────────────────────────────────────────────────────────
# 1. Ownership checks across EVERY id-based route
# ─────────────────────────────────────────────────────────────────────────────
def test_owner_checks_return_404_across_all_id_routes(sec_env):
    sid = sec_env["session_a"].id
    uid = sec_env["upload_a"].id
    headers_b = sec_env["headers_b"]

    id_routes = [
        ("GET", f"/research/{sid}", None),
        ("GET", f"/research/{sid}/events", None),
        ("GET", f"/research/{sid}/sources", None),
        ("GET", f"/research/{sid}/findings", None),
        ("GET", f"/research/{sid}/hypotheses", None),
        ("POST", f"/research/{sid}/retry", None),
        ("DELETE", f"/research/{sid}", None),
        ("DELETE", f"/api/v1/sessions/{sid}", None),
        ("GET", f"/research/{sid}/report", None),
        ("PUT", f"/research/{sid}/report/draft", {"draft_doc": {"type": "doc"}, "base_revision": 1}),
        ("GET", f"/research/{sid}/report/versions", None),
        ("POST", f"/research/{sid}/report/versions", {"doc": {"type": "doc"}}),
        ("GET", f"/research/{sid}/report/versions/1", None),
        ("POST", f"/research/{sid}/report/versions/1/restore", None),
        ("GET", f"/api/v1/uploads/{uid}/signed-url", None),
    ]

    with TestClient(main.app) as client:
        for method, path, body in id_routes:
            # Unauthenticated -> 401
            unauth_resp = client.request(method, path, json=body)
            assert unauth_resp.status_code == 401, (
                f"Expected 401 for unauthenticated {method} {path}, got {unauth_resp.status_code}"
            )

            # Authenticated non-owner -> 404
            other_resp = client.request(method, path, headers=headers_b, json=body)
            assert other_resp.status_code == 404, (
                f"Expected 404 for non-owner {method} {path}, got {other_resp.status_code}"
            )


# ─────────────────────────────────────────────────────────────────────────────
# 2. CORS hardening
# ─────────────────────────────────────────────────────────────────────────────
def test_get_cors_origins_blocks_wildcards_and_restricts_prod(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.setenv("CORS_ORIGINS", "*, https://*.vercel.app, https://app.example.com/")
    monkeypatch.setenv("FRONTEND_URL", "https://frontend.example.com")

    dev_origins = security.get_cors_origins()
    assert "http://localhost:5173" in dev_origins
    assert "http://127.0.0.1:5173" in dev_origins
    assert "https://app.example.com" in dev_origins
    assert "https://frontend.example.com" in dev_origins
    assert "*" not in dev_origins
    assert all("*" not in origin for origin in dev_origins)

    monkeypatch.setenv("ENVIRONMENT", "production")
    prod_origins = security.get_cors_origins()
    assert "http://localhost:5173" not in prod_origins
    assert "http://127.0.0.1:5173" not in prod_origins
    assert prod_origins == ["https://app.example.com", "https://frontend.example.com"]


def test_cors_middleware_rejects_disallowed_origin_on_app(sec_env):
    with TestClient(main.app) as client:
        allowed_resp = client.options(
            "/api/v1/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert allowed_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

        blocked_resp = client.options(
            "/api/v1/health",
            headers={
                "Origin": "https://evil-attacker.vercel.app",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert blocked_resp.headers.get("access-control-allow-origin") is None


# ─────────────────────────────────────────────────────────────────────────────
# 3. Sliding-window rate limiting
# ─────────────────────────────────────────────────────────────────────────────
def test_rate_limits_return_429_with_consistent_error_payload(sec_env, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_LOGIN", "2")
    monkeypatch.setenv("RATE_LIMIT_REGISTER", "2")
    monkeypatch.setenv("RATE_LIMIT_RESEARCH", "2")
    security.reset_rate_limits()

    with TestClient(main.app) as client:
        # /auth/login -> 429 on 3rd attempt
        for _ in range(2):
            r = client.post(
                "/auth/login",
                data={"username": "sec_owner@example.com", "password": "wrong-password"},
            )
            assert r.status_code == 401
        r_login_429 = client.post(
            "/auth/login",
            data={"username": "sec_owner@example.com", "password": "wrong-password"},
        )
        assert r_login_429.status_code == 429
        assert "retry-after" in {k.lower() for k in r_login_429.headers}
        body = r_login_429.json()
        assert body["error"]["code"] == "rate_limited"
        assert "detail" in body

        # /auth/register -> 429 on 3rd attempt
        for idx in range(2):
            r = client.post(
                "/auth/register",
                json={"email": f"rl_{idx}@example.com", "password": "StrongPassword!123"},
            )
            assert r.status_code == 200
        r_reg_429 = client.post(
            "/auth/register",
            json={"email": "rl_3@example.com", "password": "StrongPassword!123"},
        )
        assert r_reg_429.status_code == 429
        assert r_reg_429.json()["error"]["code"] == "rate_limited"

        # POST /research -> 429 on 3rd attempt (mock background mission so no LLM call runs)
        monkeypatch.setattr(main, "_schedule_mission", lambda *_args, **_kwargs: None)
        headers_a = sec_env["headers_a"]
        for idx in range(2):
            r = client.post(
                "/research",
                headers=headers_a,
                json={"topic": f"Valid research topic {idx}"},
            )
            assert r.status_code == 202
        r_res_429 = client.post(
            "/research",
            headers=headers_a,
            json={"topic": "Third research topic"},
        )
        assert r_res_429.status_code == 429
        assert r_res_429.json()["error"]["code"] == "rate_limited"


# ─────────────────────────────────────────────────────────────────────────────
# 4. Topic length & control character validation
# ─────────────────────────────────────────────────────────────────────────────
def test_topic_validation_helpers_and_endpoint_422(sec_env):
    assert security.TOPIC_MIN_LENGTH == 3
    assert security.TOPIC_MAX_LENGTH == 500
    assert security.validate_topic("  Quantum Computing  ") == "Quantum Computing"

    for bad in ["", "   ", "ab", "x" * 501, "topic\x00null", "line1\nline2"]:
        with pytest.raises(ValueError):
            security.validate_topic(bad)

    with TestClient(main.app) as client:
        for bad_topic in ["", "  ", "ab", "x" * 501, "bad\x00topic"]:
            resp = client.post(
                "/research",
                headers=sec_env["headers_a"],
                json={"topic": bad_topic},
            )
            assert resp.status_code == 422
            payload = resp.json()
            assert payload["error"]["code"] == "validation_error"
            assert "detail" in payload


# ─────────────────────────────────────────────────────────────────────────────
# 5. Link & Markdown XSS sanitization
# ─────────────────────────────────────────────────────────────────────────────
def test_link_and_markdown_sanitization():
    assert security.sanitize_url("https://arxiv.org/abs/2501.00001") == "https://arxiv.org/abs/2501.00001"
    assert security.sanitize_url("http://example.com/paper") == "http://example.com/paper"
    assert security.sanitize_url("javascript:alert(1)") is None
    assert security.sanitize_url("data:text/html,<script>alert(1)</script>") is None
    assert security.sanitize_url("vbscript:msgbox(1)") is None
    assert security.sanitize_url("file:///etc/passwd") is None
    assert security.sanitize_url("https://example.com\nEvil: header") is None

    dirty_md = (
        "# Report\n\n"
        "<script>alert('xss')</script>\n"
        "<iframe src='https://evil.com'></iframe>\n"
        '<img src="https://example.com/a.png" onerror="alert(1)" onclick=steal() />\n'
        "[Click me](javascript:alert(1))\n"
        "[Data link](data:text/html;base64,PHNjcmlwdD4=)\n"
        "[Safe Paper](https://arxiv.org/abs/2501.00001)\n"
    )
    cleaned = security.sanitize_markdown(dirty_md)
    lowered = cleaned.lower()
    assert "<script" not in lowered
    assert "<iframe" not in lowered
    assert "onerror=" not in lowered
    assert "onclick=" not in lowered
    assert "javascript:" not in lowered
    assert "data:text/html" not in lowered
    assert "[Safe Paper](https://arxiv.org/abs/2501.00001)" in cleaned


# ─────────────────────────────────────────────────────────────────────────────
# 6. Consistent error format & zero secret/stack-trace leaks in responses or logs
# ─────────────────────────────────────────────────────────────────────────────
def test_error_handlers_and_log_redacting_filter(caplog):
    test_app = FastAPI()
    security.install_error_handlers(test_app)

    @test_app.get("/boom")
    def boom():
        raise RuntimeError(
            "Failed connecting postgresql+psycopg://user:secret@db.internal:5432/prod "
            "with gsk_supersecretkey12345 and tvly-secret987654"
        )

    with caplog.at_level(logging.ERROR):
        client = TestClient(test_app, raise_server_exceptions=False)
        resp = client.get("/boom")

    assert resp.status_code == 500
    body = resp.json()
    assert body["error"]["code"] == "internal_error"
    assert "detail" in body
    raw_body = resp.text
    for forbidden in ("Traceback", "RuntimeError", "postgresql", "gsk_", "tvly-", "secret@db"):
        assert forbidden not in raw_body

    log_output = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "gsk_[REDACTED]" in log_output
    assert "tvly-[REDACTED]" in log_output
    assert "postgresql://[REDACTED]" in log_output
    assert "gsk_supersecretkey12345" not in log_output
    assert "tvly-secret987654" not in log_output
    assert "user:secret@db.internal" not in log_output


def test_redacting_filter_redacts_jwt_and_bearer_in_exc_info():
    filt = security.RedactingFilter()
    secret_jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signature12345"
    try:
        raise ValueError(f"Auth header Bearer {secret_jwt} failed")
    except ValueError:
        exc_info = sys.exc_info()

    record = logging.LogRecord(
        name="test.redaction",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="Token %s leaked with gsk_abcdef123456",
        args=(f"Bearer {secret_jwt}",),
        exc_info=exc_info,
    )
    assert filt.filter(record) is True
    assert "gsk_abcdef123456" not in record.msg
    assert "gsk_[REDACTED]" in record.msg
    assert secret_jwt not in str(record.args)
    assert secret_jwt not in (record.exc_text or "")
    assert "Bearer [REDACTED]" in (record.exc_text or "")


# ─────────────────────────────────────────────────────────────────────────────
# 7. DB Health Check (SELECT 1)
# ─────────────────────────────────────────────────────────────────────────────
def test_health_endpoint_checks_db_select_1(sec_env):
    class _BrokenSession:
        def execute(self, *_args, **_kwargs):
            raise RuntimeError("postgresql://user:secret@db:5432/prod connection refused")

        def close(self):
            pass

    def _broken_db():
        yield _BrokenSession()

    original_override = main.app.dependency_overrides.get(get_db)
    with TestClient(main.app) as client:
        ok_resp = client.get("/api/v1/health")
        assert ok_resp.status_code == 200
        assert ok_resp.json()["status"] == "online"

        main.app.dependency_overrides[get_db] = _broken_db
        try:
            fail_resp = client.get("/api/v1/health")
            assert fail_resp.status_code == 503
            body = fail_resp.json()
            assert body["error"]["code"] == "service_unavailable"
            assert "postgresql" not in fail_resp.text
            assert "secret" not in fail_resp.text
        finally:
            if original_override is not None:
                main.app.dependency_overrides[get_db] = original_override
            else:
                main.app.dependency_overrides.pop(get_db, None)


# ─────────────────────────────────────────────────────────────────────────────
# 8. Private Supabase Storage upload validation & signed URL owner check
# ─────────────────────────────────────────────────────────────────────────────
def test_upload_validation_and_503_when_unconfigured(sec_env, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_STORAGE_BUCKET", raising=False)

    with TestClient(main.app) as client:
        headers = sec_env["headers_a"]

        # Unconfigured storage fails clearly with 503 for valid upload
        r_unconf = client.post(
            "/api/v1/upload",
            headers=headers,
            files={"file": ("notes.txt", io.BytesIO(b"hello world"), "text/plain")},
        )
        assert r_unconf.status_code == 503
        assert r_unconf.json()["error"]["code"] == "service_unavailable"

        # Disallowed extension / MIME -> 415
        r_bad_type = client.post(
            "/api/v1/upload",
            headers=headers,
            files={"file": ("payload.html", io.BytesIO(b"<script>1</script>"), "text/html")},
        )
        assert r_bad_type.status_code == 415

        # Oversized (> 10 MB) -> 413
        oversized = b"a" * (storage.MAX_UPLOAD_BYTES + 1)
        r_big = client.post(
            "/api/v1/upload",
            headers=headers,
            files={"file": ("big.txt", io.BytesIO(oversized), "text/plain")},
        )
        assert r_big.status_code == 413


def test_private_supabase_upload_and_signed_url_flow(sec_env, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb_secret_service_role_token")
    monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "research-uploads")

    recorded_calls: list[dict] = []

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, content=None, json=None, headers=None):
            recorded_calls.append({"url": url, "content": content, "json": json, "headers": headers})
            if "/object/sign/" in url:
                return _FakeResp(200, {"signedURL": "/object/sign/research-uploads/u/file.pdf?token=abc"})
            return _FakeResp(200, {"Key": "research-uploads/u/file.pdf"})

    monkeypatch.setattr(storage.httpx, "AsyncClient", _FakeAsyncClient)

    with TestClient(main.app) as client:
        headers_a = sec_env["headers_a"]
        headers_b = sec_env["headers_b"]

        up_resp = client.post(
            "/api/v1/upload",
            headers=headers_a,
            files={"file": ("../../paper.pdf", io.BytesIO(b"%PDF-1.4 content"), "application/pdf")},
        )
        assert up_resp.status_code == 200
        up_body = up_resp.json()
        upload_id = up_body["id"]
        assert up_body["filename"] == "paper.pdf"
        assert ".." not in up_body["storage_path"]

        # Verify backend used private bucket + service role Authorization header
        upload_call = recorded_calls[0]
        assert upload_call["url"].startswith(
            f"https://proj.supabase.co/storage/v1/object/research-uploads/users/{sec_env['user_a'].id}/"
        )
        assert upload_call["headers"]["Authorization"] == "Bearer sb_secret_service_role_token"

        # Non-owner gets 404 on signed URL
        assert client.get(f"/api/v1/uploads/{upload_id}/signed-url", headers=headers_b).status_code == 404

        # Owner gets short-lived signed URL (expiresIn: 60)
        sign_resp = client.get(f"/api/v1/uploads/{upload_id}/signed-url", headers=headers_a)
        assert sign_resp.status_code == 200
        sign_body = sign_resp.json()
        assert sign_body["expires_in"] == 60
        assert sign_body["signed_url"] == "https://proj.supabase.co/storage/v1/object/sign/research-uploads/u/file.pdf?token=abc"
        assert recorded_calls[1]["json"] == {"expiresIn": 60}
