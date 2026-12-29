"""Phase 6 End-to-End Integration Test (zero live external API calls).

Covers:
register -> login -> POST /research (mocked Groq/Tavily/arXiv + fake embedder)
-> SSE events -> GET report -> edit draft -> manual save -> restore version
-> verify original_markdown unchanged & draft restored -> DELETE /research/{id}
-> confirm cascade & 404 on re-fetch.
"""
import faulthandler
import json
import os
import sys
import time
from typing import Any

if sys.platform == "win32" and faulthandler.is_enabled():
    faulthandler.disable()

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("SECRET_KEY", "test-only-jwt-secret-key-do-not-use-in-prod")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test_placeholder")

from agents.core import memory as memory_mod  # noqa: E402
from agents.core.orchestrator import ResearchOrchestrator  # noqa: E402
from agents.logic.analysis_agent import AnalysisAgent  # noqa: E402
from agents.logic.hypothesis_agent import HypothesisAgent  # noqa: E402
from agents.logic.planner_agent import PlannerAgent  # noqa: E402
from agents.logic.search_agent import SearchAgent  # noqa: E402
from agents.logic.synthesis_agent import SynthesisAgent  # noqa: E402
from app import models  # noqa: E402
from app.database import Base, build_engine, get_db, normalize_database_url  # noqa: E402
import main  # noqa: E402
from services import security  # noqa: E402

SAMPLE_ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2502.00042v1</id>
    <published>2025-02-10T00:00:00Z</published>
    <title>Solid-State Battery Electrolyte Stability</title>
    <summary>Garnet-type LLZO electrolytes improve interfacial stability under cycling.</summary>
    <author><name>Elena Vance</name></author>
    <link rel="alternate" type="text/html" href="https://arxiv.org/abs/2502.00042" />
  </entry>
</feed>
"""


class _FakeLLM:
    def __init__(self, fn):
        self.default_model = "mock-70b"
        self.fast_model = "mock-8b"
        self._fn = fn

    def generate(self, prompt: str, system_message: str = "", **kwargs) -> str:
        return self._fn(prompt, system_message)

    async def agenerate(self, prompt: str, system_message: str = "", **kwargs) -> str:
        return self.generate(prompt, system_message, **kwargs)


class _FakeTavilyClient:
    def search(self, query: str, search_depth: str = "basic", max_results: int = 5):
        return {
            "results": [
                {
                    "title": "High-Rate Solid Electrolyte Review",
                    "url": "https://example.org/solid-electrolyte-review",
                    "content": "Sulfide electrolytes show higher ionic conductivity than oxides.",
                    "published_date": "2025-01-15",
                }
            ][:max_results]
        }


def _patch_arxiv(monkeypatch):
    class _Resp:
        text = SAMPLE_ARXIV_XML

        def raise_for_status(self):
            pass

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, *_args, **_kwargs):
            return _Resp()

    monkeypatch.setattr(httpx, "AsyncClient", _Client)


def _fake_embedder():
    try:
        import numpy as np
    except ImportError:
        return None

    class _Embedder:
        def encode(self, texts):
            out = []
            for t in texts:
                v = np.zeros(384, dtype="float32")
                for tok in t.lower().split():
                    v[sum(ord(c) for c in tok) % 384] += 1.0
                n = float(np.linalg.norm(v))
                if n > 0:
                    v /= n
                out.append(v)
            return np.stack(out)

    return _Embedder()


@pytest.fixture(scope="module")
def e2e_db_context(tmp_path_factory):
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

    db_file = tmp_path_factory.mktemp("sqlite_e2e") / "e2e.db"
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
def e2e_db(e2e_db_context):
    security.reset_rate_limits()
    SessionTesting = e2e_db_context["SessionLocal"]

    def _override_get_db():
        db = SessionTesting()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = _override_get_db
    db = SessionTesting()
    try:
        yield db
    finally:
        security.reset_rate_limits()
        db.close()
        main.app.dependency_overrides.clear()
        with e2e_db_context["engine"].begin() as conn:
            if e2e_db_context["is_postgres"]:
                conn.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE;"))
            else:
                conn.execute(text("DELETE FROM users;"))


def _make_doc(paragraph_text: str) -> dict[str, Any]:
    return {
        "type": "doc",
        "content": [
            {
                "type": "heading",
                "attrs": {"level": 1},
                "content": [{"type": "text", "text": "Solid-State Battery Brief"}],
            },
            {
                "type": "paragraph",
                "content": [{"type": "text", "text": paragraph_text}],
            },
        ],
    }


def test_full_end_to_end_research_lifecycle(e2e_db, monkeypatch):
    monkeypatch.setattr(memory_mod, "get_embedding_model", _fake_embedder)
    _patch_arxiv(monkeypatch)

    orch = ResearchOrchestrator(
        planner=PlannerAgent(
            llm=_FakeLLM(
                lambda *_: json.dumps(
                    {
                        "queries": [
                            "solid state battery electrolyte stability",
                            "LLZO vs sulfide electrolyte conductivity",
                        ]
                    }
                )
            )
        ),
        searcher=SearchAgent(tavily_client=_FakeTavilyClient(), backoff_base=0.0),
        analyzer=AnalysisAgent(
            llm=_FakeLLM(
                lambda *_: json.dumps(
                    {
                        "items": [
                            {
                                "kind": "finding",
                                "statement": "Sulfide electrolytes achieve higher room-temperature ionic conductivity.",
                                "source_keys": ["S1"],
                            },
                            {
                                "kind": "finding",
                                "statement": "LLZO oxide electrolytes provide superior interfacial stability.",
                                "source_keys": ["S2"],
                            },
                        ]
                    }
                )
            )
        ),
        hypothesizer=HypothesisAgent(
            llm=_FakeLLM(
                lambda *_: json.dumps(
                    {
                        "hypotheses": [
                            {
                                "statement": "Hybrid sulfide-oxide bilayers retain high conductivity without interfacial degradation.",
                                "independent_variable": "Interlayer thickness",
                                "dependent_variable": "Cycle retention after 500 cycles",
                                "verification_method": "Symmetric cell impedance spectroscopy.",
                                "evidence_indices": [0, 1],
                            },
                            {
                                "statement": "Doping LLZO with Ta increases critical current density.",
                                "independent_variable": "Ta dopant concentration",
                                "dependent_variable": "Critical current density (mA/cm2)",
                                "verification_method": "Step-current stripping/plating tests.",
                                "evidence_indices": [1],
                            },
                        ]
                    }
                )
            )
        ),
        synthesizer=SynthesisAgent(
            llm=_FakeLLM(
                lambda *_: json.dumps(
                    {
                        "report_markdown": (
                            "# Solid-State Battery Electrolyte Stability\n\n"
                            "Sulfide electrolytes lead in bulk conductivity [S1], while garnet LLZO excels at interfaces [S2]."
                        )
                    }
                )
            )
        ),
    )
    monkeypatch.setattr(main, "orchestrator", orch)

    with TestClient(main.app) as client:
        # 1. Register
        reg_resp = client.post(
            "/auth/register",
            json={"email": "e2e_researcher@example.com", "password": "E2EStrongPassword!123"},
        )
        assert reg_resp.status_code == 200
        assert reg_resp.json()["token_type"] == "bearer"

        # 2. Login
        login_resp = client.post(
            "/auth/login",
            data={"username": "e2e_researcher@example.com", "password": "E2EStrongPassword!123"},
        )
        assert login_resp.status_code == 200
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        assert client.get("/auth/me", headers=headers).status_code == 200

        # 3. Start Research
        start_resp = client.post(
            "/research",
            headers=headers,
            json={"topic": "Solid-State Battery Electrolyte Stability"},
        )
        assert start_resp.status_code == 202
        session_id = start_resp.json()["session_id"]

        # Wait for terminal completion
        deadline = time.monotonic() + 5.0
        session_body = {}
        while time.monotonic() < deadline:
            session_body = client.get(f"/research/{session_id}", headers=headers).json()
            if session_body["status"] in ("completed", "failed"):
                break
            time.sleep(0.02)
        assert session_body["status"] == "completed"

        # 4. Read replayable SSE events
        sse_resp = client.get(f"/research/{session_id}/events", headers=headers)
        assert sse_resp.status_code == 200
        parsed_events = [
            json.loads(line.split("data:", 1)[1].strip())
            for line in sse_resp.text.splitlines()
            if line.startswith("data:")
        ]
        agents_completed = [
            ev["agent"] for ev in parsed_events if ev.get("status") == "completed"
        ]
        assert agents_completed == ["Planner", "Search", "Analysis", "Hypothesis", "Synthesis"]

        # Verify persisted sources, findings, and hypotheses
        assert len(client.get(f"/research/{session_id}/sources", headers=headers).json()) == 2
        assert len(client.get(f"/research/{session_id}/findings", headers=headers).json()) == 2
        assert len(client.get(f"/research/{session_id}/hypotheses", headers=headers).json()) == 2

        # 5. Fetch initial generated report
        rep_resp = client.get(f"/research/{session_id}/report", headers=headers)
        assert rep_resp.status_code == 200
        initial_report = rep_resp.json()
        original_md = initial_report["original_markdown"]
        assert "# Solid-State Battery Electrolyte Stability" in original_md
        assert "## References" in original_md
        assert initial_report["draft_doc"] is None
        assert initial_report["revision"] == 0

        # 6. Edit draft (PUT /research/{id}/report/draft) -> auto v1 + revision 1
        draft_v1 = _make_doc("First edited draft paragraph.")
        save1 = client.put(
            f"/research/{session_id}/report/draft",
            headers=headers,
            json={"draft_doc": draft_v1, "base_revision": 0},
        )
        assert save1.status_code == 200
        assert save1.json()["revision"] == 1

        # 7. Manual save snapshot (POST /research/{id}/report/versions) -> manual v2
        manual_save = client.post(
            f"/research/{session_id}/report/versions",
            headers=headers,
        )
        assert manual_save.status_code == 201
        manual_vno = manual_save.json()["version_no"]
        assert manual_save.json()["trigger"] == "manual"

        # 8. Edit draft again -> revision 2
        draft_v2 = _make_doc("Second edited draft paragraph before restore.")
        save2 = client.put(
            f"/research/{session_id}/report/draft",
            headers=headers,
            json={"draft_doc": draft_v2, "base_revision": 1},
        )
        assert save2.status_code == 200
        assert save2.json()["revision"] == 2

        # 9. Restore manual version -> pre_restore v3 created, draft restored to draft_v1
        restore_resp = client.post(
            f"/research/{session_id}/report/versions/{manual_vno}/restore",
            headers=headers,
        )
        assert restore_resp.status_code == 200
        restore_body = restore_resp.json()
        assert restore_body["draft_doc"] == draft_v1
        assert restore_body["revision"] == 3
        assert restore_body["restored_from"] == manual_vno
        assert restore_body["pre_restore_version_no"] is not None

        # 10. Read report back & verify original_markdown is unchanged while draft is restored
        final_report = client.get(f"/research/{session_id}/report", headers=headers).json()
        assert final_report["original_markdown"] == original_md
        assert final_report["draft_doc"] == draft_v1
        assert final_report["revision"] == 3

        # Confirm session appears in /api/v1/sessions
        sessions_list = client.get("/api/v1/sessions", headers=headers).json()
        assert any(item["id"] == session_id for item in sessions_list)

        # 11. Delete session via DELETE /research/{id} -> 204 & cascade verified
        del_resp = client.delete(f"/research/{session_id}", headers=headers)
        assert del_resp.status_code == 204

        # 12. Confirm 404 on re-fetch across session & child endpoints
        assert client.get(f"/research/{session_id}", headers=headers).status_code == 404
        assert client.get(f"/research/{session_id}/report", headers=headers).status_code == 404
        assert client.get(f"/research/{session_id}/sources", headers=headers).status_code == 404
        assert client.get(f"/research/{session_id}/findings", headers=headers).status_code == 404
        assert client.get(f"/research/{session_id}/hypotheses", headers=headers).status_code == 404

    e2e_db.expire_all()
    assert (
        e2e_db.query(models.ResearchSession)
        .filter(models.ResearchSession.id == session_id)
        .first()
        is None
    )
    assert (
        e2e_db.query(models.Report)
        .filter(models.Report.session_id == session_id)
        .first()
        is None
    )
    assert (
        e2e_db.query(models.Source)
        .filter(models.Source.session_id == session_id)
        .count()
        == 0
    )
