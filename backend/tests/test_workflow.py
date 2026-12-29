"""Offline/mocked integration tests for Phase 3 research workflow.

Supports PostgreSQL when TEST_DATABASE_URL is set, otherwise uses an isolated
temporary SQLite database with JSONB compilation and PRAGMA foreign_keys=ON.
Zero live external API calls (Groq, Tavily, arXiv, HuggingFace) are made.
"""
import asyncio
import faulthandler
import json
import os
import sys
import time
from typing import Any
from unittest.mock import patch

if sys.platform == "win32" and faulthandler.is_enabled():
    # Prevent faiss OpenMP/DLL load from tripping Windows STATUS_INVALID_HANDLE under pytest faulthandler
    faulthandler.disable()

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

# Ensure safe test defaults before importing app modules in clean environments.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("SECRET_KEY", "test-only-jwt-secret-key-do-not-use-in-prod")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test_placeholder")

from app import models  # noqa: E402
from app.database import Base, build_engine, get_db, normalize_database_url  # noqa: E402
from app.services.auth_service import AuthService  # noqa: E402
from agents.core import memory as memory_mod  # noqa: E402
from agents.core.orchestrator import ResearchOrchestrator  # noqa: E402
from agents.logic.analysis_agent import AnalysisAgent  # noqa: E402
from agents.logic.hypothesis_agent import HypothesisAgent  # noqa: E402
from agents.logic.planner_agent import PlannerAgent  # noqa: E402
from agents.logic.search_agent import SearchAgent  # noqa: E402
from agents.logic.synthesis_agent import SynthesisAgent  # noqa: E402
import main  # noqa: E402
from services import security  # noqa: E402
from services.events import append_progress_event  # noqa: E402
from services.persistence import cleanup_stale_running_sessions  # noqa: E402

SAMPLE_ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2501.00001v1</id>
    <published>2025-01-05T00:00:00Z</published>
    <title>Topological Error Correction Beyond Threshold</title>
    <summary>We demonstrate improved logical error suppression using lattice surgery.</summary>
    <author><name>Alice Researcher</name></author>
    <author><name>Bob Scientist</name></author>
    <link rel="alternate" type="text/html" href="https://arxiv.org/abs/2501.00001" />
  </entry>
</feed>
"""


class FakeLLM:
    """Deterministic programmable mock LLM supporting sync and async calls."""

    def __init__(self, responder):
        self.default_model = "mock-70b"
        self.fast_model = "mock-8b"
        self.responder = responder
        self.calls: list[dict[str, Any]] = []

    def generate(self, prompt: str, system_message: str = "", **kwargs) -> str:
        self.calls.append({"prompt": prompt, "system_message": system_message, **kwargs})
        return self.responder(prompt, system_message, len(self.calls))

    async def agenerate(self, prompt: str, system_message: str = "", **kwargs) -> str:
        return self.generate(prompt, system_message, **kwargs)


class FakeTavilyClient:
    def __init__(self, results=None, error: Exception | None = None):
        self.results = results if results is not None else []
        self.error = error
        self.queries: list[str] = []

    def search(self, query: str, search_depth: str = "basic", max_results: int = 5):
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return {"results": self.results[:max_results]}


def _patch_arxiv_httpx(monkeypatch, xml_text: str = SAMPLE_ARXIV_XML, error: Exception | None = None):
    class _FakeResponse:
        def __init__(self, text_body: str):
            self.text = text_body

        def raise_for_status(self):
            if error is not None:
                raise error

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url, params=None):
            if error is not None:
                raise error
            return _FakeResponse(xml_text)

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)


def _make_fake_embedder():
    """Offline deterministic 384-d unit-ish encoder for testing real FAISS IndexFlatL2."""
    try:
        import numpy as np
    except ImportError:
        return None

    class _FakeModel:
        def encode(self, texts):
            vecs = []
            for t in texts:
                vec = np.zeros(384, dtype="float32")
                for token in t.lower().split():
                    idx = sum(ord(ch) for ch in token) % 384
                    vec[idx] += 1.0
                norm = float(np.linalg.norm(vec))
                if norm > 0:
                    vec /= norm
                vecs.append(vec)
            return np.stack(vecs)

    return _FakeModel()


@pytest.fixture(scope="module")
def workflow_db_context(tmp_path_factory):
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

    db_file = tmp_path_factory.mktemp("sqlite_workflow") / "workflow.db"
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
def db_session(workflow_db_context):
    security.reset_rate_limits()
    SessionTesting = workflow_db_context["SessionLocal"]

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
        db.rollback()
        db.close()
        main.app.dependency_overrides.clear()
        with workflow_db_context["engine"].begin() as conn:
            if workflow_db_context["is_postgres"]:
                conn.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE;"))
            else:
                conn.execute(text("DELETE FROM users;"))


def _create_user_and_token(db_session, email: str) -> tuple[models.User, str]:
    user = models.User(
        email=email,
        hashed_password=AuthService.get_password_hash("password123"),
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    token = AuthService.create_access_token({"sub": str(user.id)})
    return user, token


def _wait_for_terminal(client: TestClient, session_id: int, headers: dict[str, str], timeout: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/research/{session_id}", headers=headers).json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.02)
    raise AssertionError(f"Session {session_id} did not reach terminal status within {timeout}s")


def _build_happy_orchestrator(monkeypatch, call_order: list[str] | None = None):
    def _planner_resp(prompt, _sys, _n):
        if call_order is not None:
            call_order.append("Planner")
        return json.dumps(
            {
                "queries": [
                    "topological quantum error correction",
                    "lattice surgery fault tolerance",
                ]
            }
        )

    def _analysis_resp(prompt, _sys, _n):
        if call_order is not None:
            call_order.append("Analysis")
        return json.dumps(
            {
                "items": [
                    {
                        "kind": "finding",
                        "statement": "Surface code lattice surgery lowers logical error rates.",
                        "source_keys": ["S1"],
                    },
                    {
                        "kind": "contradiction",
                        "statement": "Code distance scaling differs between hardware platforms.",
                        "source_keys": ["S1", "S2", "S99"],  # S99 should be sanitized or repaired
                    },
                    {
                        "kind": "gap",
                        "statement": "Long-term cryogenic wiring scalability remains underexplored.",
                        "source_keys": [],
                    },
                ]
            }
        )

    def _analysis_repair_resp(prompt, _sys, n):
        if n == 1:
            return _analysis_resp(prompt, _sys, n)
        return json.dumps(
            {
                "items": [
                    {
                        "kind": "finding",
                        "statement": "Surface code lattice surgery lowers logical error rates.",
                        "source_keys": ["S1"],
                    },
                    {
                        "kind": "contradiction",
                        "statement": "Code distance scaling differs between hardware platforms.",
                        "source_keys": ["S1", "S2"],
                    },
                    {
                        "kind": "gap",
                        "statement": "Long-term cryogenic wiring scalability remains underexplored.",
                        "source_keys": [],
                    },
                ]
            }
        )

    def _hyp_resp(prompt, _sys, _n):
        if call_order is not None:
            call_order.append("Hypothesis")
        return json.dumps(
            {
                "hypotheses": [
                    {
                        "statement": "Increasing code distance above 7 halves logical error rate.",
                        "independent_variable": "Surface code distance",
                        "dependent_variable": "Logical error rate per cycle",
                        "verification_method": "Benchmark d=5,7,9 on superconducting qubits.",
                        "evidence_indices": [0],
                    },
                    {
                        "statement": "Multiplexed readout reduces cryogenic heat load below threshold.",
                        "independent_variable": "Readout multiplexing factor",
                        "dependent_variable": "Qubit coherence T1",
                        "verification_method": "Compare T1 across 1x and 8x multiplexing.",
                        "evidence_indices": [1],
                    },
                ]
            }
        )

    def _synth_resp(prompt, _sys, n):
        if call_order is not None and n == 1:
            call_order.append("Synthesis")
        return json.dumps(
            {
                "report_markdown": (
                    "# Executive Summary\n\n"
                    "Lattice surgery improves logical error suppression [S1] while platform scaling diverges [S2].\n\n"
                    "## References\n\n- Fake LLM reference that must be replaced"
                )
            }
        )

    tavily_results = [
        {
            "title": "Fault-Tolerant Quantum Scaling",
            "url": "https://example.org/qec-scaling",
            "content": "Hardware platforms show divergent scaling limits.",
            "published_date": "2025-02-01",
        },
        {
            "title": "Duplicate arXiv Web Mirror",
            "url": "https://arxiv.org/abs/2501.00001/",
            "content": "Same paper via trailing slash.",
            "published_date": None,
        },
    ]

    _patch_arxiv_httpx(monkeypatch, SAMPLE_ARXIV_XML)

    class _TrackedSearchAgent(SearchAgent):
        async def asearch_queries(self, queries, max_results=5, on_warning=None):
            if call_order is not None:
                call_order.append("Search")
            return await super().asearch_queries(queries, max_results=max_results, on_warning=on_warning)

    return ResearchOrchestrator(
        planner=PlannerAgent(llm=FakeLLM(_planner_resp)),
        searcher=_TrackedSearchAgent(
            tavily_client=FakeTavilyClient(results=tavily_results),
            backoff_base=0.0,
        ),
        analyzer=AnalysisAgent(llm=FakeLLM(_analysis_repair_resp)),
        hypothesizer=HypothesisAgent(llm=FakeLLM(_hyp_resp)),
        synthesizer=SynthesisAgent(llm=FakeLLM(_synth_resp)),
    )


def test_five_agent_order_persistence_and_deterministic_references(
    db_session, monkeypatch
):
    monkeypatch.setattr(memory_mod, "get_embedding_model", _make_fake_embedder)
    user, token = _create_user_and_token(db_session, "order@example.com")
    call_order: list[str] = []
    orch = _build_happy_orchestrator(monkeypatch, call_order=call_order)
    monkeypatch.setattr(main, "orchestrator", orch)

    with TestClient(main.app) as client:
        headers = {"Authorization": f"Bearer {token}"}

        resp = client.post("/research", json={"topic": "Topological Quantum Error Correction"}, headers=headers)
        assert resp.status_code == 202
        session_id = resp.json()["session_id"]

        status_body = _wait_for_terminal(client, session_id, headers)
        # Check exact 5-agent order
        assert call_order == ["Planner", "Search", "Analysis", "Hypothesis", "Synthesis"]
        assert status_body["status"] == "completed"
        assert status_body["current_agent"] == "Synthesis"

        # Deduplicated sources (2 unique: 1 web + 1 arxiv, duplicate arxiv URL merged)
        sources_resp = client.get(f"/research/{session_id}/sources", headers=headers)
        assert sources_resp.status_code == 200
        sources = sources_resp.json()
        assert [s["source_key"] for s in sources] == ["S1", "S2"]

        findings_resp = client.get(f"/research/{session_id}/findings", headers=headers)
        assert findings_resp.status_code == 200
        findings = findings_resp.json()
        assert len(findings) == 3
        contradiction = next(f for f in findings if f["kind"] == "contradiction")
        assert set(contradiction["source_keys"]) == {"S1", "S2"}

        hyp_resp = client.get(f"/research/{session_id}/hypotheses", headers=headers)
        assert hyp_resp.status_code == 200
        hyps = hyp_resp.json()
        assert len(hyps) == 2
        assert len(hyps[0]["evidence"]) >= 1
        assert hyps[0]["evidence"][0]["rank"] == 1
        assert isinstance(hyps[0]["evidence"][0]["score"], float)

    db_session.expire_all()
    report = db_session.query(models.Report).filter(models.Report.session_id == session_id).one()
    assert report.revision == 0
    assert report.draft_doc is None
    assert report.original_json["topic"] == "Topological Quantum Error Correction"
    assert "Fake LLM reference" not in report.original_markdown
    assert "## References" in report.original_markdown
    assert "**[S1]**" in report.original_markdown
    assert "**[S2]**" in report.original_markdown


def test_bad_json_triggers_single_repair_retry_then_marks_failed(db_session, monkeypatch):
    _, token = _create_user_and_token(db_session, "badjson@example.com")
    bad_planner_llm = FakeLLM(lambda _p, _s, _n: "NOT VALID JSON AT ALL")
    orch = ResearchOrchestrator(
        planner=PlannerAgent(llm=bad_planner_llm),
        searcher=SearchAgent(tavily_client=FakeTavilyClient([]), backoff_base=0.0),
        analyzer=AnalysisAgent(llm=FakeLLM(lambda *_: "{}")),
        hypothesizer=HypothesisAgent(llm=FakeLLM(lambda *_: "{}")),
        synthesizer=SynthesisAgent(llm=FakeLLM(lambda *_: "{}")),
    )
    monkeypatch.setattr(main, "orchestrator", orch)

    with TestClient(main.app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        resp = client.post("/research", json={"topic": "Invalid JSON Failure"}, headers=headers)
        assert resp.status_code == 202
        session_id = resp.json()["session_id"]

        status_body = _wait_for_terminal(client, session_id, headers)
        # Exactly 1 initial attempt + 1 repair retry = 2 LLM calls
        assert len(bad_planner_llm.calls) == 2

        assert status_body["status"] == "failed"
        assert status_body["error"]

    events = (
        db_session.query(models.ProgressEvent)
        .filter(models.ProgressEvent.session_id == session_id)
        .order_by(models.ProgressEvent.seq.asc())
        .all()
    )
    assert events[-1].status == "failed"
    assert events[-1].agent == "Planner"


def test_partial_search_outages_emit_warning_and_continue_unless_both_fail(
    db_session, monkeypatch
):
    monkeypatch.setattr(memory_mod, "get_embedding_model", _make_fake_embedder)
    _, token = _create_user_and_token(db_session, "outage@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    with TestClient(main.app) as client:
        # Case 1: Tavily fails, arXiv succeeds -> warning event + completed
        orch_tavily_down = _build_happy_orchestrator(monkeypatch)
        orch_tavily_down.searcher = SearchAgent(
            tavily_client=FakeTavilyClient(error=RuntimeError("Tavily 503")),
            backoff_base=0.0,
        )
        # Adjust synthesis & analysis to only reference S1 (since only 1 arXiv source returns)
        orch_tavily_down.analyzer = AnalysisAgent(
            llm=FakeLLM(
                lambda *_: json.dumps(
                    {
                        "items": [
                            {
                                "kind": "finding",
                                "statement": "Lattice surgery reduces logical errors.",
                                "source_keys": ["S1"],
                            }
                        ]
                    }
                )
            )
        )
        orch_tavily_down.synthesizer = SynthesisAgent(
            llm=FakeLLM(lambda *_: json.dumps({"report_markdown": "Summary [S1]."}))
        )
        monkeypatch.setattr(main, "orchestrator", orch_tavily_down)

        r1 = client.post("/research", json={"topic": "Tavily outage"}, headers=headers)
        sid1 = r1.json()["session_id"]
        assert _wait_for_terminal(client, sid1, headers)["status"] == "completed"
        evs1 = (
            db_session.query(models.ProgressEvent)
            .filter(models.ProgressEvent.session_id == sid1)
            .all()
        )
        assert any(e.agent == "Search" and e.status == "warning" and "Tavily" in (e.message or "") for e in evs1)

        # Case 2: arXiv fails, Tavily succeeds -> warning event + completed
        orch_arxiv_down = _build_happy_orchestrator(monkeypatch)
        _patch_arxiv_httpx(monkeypatch, error=httpx.ConnectTimeout("arXiv timeout"))
        monkeypatch.setattr(main, "orchestrator", orch_arxiv_down)

        r2 = client.post("/research", json={"topic": "arXiv outage"}, headers=headers)
        sid2 = r2.json()["session_id"]
        assert _wait_for_terminal(client, sid2, headers)["status"] == "completed"
        evs2 = (
            db_session.query(models.ProgressEvent)
            .filter(models.ProgressEvent.session_id == sid2)
            .all()
        )
        assert any(e.agent == "Search" and e.status == "warning" and "arXiv" in (e.message or "") for e in evs2)

        # Case 3: Both fail -> session fails
        orch_both_down = _build_happy_orchestrator(monkeypatch)
        orch_both_down.searcher = SearchAgent(
            tavily_client=FakeTavilyClient(error=RuntimeError("Tavily down")),
            backoff_base=0.0,
        )
        _patch_arxiv_httpx(monkeypatch, error=httpx.ConnectError("arXiv down"))
        monkeypatch.setattr(main, "orchestrator", orch_both_down)

        r3 = client.post("/research", json={"topic": "Total outage"}, headers=headers)
        sid3 = r3.json()["session_id"]
        assert _wait_for_terminal(client, sid3, headers)["status"] == "failed"


def test_faiss_isolation_between_sessions(db_session, monkeypatch):
    monkeypatch.setattr(memory_mod, "get_embedding_model", _make_fake_embedder)
    user_a, token_a = _create_user_and_token(db_session, "usera@example.com")
    user_b, token_b = _create_user_and_token(db_session, "userb@example.com")

    captured_evidence_prompts: list[str] = []

    def _run_for_topic(topic: str, finding_text: str):
        def _hyp(prompt, _sys, _n):
            captured_evidence_prompts.append(prompt)
            return json.dumps(
                {
                    "hypotheses": [
                        {
                            "statement": f"Hypothesis for {topic} part 1.",
                            "independent_variable": "IV1",
                            "dependent_variable": "DV1",
                            "verification_method": "Test 1",
                            "evidence_indices": [0],
                        },
                        {
                            "statement": f"Hypothesis for {topic} part 2.",
                            "independent_variable": "IV2",
                            "dependent_variable": "DV2",
                            "verification_method": "Test 2",
                            "evidence_indices": [0],
                        },
                    ]
                }
            )

        _patch_arxiv_httpx(monkeypatch, SAMPLE_ARXIV_XML)
        return ResearchOrchestrator(
            planner=PlannerAgent(llm=FakeLLM(lambda *_: json.dumps({"queries": [topic]}))),
            searcher=SearchAgent(
                tavily_client=FakeTavilyClient(
                    results=[{"title": topic, "url": f"https://example.org/{topic.replace(' ', '-')}", "content": finding_text}]
                ),
                backoff_base=0.0,
            ),
            analyzer=AnalysisAgent(
                llm=FakeLLM(
                    lambda *_: json.dumps(
                        {
                            "items": [
                                {"kind": "finding", "statement": finding_text, "source_keys": ["S1"]},
                                {"kind": "finding", "statement": f"{finding_text} detail 2", "source_keys": ["S1"]},
                                {"kind": "finding", "statement": f"{finding_text} detail 3", "source_keys": ["S1"]},
                                {"kind": "finding", "statement": f"{finding_text} detail 4", "source_keys": ["S1"]},
                            ]
                        }
                    )
                )
            ),
            hypothesizer=HypothesisAgent(llm=FakeLLM(_hyp)),
            synthesizer=SynthesisAgent(
                llm=FakeLLM(lambda *_: json.dumps({"report_markdown": f"Report for {topic} [S1]."}))
            ),
        )

    with TestClient(main.app) as client:
        monkeypatch.setattr(
            main,
            "orchestrator",
            _run_for_topic("Superconducting Qubits Alpha", "ALPHA_SECRET_FINDING_QUBIT"),
        )
        sa = client.post(
            "/research",
            json={"topic": "Superconducting Qubits Alpha"},
            headers={"Authorization": f"Bearer {token_a}"},
        ).json()["session_id"]
        assert _wait_for_terminal(client, sa, {"Authorization": f"Bearer {token_a}"})["status"] == "completed"

        monkeypatch.setattr(
            main,
            "orchestrator",
            _run_for_topic("CRISPR Prime Editing Beta", "BETA_CRISPR_FINDING"),
        )
        sb = client.post(
            "/research",
            json={"topic": "CRISPR Prime Editing Beta"},
            headers={"Authorization": f"Bearer {token_b}"},
        ).json()["session_id"]
        assert _wait_for_terminal(client, sb, {"Authorization": f"Bearer {token_b}"})["status"] == "completed"

        assert len(captured_evidence_prompts) == 2
        # Session B's hypothesis prompt MUST NOT contain any finding from Session A
        assert "ALPHA_SECRET_FINDING_QUBIT" not in captured_evidence_prompts[1]
        assert "BETA_CRISPR_FINDING" in captured_evidence_prompts[1]

        # Top-k capped at <= 3 even though 4 findings exist
        hyps_b = client.get(
            f"/research/{sb}/hypotheses",
            headers={"Authorization": f"Bearer {token_b}"},
        ).json()
        session_b_finding_ids = {
            f["id"]
            for f in client.get(
                f"/research/{sb}/findings",
                headers={"Authorization": f"Bearer {token_b}"},
            ).json()
        }
        session_a_finding_ids = {
            f["id"]
            for f in client.get(
                f"/research/{sa}/findings",
                headers={"Authorization": f"Bearer {token_a}"},
            ).json()
        }
        for hyp in hyps_b:
            for ev in hyp["evidence"]:
                assert ev["finding_id"] in session_b_finding_ids
                assert ev["finding_id"] not in session_a_finding_ids


def test_ownership_returns_404_across_all_research_endpoints(db_session, monkeypatch):
    monkeypatch.setattr(memory_mod, "get_embedding_model", _make_fake_embedder)
    _, token_a = _create_user_and_token(db_session, "owner@example.com")
    _, token_b = _create_user_and_token(db_session, "intruder@example.com")

    monkeypatch.setattr(main, "orchestrator", _build_happy_orchestrator(monkeypatch))
    with TestClient(main.app) as client:
        # Unauthenticated rejected
        assert client.post("/research", json={"topic": "auth check"}).status_code == 401

        sid = client.post(
            "/research",
            json={"topic": "Private Research"},
            headers={"Authorization": f"Bearer {token_a}"},
        ).json()["session_id"]
        _wait_for_terminal(client, sid, {"Authorization": f"Bearer {token_a}"})

        b_headers = {"Authorization": f"Bearer {token_b}"}
        assert client.get(f"/research/{sid}", headers=b_headers).status_code == 404
        assert client.get(f"/research/{sid}/events", headers=b_headers).status_code == 404
        assert client.get(f"/research/{sid}/sources", headers=b_headers).status_code == 404
        assert client.get(f"/research/{sid}/findings", headers=b_headers).status_code == 404
        assert client.get(f"/research/{sid}/hypotheses", headers=b_headers).status_code == 404
        assert client.post(f"/research/{sid}/retry", headers=b_headers).status_code == 404


def test_sse_replay_last_event_id_skips_seen_events(db_session, monkeypatch):
    monkeypatch.setattr(memory_mod, "get_embedding_model", _make_fake_embedder)
    _, token = _create_user_and_token(db_session, "sse@example.com")
    monkeypatch.setattr(main, "orchestrator", _build_happy_orchestrator(monkeypatch))

    with TestClient(main.app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        sid = client.post("/research", json={"topic": "SSE Replay"}, headers=headers).json()["session_id"]
        _wait_for_terminal(client, sid, headers)

        all_stream = client.get(f"/research/{sid}/events", headers=headers)
        assert all_stream.status_code == 200
        all_ids = [
            int(line.split(":", 1)[1].strip())
            for line in all_stream.text.splitlines()
            if line.startswith("id:")
        ]
        assert all_ids == list(range(1, len(all_ids) + 1))
        assert len(all_ids) >= 5

        replay_stream = client.get(
            f"/research/{sid}/events",
            headers={**headers, "Last-Event-ID": "3"},
        )
        assert replay_stream.status_code == 200
        replay_ids = [
            int(line.split(":", 1)[1].strip())
            for line in replay_stream.text.splitlines()
            if line.startswith("id:")
        ]
        assert replay_ids == [i for i in all_ids if i > 3]


def test_retry_clears_partial_rows_and_reruns_same_session(db_session, monkeypatch):
    monkeypatch.setattr(memory_mod, "get_embedding_model", _make_fake_embedder)
    _, token = _create_user_and_token(db_session, "retry@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # First run succeeds through Planner+Search, then fails in Analysis
    failing_orch = _build_happy_orchestrator(monkeypatch)
    failing_orch.analyzer = AnalysisAgent(llm=FakeLLM(lambda *_: "INVALID JSON"))
    monkeypatch.setattr(main, "orchestrator", failing_orch)

    with TestClient(main.app) as client:
        sid = client.post("/research", json={"topic": "Retry Workflow"}, headers=headers).json()["session_id"]
        assert _wait_for_terminal(client, sid, headers)["status"] == "failed"
        assert len(client.get(f"/research/{sid}/sources", headers=headers).json()) == 2

        # Fix orchestrator and retry the same session
        monkeypatch.setattr(main, "orchestrator", _build_happy_orchestrator(monkeypatch))
        retry_resp = client.post(f"/research/{sid}/retry", headers=headers)
        assert retry_resp.status_code == 202
        assert retry_resp.json()["session_id"] == sid

        assert _wait_for_terminal(client, sid, headers)["status"] == "completed"
        # Partial rows were cleared before rerunning (so no duplicate S1/S2 or old seq events)
        assert len(client.get(f"/research/{sid}/sources", headers=headers).json()) == 2
        assert len(client.get(f"/research/{sid}/findings", headers=headers).json()) == 3
        assert len(client.get(f"/research/{sid}/hypotheses", headers=headers).json()) == 2

        # Retrying a completed session is rejected with 409
        assert client.post(f"/research/{sid}/retry", headers=headers).status_code == 409


def test_startup_marks_stale_running_sessions_as_failed(db_session):
    user, _ = _create_user_and_token(db_session, "stale@example.com")
    stale = models.ResearchSession(
        user_id=user.id,
        topic="Interrupted Run",
        query="Interrupted Run",
        status="running",
        current_agent="Analysis",
    )
    db_session.add(stale)
    db_session.commit()
    db_session.refresh(stale)
    append_progress_event(db_session, stale.id, "Analysis", "active", "Analyzing...")

    # Trigger lifespan startup via TestClient context manager
    with TestClient(main.app):
        pass

    db_session.expire_all()
    refreshed = (
        db_session.query(models.ResearchSession)
        .filter(models.ResearchSession.id == stale.id)
        .one()
    )
    assert refreshed.status == "failed"
    assert refreshed.error == "Server restarted before completion"

    events = (
        db_session.query(models.ProgressEvent)
        .filter(models.ProgressEvent.session_id == stale.id)
        .order_by(models.ProgressEvent.seq.asc())
        .all()
    )
    assert [e.seq for e in events] == [1, 2]
    assert events[-1].status == "failed"
    assert events[-1].message == "Server restarted before completion"
