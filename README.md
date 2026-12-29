# ResearchPilot AI

**Autonomous 5-Agent Scientific & Academic Research Engine**

[![FastAPI](https://img.shields.io/badge/FastAPI-0.121.0-009688.svg?style=flat&logo=fastapi)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-19.2.0-61DAFB.svg?style=flat&logo=react)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-7.3.1-646CFF.svg?style=flat&logo=vite)](https://vite.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase%20Ready-336791.svg?style=flat&logo=postgresql)](https://supabase.com/)
[![Groq](https://img.shields.io/badge/Groq-Llama%203.3%2070B%20%7C%203.1%208B-F05A28.svg?style=flat)](https://groq.com/)
[![Tavily](https://img.shields.io/badge/Tavily-Web%20%2B%20arXiv-4A90E2.svg?style=flat)](https://tavily.com/)

---

## 1. Overview

**ResearchPilot AI** orchestrates a deterministic **five-agent autonomous research pipeline** backed by **PostgreSQL**, **replayable Server-Sent Events (SSE)**, **per-session FAISS retrieval**, and an interactive **TipTap Markdown Workspace** with optimistic locking and reversible version history.

Users authenticate with JWT credentials, launch a research mission (`POST /research`), follow live progress events (`GET /research/{id}/events` with `Last-Event-ID` replay), inspect grounded sources, findings, contradictions, gaps, and falsifiable hypotheses, and edit, snapshot, restore, and export the final research brief—with strict per-user ownership isolation across every endpoint.

---

## 2. Five-Agent Pipeline & Architecture

The backend executes the fixed 5-agent sequence inside `backend/agents/core/orchestrator.py` (`ResearchOrchestrator.run_mission`):

```text
  POST /research ──▶ 202 { session_id } ──▶ Background Task (_run_session_mission)
                                                     │
                                                     ▼
                                     1. PlannerAgent (llama-3.1-8b-instant)
                                        └─ 1–5 deduplicated search queries
                                                     │
                                                     ▼
                                     2. SearchAgent (Tavily + arXiv Atom API)
                                        └─ Deduplicated Source rows [S1..Sn]
                                        └─ Partial outage tolerance w/ warnings
                                                     │
                                                     ▼
                                     3. AnalysisAgent (llama-3.3-70b-versatile)
                                        └─ Grounded claims, findings,
                                           contradictions (>=2 sources), gaps
                                                     │
                                                     ▼
                                     4. HypothesisAgent (llama-3.3-70b-versatile)
                                        └─ Fresh per-session AgentMemory (FAISS)
                                        └─ Top-k=3 findings -> 2–3 hypotheses
                                                     │
                                                     ▼
                                     5. SynthesisAgent (llama-3.3-70b-versatile)
                                        └─ Immutable original_markdown +
                                           deterministic ## References section
```

### Architectural Guarantees
- **Fixed 5-Agent Order**: `PlannerAgent` → `SearchAgent` → `AnalysisAgent` → `HypothesisAgent` → `SynthesisAgent`.
- **Isolated Per-Session FAISS (`AgentMemory`)**: Every session creates a fresh `AgentMemory` (`all-MiniLM-L6-v2` + `faiss.IndexFlatL2(384)`, with keyword fallback when ML packages are absent). **Only `HypothesisAgent`** queries FAISS (`k=3`), preventing any cross-user or cross-session data leakage.
- **No Unauthenticated Research Runs**: `POST /research` requires Bearer JWT auth and validates topic length (`3–500` characters, no control chars).
- **Replayable SSE Streaming**: Progress events are persisted sequentially (`ProgressEvent.seq`) and streamed via `fetch` + `Authorization: Bearer <token>` (never exposing JWTs in query URLs) with `Last-Event-ID` reconnection replay.
- **Immutable Original AI Output**: A PostgreSQL trigger (`trg_reports_immutable_original`) prevents modification of `reports.original_markdown` and `reports.original_json`. User edits live in `reports.draft_doc` with optimistic locking (`base_revision` → `409 Conflict`) and `auto` / `manual` / `pre_restore` snapshots in `report_versions`.

---

## 3. Workspace & Frontend Features (`frontend/`)

- **Public Routes**: Landing page (`/`), Sign In (`/signin`), Sign Up (`/signup`).
- **Authenticated App Shell (`ProtectedRoute` + `AppShell` + `Sidebar`)**:
  - **Dashboard (`/dashboard`)**: Live stats and recent briefs derived strictly from `GET /api/v1/sessions` (zero fake/hardcoded stats).
  - **New Research (`/research/new`)**: Launches `POST /research`, streams live agent progress via `GET /research/{id}/events`, handles reconnects, and supports `POST /research/{id}/retry` on failed runs.
  - **Research Workspace (`/workspace` & `/workspace/:sessionId`)**:
    - **TipTap Report Editor**: Rich Markdown editing, tables, interactive `[S1]` `CitationNode` popovers, document outline, 2-second debounced autosave (`PUT /research/{id}/report/draft`), optimistic conflict reload, Original vs. Draft toggle, and `.md` export with deterministic `## References`.
    - **Version History**: Manual snapshots (`POST /research/{id}/report/versions`), version preview, and atomic reversible restore (`POST /research/{id}/report/versions/{n}/restore`).
    - **Inspection Tabs**: `Sources & Papers`, `Findings & Gaps`, `Hypotheses` (with ranked FAISS evidence), and `Agent Activity`.
  - **History (`/history`)**: Session archive with open-in-workspace and delete actions.
  - **Settings (`/settings`)**: Authenticated account profile and sign-out.

---

## 4. Security Architecture

- **Backend-Only Secrets**: `SECRET_KEY`, `DATABASE_URL`, `GROQ_API_KEY`, `TAVILY_API_KEY`, and `SUPABASE_SERVICE_ROLE_KEY` are read solely from backend environment variables—no hardcoded fallbacks and zero secrets in `frontend/` (`VITE_*`).
- **Strict Ownership Isolation**: Every `/research/{id}*`, `/api/v1/sessions/{id}`, and `/api/v1/uploads/{id}/signed-url` endpoint verifies `user_id == current_user.id` and returns `404` to non-owners.
- **Database Row Level Security (RLS)**: Alembic migration `0001_initial_schema` enables RLS on all 12 tables plus `alembic_version` with zero `anon`/`authenticated` policies.
- **Sliding-Window Rate Limiting (`backend/services/security.py`)**: Configurable per-route limits (`login`: 10/min, `register`: 5/min, `research`: 10/min, `chat`: 20/min, `upload`: 10/min) returning `429` with `Retry-After`.
- **Sanitization & Consistent Error Handling**:
  - `validate_topic` enforces `3–500` chars and rejects control characters.
  - `sanitize_url` allows only `http://` and `https://`; `sanitize_markdown` strips `<script>`, `<iframe>`, event handlers, and `javascript:`/`data:` URIs.
  - `install_error_handlers` returns consistent `{"error": {"code", "message"}, "detail"}` payloads without stack traces, DB URLs, or secrets.
  - `RedactingFilter` scrubs `gsk_*`, `tvly-*`, `Bearer *`, `postgresql*://`, and `eyJ*` JWTs from Python logs.
- **Explicit CORS (`get_cors_origins`)**: No `*` wildcard or `https://*.vercel.app` regex in production; accepts only explicit `CORS_ORIGINS` / `FRONTEND_URL` (plus `http://localhost:5173` & `http://127.0.0.1:5173` in local dev).
- **Private Object Storage (`backend/services/storage.py`)**: Uploads validate MIME type, extension, `os.path.basename`, and `<= 10 MB` cap (`413`/`415`), write to a private Supabase Storage bucket via `SUPABASE_SERVICE_ROLE_KEY`, fail closed with `503` if unconfigured, and serve 60-second signed URLs (`expiresIn: 60`) only to the `Upload` owner.

---

## 5. Operational Constraints & Migrations

### One-Worker Limitation
Research missions execute in-process (`asyncio.create_task`) with in-memory SSE wakeup signals (`services/events.py`) and in-memory rate-limit counters (`services/security.py`). Always run the backend as **1 worker process** (`uvicorn main:app --workers 1`). Interrupted `running` sessions are marked `failed` on startup via `cleanup_stale_running_sessions`.

### Migrations, Supabase & Backup/Rollback
- **Apply schema migrations**:
  ```bash
  cd backend
  alembic upgrade head
  ```
- **Generate SQL for Supabase SQL Editor**:
  ```bash
  cd backend
  alembic upgrade head --sql > ../supabase_schema.sql
  ```
- **Migrate legacy SQLite data (`backend/test.db`)**:
  ```bash
  cd backend
  python scripts/migrate_sqlite.py --sqlite-path test.db --database-url "$DATABASE_URL"
  ```
- **Backup & Rollback**:
  ```bash
  # Backup
  pg_dump "$DATABASE_URL" --format=custom --no-owner --no-privileges --file=backup.dump

  # Rollback one Alembic revision
  cd backend && alembic downgrade -1

  # Restore snapshot
  pg_restore --clean --if-exists --no-owner --no-privileges --dbname="$DATABASE_URL" backup.dump
  ```

See [docs/DEPLOY.md](docs/DEPLOY.md) for full Supabase, Storage, and Vercel deployment instructions.

---

## 6. Running & Testing on a Clean Machine

### Prerequisites
- Python `3.12+`
- Node.js `20+` and `npm`
- PostgreSQL 15/16 (local or Supabase Session Pooler URI)

### 1. Backend Setup & Run
```bash
cd backend
python -m venv venv
# Windows: .\venv\Scripts\Activate.ps1
# macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit backend/.env with DATABASE_URL, SECRET_KEY, GROQ_API_KEY, TAVILY_API_KEY

alembic upgrade head
uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```

### 2. Frontend Setup & Run
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

### 3. Run All Tests, Audits & Secret Scans
```bash
# Backend unit, workflow, report, security & E2E tests
cd backend
pip install pytest pip-audit
HF_HUB_OFFLINE=1 pytest -v

# Backend PostgreSQL schema/RLS/migration tests (requires separate TEST_DATABASE_URL)
TEST_DATABASE_URL="postgresql://postgres:password@localhost:5432/researchpilot_test" pytest tests/test_db.py -v

# Backend dependency vulnerability audit & offline migration SQL check
pip-audit -r requirements.txt
alembic upgrade head --sql > /dev/null

# Frontend tests, lint, audit, build & dist secret scan
cd ../frontend
npm test
npm run lint
npm audit --audit-level=high
npm run build
```
