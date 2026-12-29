# ResearchPilot AI — Full-Stack Architecture & Codebase Audit

> **Audit Scope**: Read-only inspection of the full repository (`backend/`, `frontend/`, root configuration, `README.md`, and `backend/test.db`). Every status, symbol name, route, and finding below is verified directly against source files—not inferred from `README.md`.

---

## 0. End-to-End Trace: From React Form to Saved Report

1. **User Submits Query in React (`frontend/src/App.jsx`)**:
   - Inside `DashboardPage` (`lines 1200–1465`), the `<input>` updates `query` state (`line 1337`). Submitting via Enter or `"Generate Brief →"` invokes `handleGenerate()` (`lines 1242–1272`).
   - `handleGenerate()` resets `agentUpdates` and `finalReport`, sets `generating = true`, reads `token` from `AuthContext` (`localStorage.getItem("rp_token")`), and opens a browser `EventSource` to:
     ```
     ${API}/research?topic=${encodeURIComponent(query)}&token=${token}
     ```
     where `API = import.meta.env.VITE_API_URL || (import.meta.env.DEV ? "http://127.0.0.1:8000" : "")` (`line 116`).
2. **SSE Endpoint Authenticates & Creates DB Session (`backend/main.py`)**:
   - `stream_research()` (`GET /research`, `lines 169–219`) receives `topic` and optional query param `token`.
   - If `token` is present, `get_current_user_from_query()` (`lines 67–80`) decodes the HS256 JWT and loads `models.User`. (If `token` is omitted, `current_user` is `None`.)
   - Inside `event_generator()`, if `current_user` exists, a `models.ResearchSession` row is inserted with `topic=topic`, `query=topic`, `user_id=current_user.id`, `status="processing"` and committed (`lines 184–192`).
3. **Orchestrator Executes the 5-Agent Pipeline (`backend/agents/core/orchestrator.py`)**:
   - `main.py` calls `async for update in orchestrator.run_mission(topic):` (`line 197`) using the module-level singleton `orchestrator` (`line 86`).
   - **Step 1 — Planner**: `run_mission` yields `{"agent": "Planner", "status": "active", ...}` and calls `await self.planner.agenerate_plan(topic)` (`PlannerAgent`, `llama-3.1-8b-instant`) → returns a 3-element `list[str]` of search queries.
   - **Steps 2 & 3 — Search & Analysis (Parallel)**: `run_mission` yields `"Search"` and `"Analysis"` active events, then runs `asyncio.gather(*(_investigate(q) for q in plan))`. Each `_investigate(q)` task:
     - Calls `await self.searcher.aexecute_search(q)` (`SearchAgent` → `TavilyClient.search(..., search_depth="basic", max_results=5)`) → returns formatted `SOURCE` / `TITLE` / `CONTENT` string.
     - Calls `self.memory.add_fact(raw_data)` on the shared `AgentMemory` instance (`memory.py`).
     - Calls `await self.analyzer.aanalyze_results(q, raw_data)` (`AnalysisAgent`, `llama-3.3-70b-versatile`) → returns structured Markdown analysis string.
   - **Step 4 — Hypothesis**: `run_mission` yields `"Hypothesis"` active, queries `self.memory.retrieve_relevant(topic, k=3)`, joins the top 3 raw search snippets into `context`, and calls `await self.hypothesizer.agenerate_hypotheses(topic, context)` (`HypothesisAgent`, `llama-3.3-70b-versatile`).
   - **Step 5 — Synthesis**: `run_mission` yields `"Synthesis"` active and calls `await self.synthesizer.asynthesize(topic, list(results) + [hypotheses])` (`SynthesisAgent`, `llama-3.3-70b-versatile`), then yields `{"type": "complete", "content": final_report}`.
4. **Streaming & Persistence (`backend/main.py`)**:
   - Each yielded dictionary is sent as `data: <json>\n\n` via `StreamingResponse(..., media_type="text/event-stream")`.
   - When `update.get("type") == "complete"`, `final_report` is captured (`line 200`).
   - After the loop finishes, if `new_session` exists, `main.py` sets `status = "completed"`, `ai_analysis = final_report`, `time_taken = f"{elapsed_seconds}s"`, `papers_count = random.randint(3, 15)` (`line 210` — **random placeholder, not actual paper count**), and commits to SQLite (`backend/test.db` locally).
5. **Frontend Rendering & History Refresh (`frontend/src/App.jsx`)**:
   - `es.onmessage` (`lines 1251–1266`) appends intermediate events to `agentUpdates` (rendered under `"🤖 Live Agent Feed"`).
   - On `data.type === "complete"`, it calls `setFinalReport(data.content)`, `setGenerating(false)`, and `es.close()`.
   - `generating` changing triggers `useEffect([token, generating])` (`lines 1232–1240`), which calls `GET /api/v1/sessions` with `Authorization: Bearer ${token}` to refresh the session list and dynamic stats.
   - Note: `finalReport` is rendered in a `<pre>` block (`line 1418`); `DashboardPage` does not write the report to `localStorage`—it only persists `rp_user` and `rp_token` in `localStorage`.

---

## 1. Complete File Tree & Purpose

> Excludes generated/ignored directories (`frontend/node_modules/`, `frontend/dist/`, `__pycache__/`, `.git/`).

| Path | Purpose |
| :--- | :--- |
| `.gitignore` | Git exclusions (`.env`, `*.db`, `uploads/`, `node_modules/`, `dist/`, `__pycache__/`, `.vercel`). |
| `README.md` | Project documentation (contains claims about arXiv & FAISS that exceed actual runtime behavior—see Section 2). |
| `vercel.json` | Root Vercel Services config mapping `/auth/*`, `/research*`, `/api/*`, `/docs`, `/openapi.json` to `backend/` and `/*` to `frontend/`. |
| `docs/AUDIT.md` | This architecture & codebase audit document. |
| `docs/RULES.md` | Engineering guardrails for subsequent phases. |
| `backend/.env` | Local environment secrets (`DATABASE_URL`, `GROQ_API_KEY`, `GROQ_MODEL`, `TAVILY_API_KEY`, `SECRET_KEY`). Ignored by Git. |
| `backend/.env.example` | Template listing expected backend environment variables. |
| `backend/main.py` | FastAPI application entrypoint: CORS, DB table creation, singleton `ResearchOrchestrator`, auth router mount, `/`, `/api/v1/health`, `/api/v1/upload`, `/api/v1/sessions`, `/api/v1/sessions/{session_id}`, `/research` SSE, `/api/v1/chat`. |
| `backend/requirements.txt` | Pinned Python dependencies for backend & Vercel serverless deployment (note: omits `faiss-cpu`, `sentence-transformers`, `numpy`, `feedparser`). |
| `backend/test.db` | Local SQLite database containing `users` (4 rows), `research_sessions` (24 rows), `papers` (0 rows), `session_papers` (0 rows). |
| `backend/vercel.json` | Standalone Vercel serverless config setting `maxDuration: 60` for `main.py`. |
| `backend/uploads/` | Local upload target directory for `POST /api/v1/upload` (currently empty). |
| `backend/agents/__init__.py` | Python package marker. |
| `backend/agents/pipeline.py` | Standalone synchronous CLI runner (`ResearchPilot`) writing `Final_Research_Report.md` (not used by FastAPI). |
| `backend/agents/core/__init__.py` | Python package marker. |
| `backend/agents/core/llm_client.py` | `GroqClient` and `get_shared_client()` singleton wrapping Groq chat completions (`generate` / `agenerate`). |
| `backend/agents/core/memory.py` | `AgentMemory`: uses `SentenceTransformer('all-MiniLM-L6-v2')` + `faiss.IndexFlatL2(384)` if installed, else keyword+recency in-memory fallback. |
| `backend/agents/core/orchestrator.py` | `ResearchOrchestrator`: coordinates the 5-agent mission pipeline and yields SSE progress dicts. |
| `backend/agents/core/vector_store.py` | Standalone `VectorStore` helper class with self-test; **unused** by `orchestrator.py` or `main.py`. |
| `backend/agents/logic/__init__.py` | Python package marker. |
| `backend/agents/logic/planner_agent.py` | `PlannerAgent`: decomposes research topic into 3 search queries (`generate_plan` / `agenerate_plan`). |
| `backend/agents/logic/search_agent.py` | `SearchAgent`: runs Tavily web search (`execute_search` / `aexecute_search`). |
| `backend/agents/logic/analysis_agent.py` | `AnalysisAgent`: summarizes raw search text into findings (`analyze_results` / `aanalyze_results`). |
| `backend/agents/logic/hypothesis_agent.py` | `HypothesisAgent`: generates 2–3 falsifiable hypotheses from retrieved context (`generate_hypotheses` / `agenerate_hypotheses`). |
| `backend/agents/logic/synthesis_agent.py` | `SynthesisAgent`: compiles all sub-analyses and hypotheses into final report (`synthesize` / `asynthesize`). |
| `backend/app/__init__.py` | Python package marker. |
| `backend/app/database.py` | SQLAlchemy `engine`, `SessionLocal`, `Base`, `get_db()`, resolving local `backend/test.db`, Postgres URLs, or Vercel `/tmp/test.db`. |
| `backend/app/models.py` | SQLAlchemy ORM models: `User`, `ResearchPaper`, `ResearchSession`, and `session_papers` association table. |
| `backend/app/routers/__init__.py` | Python package marker. |
| `backend/app/routers/auth.py` | Auth router (`/auth`): `POST /auth/register`, `POST /auth/login`, `GET /auth/me`. |
| `backend/app/services/__init__.py` | Python package marker. |
| `backend/app/services/auth_service.py` | `AuthService` (bcrypt hash/verify, JWT HS256 creation) and `get_current_user` OAuth2 dependency. |
| `frontend/.env.example` | Template documenting optional `VITE_API_URL`. |
| `frontend/.gitignore` | Frontend git exclusions (`node_modules`, `dist`, `*.local`). |
| `frontend/eslint.config.js` | ESLint 9 flat config for `**/*.{js,jsx}` with React Hooks and React Refresh plugins. |
| `frontend/index.html` | HTML shell mounting `#root` and loading `src/main.jsx`. |
| `frontend/package.json` | React 19 + Vite 7 + Framer Motion 12 + React Router DOM 7 manifest and scripts (`dev`, `build`, `lint`, `preview`). |
| `frontend/package-lock.json` | NPM lockfile. |
| `frontend/vercel.json` | SPA fallback rewrite (`/(.*) -> /index.html`) for standalone frontend Vercel deploy. |
| `frontend/vite.config.js` | Vite config (`build.outDir = 'dist'`, dev server port `5173`, proxy for `/auth`, `/research`, `/api`). |
| `frontend/public/vite.svg` | Favicon SVG referenced by `index.html`. |
| `frontend/src/main.jsx` | React 19 `createRoot` mount rendering `<App />` inside `<React.StrictMode>`. |
| `frontend/src/App.jsx` | Complete 1,525-line React app: styles, `AuthProvider`, `ProtectedRoute`, UI primitives, `LandingPage`, `SignInPage`, `SignUpPage`, `DashboardPage`, `AnimatedRoutes`. |
| `frontend/src/App.css` | Leftover Vite starter stylesheet (**never imported**). |
| `frontend/src/index.css` | Leftover Vite starter stylesheet (**never imported**). |
| `frontend/src/assets/react.svg` | Leftover Vite starter SVG (**never imported**). |

---

## 2. Feature & Subsystem Audit Matrix

| Item | Status | File Path & Symbol | Evidence & Architectural Findings |
| :--- | :--- | :--- | :--- |
| **Five Agents** | **Implemented** | `backend/agents/logic/planner_agent.py` (`PlannerAgent`), `search_agent.py` (`SearchAgent`), `analysis_agent.py` (`AnalysisAgent`), `hypothesis_agent.py` (`HypothesisAgent`), `synthesis_agent.py` (`SynthesisAgent`) | All 5 agents exist with both sync and async methods (`agenerate_plan`, `aexecute_search`, `aanalyze_results`, `agenerate_hypotheses`, `asynthesize`). Note: `PlannerAgent` parses LLM list output via `eval()` (`lines 38, 63`), and `AnalysisAgent` outputs are passed to `SynthesisAgent` but **not** to `HypothesisAgent`. |
| **Orchestrator** | **Implemented** | `backend/agents/core/orchestrator.py` (`ResearchOrchestrator.run_mission`) | Executes Planner → parallel Search+Analysis (`asyncio.gather`) → Hypothesis → Synthesis and yields SSE dict updates. Caveat: catches exceptions internally (`lines 43–44`) and yields `{"type": "error"}` without raising, causing `main.py` to record `status="completed"` even on agent errors. |
| **Groq** | **Implemented** | `backend/agents/core/llm_client.py` (`GroqClient`, `get_shared_client`) | Connects via `groq.Groq(api_key=GROQ_API_KEY)`. Uses `GROQ_MODEL` (default `llama-3.3-70b-versatile`) and `GROQ_FAST_MODEL` (`llama-3.1-8b-instant`). Note: `backend/main.py` (`line 237`) creates a new `GroqClient()` per `/api/v1/chat` call instead of calling `get_shared_client()`. |
| **Tavily** | **Implemented** | `backend/agents/logic/search_agent.py` (`SearchAgent.execute_search`, `aexecute_search`) | Uses `TavilyClient(api_key=TAVILY_API_KEY).search(query=query, search_depth="basic", max_results=5)`. Returns concatenated `SOURCE`, `TITLE`, `CONTENT` blocks (or an error string `"Error during search: ..."` on failure, which downstream agents treat as data). |
| **arXiv** | **Missing** | `backend/app/models.py` (`ResearchPaper.arxiv_id`), `README.md` | **Not implemented anywhere in runtime code.** No `arxiv_service`, `feedparser`, or `export.arxiv.org` HTTP call exists in `backend/`. Only the `papers` ORM table (`arxiv_id` column) and `README.md` mention it; `papers` has 0 rows in `backend/test.db`. |
| **Sentence Transformers + FAISS** | **Partial** | `backend/agents/core/memory.py` (`AgentMemory`), `backend/agents/core/orchestrator.py` (`lines 8, 25, 36`), `backend/main.py` (`line 86`) | **1) Is it really filled?** Yes during runtime (`_investigate` calls `self.memory.add_fact(raw_data)` for each Tavily result). **However**, `faiss-cpu` and `sentence-transformers` are **not** in `backend/requirements.txt` (though installed in the local Python environment, so locally `_HAS_FAISS=True`, while on a clean/Vercel install `_HAS_FAISS=False` and it uses the keyword fallback).<br>**2) Is top-3 really inserted into the Hypothesis prompt?** Yes: `orchestrator.py` (`line 36`) runs `context = "\n".join(self.memory.retrieve_relevant(topic, k=3))` and passes `context` as `analyzed_data` into `HypothesisAgent.agenerate_hypotheses()`, which embeds `{analyzed_data}` into the prompt.<br>**3) Is it shared between users?** **YES (Critical Isolation Bug):** `orchestrator` is instantiated once globally at module load (`backend/main.py:86`) and `self.memory = AgentMemory()` is created once in `__init__`. Facts from all users and sessions accumulate indefinitely in one shared FAISS index / list without user or session scoping or clearing. |
| **JWT Auth** | **Implemented** | `backend/app/routers/auth.py` (`register`, `login`, `get_me`), `backend/app/services/auth_service.py` (`AuthService`, `get_current_user`), `frontend/src/App.jsx` (`AuthProvider`, `SignInPage`, `SignUpPage`, `ProtectedRoute`) | Uses `HS256` JWT (`ACCESS_TOKEN_EXPIRE_MINUTES = 1440`) and `passlib` bcrypt. Gaps: `SignUpPage` has a `"Full name"` input (`App.jsx:1069`) that is never sent to `/auth/register` (`User` has no name column); `AuthContext` checks `!!user` in `localStorage` without verifying token validity/expiry via `/auth/me`; `GoogleBtn` (`App.jsx:538`) and `"Forgot password?"` (`line 1034`) are dead UI controls. |
| **DB Models** | **Partial** | `backend/app/models.py` (`User`, `ResearchPaper`, `ResearchSession`, `session_papers`), `backend/app/database.py` | Tables are created on startup via `Base.metadata.create_all(bind=engine)`. `User` and `ResearchSession` are actively used. `ResearchPaper` and `session_papers` are **never written or queried** anywhere (`papers=0`, `session_papers=0` in `test.db`), and `ResearchSession.papers_count` is filled with `random.randint(3, 15)` (`backend/main.py:210`). |
| **History** | **Partial** | `backend/main.py` (`get_sessions`, `delete_session`), `frontend/src/App.jsx` (`DashboardPage`, `RECENT_BRIEFS`, `DASH_STATS`) | `GET /api/v1/sessions` returns user-owned sessions ordered by `created_at` desc, and `DashboardPage` loads and displays them (clicking a brief displays `brief.report`). Gaps: `DELETE /api/v1/sessions/{session_id}` has no frontend UI; when `sessions.length === 0`, the UI renders fake `RECENT_BRIEFS` and `DASH_STATS` (`App.jsx:1188–1199, 1430`); `dynamicStats` hardcodes `hypotheses = briefs * 3` (`line 1221`) and sums the random `papers_count`. |
| **Report Generation** | **Implemented** | `backend/agents/logic/synthesis_agent.py` (`SynthesisAgent.asynthesize`), `backend/main.py` (`lines 197–214`), `frontend/src/App.jsx` (`lines 1414–1421`) | Synthesizes report string, persists to `ResearchSession.ai_analysis`, and renders raw text in `<pre>` in `DashboardPage`. Note: no Markdown parsing/rendering or PDF/Markdown/LaTeX export exists. |
| **SSE** | **Implemented** | `backend/main.py` (`stream_research`, `get_current_user_from_query`), `frontend/src/App.jsx` (`handleGenerate`, `line 1248`) | Uses FastAPI `StreamingResponse(..., media_type="text/event-stream")` and browser `EventSource`. **How token is sent**: passed in the **URL query string** (`GET /research?topic=...&token=<jwt>`). Token is optional (`if token else None`), allowing unauthenticated requests. |
| **File Upload** | **Partial** | `backend/main.py` (`upload_file`, `POST /api/v1/upload`, `lines 107–119`) | Backend saves uploaded file to `{UPLOAD_DIR}/{current_user.id}_{file.filename}`. **Missing**: no frontend upload UI or API call, no filename sanitization (path traversal risk), and uploaded files are never read or used by any agent. |
| **Routing** | **Partial** | `backend/main.py`, `backend/app/routers/auth.py`, `frontend/src/App.jsx` (`AnimatedRoutes`) | Backend routes all work. Frontend React Router covers `/`, `/signin`, `/signup`, `/dashboard`, `* -> /`. Gaps: Dashboard nav tabs `["briefs", "agents", "analytics"]` (`App.jsx:1292`) set `activeTab` state that is **never read** in JSX; `"View all →"` (`line 1427`) and footer links `["Privacy", "Terms", "Docs", "API"]` (`line 885`) are dead buttons. |
| **Styling** | **Implemented** | `frontend/src/App.jsx` (`GlobalStyles`, `RouteBackground`, `GlassCard`, `AmbientParticles`) | Implemented via `<style>` CSS keyframes/classes (`Syne` + `DM Mono` Google Fonts, `.glass`, `.shimmer-text`, `.shimmer-btn`) and inline React styles + Framer Motion animations. Leftover `frontend/src/App.css` and `index.css` are unreferenced. |

---

## 3. Complete API Route Inventory

| Method | Path | Auth | Owner Check | Request Shape | Response Shape |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET` | `/` | None | N/A | — | `{"status": "online", "message": "ResearchPilot AI Core is running.", "docs": "/docs"}` |
| `GET` | `/api/v1/health` | None | N/A | — | `{"status": "online", "message": "ResearchPilot AI Core is running.", "docs": "/docs"}` |
| `POST` | `/auth/register` | None | N/A | JSON `{ "email": EmailStr, "password": str }` (`RegisterRequest`) | `200`: `{ "access_token": str, "token_type": "bearer" }`; `400` if email exists |
| `POST` | `/auth/login` | None | N/A | Form (`OAuth2PasswordRequestForm`): `username` (email), `password` | `200`: `{ "access_token": str, "token_type": "bearer" }`; `401` on bad credentials |
| `GET` | `/auth/me` | Bearer JWT (`get_current_user`) | Self (`current_user.id`) | Header `Authorization: Bearer <jwt>` | `200`: `{ "id": int, "email": str }` (`UserResponse`); `401` if invalid |
| `POST` | `/api/v1/upload` | Bearer JWT (`get_current_user`) | Prefixes `{current_user.id}_` to filename | `multipart/form-data` with `file: UploadFile` | `200`: `{ "info": str, "path": str }`; `500` on error |
| `GET` | `/api/v1/sessions` | Bearer JWT (`get_current_user`) | **Yes** (`ResearchSession.user_id == current_user.id`) | Header `Authorization: Bearer <jwt>` | `200`: `List[{ id: int, query: str, agents: 5, papers: int, time: str, status: str, date: str, report: str \| null }]` |
| `DELETE` | `/api/v1/sessions/{session_id}` | Bearer JWT (`get_current_user`) | **Yes** (`id == session_id` AND `user_id == current_user.id`) | Path `session_id: int`; Header `Authorization: Bearer <jwt>` | `200`: `{ "status": "success", "message": "Session deleted successfully" }`; `404` if not found |
| `GET` | `/research` | **Optional** Query JWT (`token: str \| None`) | Attaches `user_id` only if `token` supplied | Query `topic: str` (required), `token: str` (optional) | `text/event-stream`: `data: {"agent": str, "status": "active", "msg": str}\n\n`, then `data: {"type": "complete", "content": str}\n\n` or `data: {"type": "error", "msg": str}\n\n` |
| `POST` | `/api/v1/chat` | Bearer JWT (`get_current_user`) | Auth only (stateless; no session check) | JSON `{ "message": str }` (`ChatRequest`) | `200`: `{ "response": str }`; `500` on error |

---

## 4. Current Output Structure of Each Agent

1. **`PlannerAgent` (`planner_agent.py`)**
   - **Signature**: `agenerate_plan(topic: str) -> list[str]` (uses `fast_model`, `max_tokens=200`).
   - **Output**: A Python `list` of 3 search query strings parsed via `eval(response[start:end])`, falling back to `[f"{topic} overview", f"{topic} latest developments", f"{topic} future outlook"]` on exception.
2. **`SearchAgent` (`search_agent.py`)**
   - **Signature**: `aexecute_search(query: str, max_results: int = 5) -> str`.
   - **Output**: A single string joining up to 5 Tavily results with `"\n---\n"`, each block formatted as:
     ```text
     SOURCE: <url>
     TITLE: <title>
     CONTENT: <content>
     ```
     or `"Error during search: <error>"` on exception.
3. **`AnalysisAgent` (`analysis_agent.py`)**
   - **Signature**: `aanalyze_results(research_topic: str, raw_data: str) -> str`.
   - **Output**: Free-form Markdown string with headings/bullet points, factual claims with source URLs, discrepancy notes, and a `'Recent Papers'` section with publication years (or `"Error during analysis: <error>"`).
4. **`HypothesisAgent` (`hypothesis_agent.py`)**
   - **Signature**: `agenerate_hypotheses(topic: str, analyzed_data: str) -> str`.
   - **Output**: Free-form Markdown string containing 2–3 falsifiable hypotheses specifying Independent/Dependent variables and a `'Verification Method'` (or `"Error during hypothesis generation: <error>"`).
5. **`SynthesisAgent` (`synthesis_agent.py`)**
   - **Signature**: `asynthesize(main_topic: str, all_analyses: list[str]) -> str`.
   - **Output**: Free-form Markdown report string merging `results + [hypotheses]` with an executive summary, preserved URL citations, and a `'Recent Papers'` section (or `"Error during synthesis: <error>"`).

---

## 5. Exact Commands (Install, Run, Test) & Existing Tests

### Existing Tests
- **None.** There are currently **0** unit or integration test files in `backend/` or `frontend/`. (`backend/agents/pipeline.py`, `backend/agents/core/vector_store.py`, and `backend/agents/logic/{planner,search,analysis}_agent.py` contain `__main__` self-test blocks only.)

### Install Commands
```powershell
# Backend (from repository root)
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Frontend (from repository root)
cd frontend
npm install
```

### Run Commands (Development)
```powershell
# Terminal 1 — Backend (FastAPI + Uvicorn on http://127.0.0.1:8000)
cd backend
python main.py

# Terminal 2 — Frontend (Vite dev server on http://localhost:5173)
cd frontend
npm run dev
```

### Build, Lint & Verification Commands
```powershell
# Frontend production build (verified passing: 438 modules, 0 errors)
npm --prefix frontend run build

# Frontend ESLint check (currently fails with 13 errors, 2 warnings in frontend/src/App.jsx)
npm --prefix frontend run lint

# Backend app import & health route smoke check (verified passing with HF_HUB_OFFLINE=1)
$env:HF_HUB_OFFLINE="1"; python -c "import sys; sys.path.insert(0, 'backend'); import main; from fastapi.testclient import TestClient; c = TestClient(main.app); print(c.get('/').json(), c.get('/api/v1/health').json())"
```

---

## 6. Security Findings

> Variable/secret **names and locations** only; no secret values are disclosed.

1. **Live Secret File Present on Disk (`backend/.env`)**:
   - Contains `GROQ_API_KEY`, `TAVILY_API_KEY`, `SECRET_KEY`, `DATABASE_URL`, `GROQ_MODEL`. Currently excluded from Git via `.gitignore` (not committed in `5c301c6`), but should be rotated if ever shared or exposed locally.
2. **Hardcoded Fallback JWT Secret in Source Code (`backend/app/services/auth_service.py:12`)**:
   - `SECRET_KEY = os.getenv("SECRET_KEY", "hc-super-secret-key-2026")` — if `SECRET_KEY` is omitted in production, tokens are signed with a public hardcoded string.
3. **JWT Token Passed in URL Query String (`frontend/src/App.jsx:1248`, `backend/main.py:171`)**:
   - `GET /research?topic=...&token=...` exposes bearer JWTs in browser history, server/Vercel access logs, and proxy logs.
4. **Unauthenticated Access Allowed on `GET /research` (`backend/main.py:173`)**:
   - `current_user = await get_current_user_from_query(token, db) if token else None` allows any anonymous caller to trigger paid Groq + Tavily API calls without a token.
5. **Arbitrary Code Execution via `eval()` on LLM Output (`backend/agents/logic/planner_agent.py:38, 63`)**:
   - `plan = eval(response[start:end])` executes whatever Python expression appears inside `[...]` in the LLM response (prompt-injection risk via `topic`).
6. **Path Traversal in File Upload (`backend/main.py:114`)**:
   - `os.path.join(UPLOAD_DIR, f"{current_user.id}_{file.filename}")` uses unsanitized `file.filename`; `os.path.basename` is missing (note: `{current_user.id}_` prefix blocks leading `/` overwrite on the first segment, but `../` or path separators in `file.filename` are not stripped).
7. **Cross-User Data Leakage via Shared Global `AgentMemory` (`backend/main.py:86`, `backend/agents/core/orchestrator.py:8`)**:
   - A single `AgentMemory` FAISS index / document list is shared across all authenticated and unauthenticated users for the lifetime of the server process.
8. **XSS-Adjacent / Error Leakage & Missing Password Length Enforcement**:
   - `backend/app/routers/auth.py` (`RegisterRequest`) does not enforce minimum password length on the backend (`str` of length 1 is accepted via API).
   - Endpoints `upload_file`, `stream_research`, `chat_with_pilot` return raw `str(e)` exception details to clients.
   - `auth.py` routes (`register`, `login`, `get_me`) and `chat_with_pilot` have no rate limiting; `POST /api/v1/chat` (`main.py:229`) checks auth (`get_current_user`) but does not bind chats to any owned session.

---

## 7. Existing SQLite Data Migration Assessment

Inspected `backend/test.db` directly via `sqlite3`:
- **Tables & Row Counts**:
  - `users`: **4 rows** (`id`, `email`, `hashed_password`)
  - `research_sessions`: **24 rows** (`id`, `topic`, `query`, `status`, `ai_analysis`, `papers_count`, `time_taken`, `created_at`, `user_id`) — `23` `completed`, `1` `processing` (`time_taken IS NULL`), `0` orphaned (`user_id IS NULL`)
  - `papers`: **0 rows** (`id`, `arxiv_id`, `title`, `summary`, `url`, `authors`, `published_date`)
  - `session_papers`: **0 rows** (`session_id`, `paper_id`)
- **Does `backend/test.db` need schema migration for the current codebase?**
  - **No.** Its DDL matches `backend/app/models.py` column-for-column.
- **When WILL migration be required?**
  1. **Deploying to Vercel / PostgreSQL**: `backend/test.db` is local and gitignored; Vercel's `/tmp/test.db` is ephemeral. Moving to managed PostgreSQL requires `Base.metadata.create_all` on Postgres (plus exporting/importing the 4 users and 24 sessions if you wish to keep local history).
  2. **Adding Columns to Existing Tables**: `Base.metadata.create_all(bind=engine)` does **not** alter existing tables. If future work adds columns (e.g., `users.name` for the SignUp form or extra fields on `research_sessions`), an explicit `ALTER TABLE` script or Alembic migration is required.
  3. **Stuck Session Cleanup**: One existing row in `research_sessions` has `status = 'processing'` and `time_taken IS NULL`.

---

## 8. Placeholder-to-Path Mapping Table

| Placeholder | Real Repository Path(s) |
| :--- | :--- |
| `<db>` | `backend/app/database.py` (engine, `SessionLocal`, `Base`, `get_db`) & `backend/test.db` (local SQLite file) |
| `<models>` | `backend/app/models.py` (`User`, `ResearchPaper`, `ResearchSession`, `session_papers`) |
| `<routes>` | `backend/main.py` (`/`, `/api/v1/health`, `/api/v1/upload`, `/api/v1/sessions`, `/api/v1/sessions/{session_id}`, `/research`, `/api/v1/chat`) & `backend/app/routers/auth.py` (`/auth/register`, `/auth/login`, `/auth/me`) |
| `<orchestrator>` | `backend/agents/core/orchestrator.py` (`ResearchOrchestrator`) |
| `<agents>` | `backend/agents/logic/planner_agent.py`, `backend/agents/logic/search_agent.py`, `backend/agents/logic/analysis_agent.py`, `backend/agents/logic/hypothesis_agent.py`, `backend/agents/logic/synthesis_agent.py` |
| `<vector>` | `backend/agents/core/memory.py` (`AgentMemory` — active) & `backend/agents/core/vector_store.py` (`VectorStore` — unused helper) |
| `<frontend>` | `frontend/src/App.jsx` (plus entry/config files `frontend/src/main.jsx`, `frontend/index.html`, `frontend/vite.config.js`) |
