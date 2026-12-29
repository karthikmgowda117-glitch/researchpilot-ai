# ResearchPilot AI

**Autonomous 5-Agent Scientific & Academic Research Engine**

[![FastAPI](https://img.shields.io/badge/FastAPI-0.121.0-009688.svg?style=flat&logo=fastapi)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-19.2.0-61DAFB.svg?style=flat&logo=react)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-7.3.1-646CFF.svg?style=flat&logo=vite)](https://vite.dev/)
[![Groq](https://img.shields.io/badge/Groq-Llama%203.3%2070B%20%7C%203.1%208B-F05A28.svg?style=flat)](https://groq.com/)
[![Tavily](https://img.shields.io/badge/Tavily-AI%20Search-4A90E2.svg?style=flat)](https://tavily.com/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0.47-D71F00.svg?style=flat)](https://www.sqlalchemy.org/)
[![Vercel](https://img.shields.io/badge/Deploy-Vercel%20Ready-000000.svg?style=flat&logo=vercel)](https://vercel.com/)

---

## 1. Main Idea & Vision

Scientific and technical research normally requires hours of fragmented manual work: decomposing a broad question into searchable angles, querying multiple web and literature sources, reading conflicting results, tracking citations, and synthesizing what gaps remain unexplored.

**ResearchPilot AI** solves this by orchestrating a team of **five specialized autonomous AI agents** behind a real-time streaming dashboard. A user enters a single research question, watches the 5-agent pipeline plan, search, analyze, ideate, and synthesize live over Server-Sent Events (SSE), and receives a structured research brief complete with **source-cited claims**, **recent paper summaries with publication years**, **contradiction detection**, and **2–3 novel, falsifiable scientific hypotheses**—all persisted per user account for review at any time.

---

## 2. Complete Feature List

### Autonomous Multi-Agent Research Engine
- **5-Stage Cognitive Pipeline**: Coordinates `PlannerAgent`, `SearchAgent`, `AnalysisAgent`, `HypothesisAgent`, and `SynthesisAgent` via `ResearchOrchestrator`.
- **Parallelized Investigation**: Runs Tavily web/literature searches and LLM analyses concurrently across all planned sub-queries using `asyncio.gather` and `asyncio.to_thread`.
- **Dual-Model Groq Inference**: Uses `llama-3.1-8b-instant` (`GROQ_FAST_MODEL`) for fast query decomposition and `llama-3.3-70b-versatile` (`GROQ_MODEL`) for deep analysis, hypothesis generation, and synthesis via a shared singleton `GroqClient`.
- **Real-Time SSE Telemetry (`GET /research`)**: Streams live agent status updates (`Planner`, `Search`, `Analysis`, `Hypothesis`, `Synthesis`) and the final report directly to the frontend via `EventSource`.
- **Contradiction & Gap Detection**: `AnalysisAgent` explicitly flags conflicting findings across sources, while `HypothesisAgent` targets "XOR" discoveries and research gaps.
- **Testable Scientific Hypothesis Formulation**: Every generated hypothesis includes falsifiability framing, independent and dependent variables, and a proposed verification method.
- **Citation & Paper Preservation**: `AnalysisAgent` and `SynthesisAgent` preserve source URLs and compile a dedicated **Recent Papers** section with publication years.
- **Dual-Mode Semantic Memory (`AgentMemory` & `VectorStore`)**: Uses FAISS (`IndexFlatL2`) + `SentenceTransformer('all-MiniLM-L6-v2')` 384-dimensional embeddings when native ML packages are installed, and seamlessly falls back to a lightweight keyword-overlap + recency store in serverless environments (such as Vercel).
- **Standalone CLI Runner**: Includes `backend/agents/pipeline.py` (`ResearchPilot`) to run missions directly from the terminal and export `Final_Research_Report.md`.

### Backend API, Persistence & Security
- **JWT OAuth2 Authentication**: Registration (`/auth/register`), OAuth2 password login (`/auth/login`), and current-user lookup (`/auth/me`) backed by `passlib[bcrypt]` password hashing and `HS256` JWT tokens (24-hour expiry).
- **Per-User Research History**: Automatically saves every SSE research session (`topic`, `query`, `status`, `ai_analysis`, `papers_count`, `time_taken`, `created_at`) to the database and exposes `GET /api/v1/sessions` and `DELETE /api/v1/sessions/{session_id}`.
- **Pilot Assistant Chat (`POST /api/v1/chat`)**: Authenticated endpoint powered by `GroqClient` for asking follow-up questions about reports or general topics.
- **File Upload Endpoint (`POST /api/v1/upload`)**: Authenticated multipart upload handler storing user-scoped files (`{user_id}_{filename}`) in `uploads/` locally or `/tmp/uploads` on Vercel.
- **Cloud & Serverless Database Readiness**: Supports SQLite locally (`backend/test.db`), automatic `/tmp/test.db` fallback on Vercel's read-only filesystem, and managed PostgreSQL (`postgresql://` / `postgres://`) via `DATABASE_URL`.
- **Automatic API Docs & Health Checks**: OpenAPI Swagger UI at `/docs` and health status at `/` and `/api/v1/health`.

### Frontend Web Application (`frontend/`)
- **Animated Landing Page (`/`)**:
  - Floating parallax agent cards (`Planner`, `Search`, `Analysis`, `Synthesis`, `Hypothesis`) driven by mouse movement (`useMotionValue`, `useSpring`, `useTransform`).
  - Interactive **Live Demo Simulator** ("Watch 5 Agents Think Together") that steps through simulated agent progress bars and streams sample hypotheses.
  - Capability comparison matrix (`ResearchPilot AI` vs others) and call-to-action sections.
- **Authentication Pages (`/signin`, `/signup`)**:
  - 3D-tilting `GlassCard` forms with live field validation, password visibility toggle, shake animation on error, animated `AnimCheckbox`, Google SSO UI button, and JWT persistence in `localStorage` (`rp_user`, `rp_token`).
- **Protected Research Dashboard (`/dashboard`)**:
  - Route-guarded via `ProtectedRoute` and `AuthContext`.
  - Research query bar with live SSE progress indicators across all 5 agents and a scrollable **Live Agent Feed**.
  - Dynamic analytics cards (`Briefs Generated`, `Papers Analyzed`, `Hypotheses`, `Avg. Time`) computed from persisted user sessions.
  - Rendered **Research Report** viewer and clickable **Recent Research Briefs** history list.
  - Route-aware backgrounds, ambient floating particles, and Framer Motion shared-layout transitions (`LayoutGroup`, `AnimatePresence`).

---

## 3. Multi-Agent Architecture & Data Flow

```text
                         ┌───────────────────────────┐
                         │    User Research Query    │
                         └─────────────┬─────────────┘
                                       │
                                       ▼
                         ┌───────────────────────────┐
                         │  1. PlannerAgent (8B)     │
                         │  Breaks topic into 3      │
                         │  searchable sub-queries   │
                         └─────────────┬─────────────┘
                                       │
                 ┌─────────────────────┴─────────────────────┐
                 │         Parallel asyncio.gather()         │
                 ▼                                           ▼
  ┌─────────────────────────────┐             ┌─────────────────────────────┐
  │  2. SearchAgent (Tavily)    │────────────▶│  AgentMemory (FAISS /       │
  │  Basic web & paper search   │             │  Keyword+Recency Fallback)  │
  └──────────────┬──────────────┘             └──────────────┬──────────────┘
                 │                                           │
                 ▼                                           │ retrieve_relevant(k=3)
  ┌─────────────────────────────┐                            │
  │  3. AnalysisAgent (70B)     │                            │
  │  Extracts claims, conflicts │                            │
  │  & Recent Papers w/ years   │                            │
  └──────────────┬──────────────┘                            │
                 │                                           │
                 └─────────────────────┬─────────────────────┘
                                       ▼
                         ┌───────────────────────────┐
                         │  4. HypothesisAgent (70B) │
                         │  Falsifiable hypotheses,  │
                         │  IV/DV & test methods     │
                         └─────────────┬─────────────┘
                                       │
                                       ▼
                         ┌───────────────────────────┐
                         │  5. SynthesisAgent (70B)  │
                         │  Executive summary,       │
                         │  Recent Papers & URLs     │
                         └─────────────┬─────────────┘
                                       │
                                       ▼
                         ┌───────────────────────────┐
                         │  SSE Stream + DB Save     │
                         └───────────────────────────┘
```

### Agent Breakdown
| Agent | File | Model Used | Core Responsibility |
| :--- | :--- | :--- | :--- |
| **PlannerAgent** | `backend/agents/logic/planner_agent.py` | `llama-3.1-8b-instant` | Decomposes the topic into 3 distinct search queries, ensuring at least one targets recent research papers with publication years (with safe fallback queries). |
| **SearchAgent** | `backend/agents/logic/search_agent.py` | Tavily Search API | Executes `search_depth="basic"` queries (`max_results=5`) via `TavilyClient` and formats `SOURCE`, `TITLE`, and `CONTENT` blocks. |
| **AnalysisAgent** | `backend/agents/logic/analysis_agent.py` | `llama-3.3-70b-versatile` | Extracts factual insights strictly from retrieved text, notes discrepancies, lists `Recent Papers` with publication years, and cites URLs. |
| **HypothesisAgent** | `backend/agents/logic/hypothesis_agent.py` | `llama-3.3-70b-versatile` | Retrieves top `k=3` context chunks from `AgentMemory` and proposes 2–3 falsifiable hypotheses with independent/dependent variables and verification methods. |
| **SynthesisAgent** | `backend/agents/logic/synthesis_agent.py` | `llama-3.3-70b-versatile` | Merges all sub-analyses and hypotheses into one structured report with an executive summary, deduplicated findings, preserved URL citations, and a `Recent Papers` section. |

---

## 4. Complete Technology Stack

### Backend (`backend/requirements.txt`)
| Category | Technology / Package | Version | Purpose |
| :--- | :--- | :--- | :--- |
| **Web Framework** | `fastapi` | `0.121.0` | Async REST API, dependency injection, OpenAPI docs, and SSE `StreamingResponse` |
| **ASGI Server** | `uvicorn` | `0.38.0` | Local ASGI web server (`127.0.0.1:8000`) |
| **ORM & Database** | `sqlalchemy` | `2.0.47` | Relational models, session pooling, SQLite & PostgreSQL support |
| **Validation** | `pydantic[email]` | `2.12.3` | Request/response schemas and `EmailStr` validation |
| **Authentication** | `python-jose[cryptography]` | `3.5.0` | HS256 JWT token signing & decoding |
| **Password Hashing** | `passlib[bcrypt]`, `bcrypt` | `1.7.4`, `4.0.1` | Secure salted bcrypt password hashing & verification |
| **LLM Inference** | `groq` | `1.0.0` | Access to `llama-3.3-70b-versatile` and `llama-3.1-8b-instant` |
| **Web Search** | `tavily-python` | latest | AI-optimized web & literature retrieval |
| **HTTP & Uploads** | `httpx`, `python-multipart` | `0.28.1`, `0.0.20` | HTTP client support and `UploadFile` / OAuth2 form parsing |
| **Env Management** | `python-dotenv` | `1.2.1` | Loads `.env` configuration locally without overriding cloud env vars |
| **Optional Vector ML** | `faiss-cpu`, `sentence-transformers`, `numpy` | optional | Local 384-dim `all-MiniLM-L6-v2` embeddings + `IndexFlatL2` semantic search (graceful fallback when omitted) |
| **Optional Postgres** | `psycopg2-binary` | optional | Uncomment in `requirements.txt` when connecting to managed PostgreSQL on Vercel |

### Frontend (`frontend/package.json`)
| Category | Technology / Package | Version | Purpose |
| :--- | :--- | :--- | :--- |
| **UI Library** | `react`, `react-dom` | `^19.2.0` | Component architecture, hooks, and DOM rendering |
| **Routing** | `react-router-dom` | `^7.13.1` | Client-side routing (`/`, `/signin`, `/signup`, `/dashboard`) |
| **Animations** | `framer-motion` | `^12.34.3` | Spring physics, 3D tilt cards, route transitions (`AnimatePresence`, `LayoutGroup`) |
| **Build Tool** | `vite`, `@vitejs/plugin-react` | `^7.3.1`, `^5.1.1` | Fast HMR dev server, backend dev proxy, and production bundling (`dist/`) |
| **Linting & Types** | `eslint`, `@eslint/js`, `eslint-plugin-react-hooks`, `eslint-plugin-react-refresh`, `globals`, `@types/react`, `@types/react-dom` | `^9.39.1` / latest | Code quality checks and React Hooks / Refresh linting |
| **Styling & Fonts** | Custom CSS + Google Fonts | — | Dark cybernetic glassmorphism theme with `Syne` and `DM Mono` typography |

### Infrastructure & Deployment
- **Vercel Services (`vercel.json`)**: Unified monorepo deployment routing API paths to FastAPI (`backend/main:app`) and all UI paths to Vite (`frontend/`).
- **Standalone Vercel Configs**: `backend/vercel.json` (60s serverless function `maxDuration`) and `frontend/vercel.json` (SPA fallback rewrite to `/index.html`).

---

## 5. Complete Project Folder Structure

```text
ResearchPilot AI/
├── .gitignore                        # Ignores .env files, venv, node_modules, dist, test.db, uploads, .vercel
├── README.md                         # Complete project documentation
├── vercel.json                       # Monorepo Vercel Services config (routes backend & frontend)
│
├── backend/                          # Python FastAPI Backend & Multi-Agent Engine
│   ├── .env                          # Local secrets & API keys (gitignored)
│   ├── .env.example                  # Template of all backend environment variables
│   ├── main.py                       # FastAPI app, CORS, JWT query helper, SSE /research, sessions, upload & chat APIs
│   ├── requirements.txt              # Pinned Python dependencies
│   ├── test.db                       # Local SQLite database (gitignored)
│   ├── vercel.json                   # Standalone backend Vercel config (maxDuration: 60s)
│   ├── uploads/                      # Local file upload storage directory (gitignored)
│   │
│   ├── agents/                       # 5-Agent Autonomous Research Core
│   │   ├── __init__.py               # Package marker
│   │   ├── pipeline.py               # Standalone CLI runner exporting Final_Research_Report.md
│   │   ├── core/
│   │   │   ├── __init__.py           # Package marker
│   │   │   ├── llm_client.py         # Shared singleton GroqClient (sync & async generation)
│   │   │   ├── memory.py             # AgentMemory (FAISS + MiniLM with keyword/recency fallback)
│   │   │   ├── orchestrator.py       # ResearchOrchestrator coordinating parallel async agent execution
│   │   │   └── vector_store.py       # Standalone FAISS VectorStore utility
│   │   └── logic/
│   │       ├── __init__.py           # Package marker
│   │       ├── planner_agent.py      # Query decomposition into 3 sub-queries
│   │       ├── search_agent.py       # Tavily API search wrapper (sync & async)
│   │       ├── analysis_agent.py     # Claim extraction, conflict noting & paper parsing
│   │       ├── hypothesis_agent.py   # Falsifiable hypothesis & verification method ideation
│   │       └── synthesis_agent.py    # Final report compilation with citations & Recent Papers
│   │
│   └── app/                          # Web API Persistence, Auth & Routing Layer
│       ├── __init__.py               # Package marker
│       ├── database.py               # SQLAlchemy engine, SessionLocal, Base & Vercel /tmp DB resolver
│       ├── models.py                 # ORM tables: User, ResearchPaper, ResearchSession, session_papers
│       ├── routers/
│       │   ├── __init__.py           # Package marker
│       │   └── auth.py               # /auth/register, /auth/login, /auth/me endpoints
│       └── services/
│           ├── __init__.py           # Package marker
│           └── auth_service.py       # Bcrypt hashing, JWT creation & get_current_user dependency
│
└── frontend/                         # React 19 + Vite Single-Page Application
    ├── .env.example                  # Frontend VITE_API_URL template for standalone deployment
    ├── eslint.config.js              # Flat ESLint configuration for React 19
    ├── index.html                    # HTML entry point ("ResearchPilot AI")
    ├── package.json                  # NPM scripts and dependencies
    ├── package-lock.json             # Locked NPM dependency tree
    ├── vercel.json                   # SPA rewrite rule (/(.*) -> /index.html)
    ├── vite.config.js                # Vite build config + dev server proxy (/auth, /research, /api)
    ├── public/
    │   └── vite.svg                  # Public SVG icon
    └── src/
        ├── App.css                   # Template CSS file
        ├── App.jsx                   # Full application: GlobalStyles, AuthContext, LandingPage, SignInPage, SignUpPage, DashboardPage & routes
        ├── index.css                 # Base Vite stylesheet
        ├── main.jsx                  # ReactDOM createRoot entrypoint
        └── assets/
            └── react.svg             # React SVG asset
```

---

## 6. Database Schema (`backend/app/models.py`)

- **`users` (`User`)**:
  - `id` (Integer, PK), `email` (String, unique, indexed), `hashed_password` (String)
  - Relationship: `sessions` → `ResearchSession`
- **`research_sessions` (`ResearchSession`)**:
  - `id` (Integer, PK), `topic` (String), `query` (String, nullable), `status` (String: `pending` / `processing` / `completed` / `failed`), `ai_analysis` (Text, nullable), `papers_count` (Integer), `time_taken` (String), `created_at` (DateTime), `user_id` (FK → `users.id`)
  - Relationships: `owner` → `User`, `papers` → `ResearchPaper` (many-to-many)
- **`papers` (`ResearchPaper`)**:
  - `id` (Integer, PK), `arxiv_id` (String, unique, nullable), `title` (String), `summary` (Text), `url` (String), `authors` (String), `published_date` (String, nullable)
- **`session_papers` (Association Table)**:
  - Composite PK (`session_id` → `research_sessions.id`, `paper_id` → `papers.id`)

---

## 7. API Endpoints Reference

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/` and `/api/v1/health` | Public | Returns service online status and Swagger `/docs` link. |
| `POST` | `/auth/register` | Public | Accepts `{ email, password }`, creates user, returns `{ access_token, token_type }`. |
| `POST` | `/auth/login` | Public | Accepts `OAuth2PasswordRequestForm` (`username`=email, `password`), returns JWT bearer token. |
| `GET` | `/auth/me` | Bearer JWT | Returns `{ id, email }` for the authenticated user. |
| `GET` | `/research?topic=...&token=...` | Optional Query JWT | Streams SSE events (`{ agent, status, msg }`, `{ type: "complete", content }`, or `{ type: "error", msg }`). Saves completed session to DB when `token` is provided. |
| `GET` | `/api/v1/sessions` | Bearer JWT | Returns all research sessions for the current user ordered newest-first. |
| `DELETE` | `/api/v1/sessions/{session_id}` | Bearer JWT | Deletes a specific research session owned by the current user. |
| `POST` | `/api/v1/chat` | Bearer JWT | Accepts `{ message }` and returns `{ response }` from Pilot Assistant (`GroqClient`). |
| `POST` | `/api/v1/upload` | Bearer JWT | Multipart file upload (`file`) saved to `UPLOAD_DIR`. |

---

## 8. Environment Variables

### Backend (`backend/.env`)
| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `GROQ_API_KEY` | Yes | — | Groq API key for LLM inference |
| `TAVILY_API_KEY` | Yes | — | Tavily API key for web & literature search |
| `SECRET_KEY` | Yes | `hc-super-secret-key-2026` | Secret key for signing HS256 JWT tokens |
| `DATABASE_URL` | No | `sqlite:///./backend/test.db` (`/tmp/test.db` on Vercel) | SQLite or PostgreSQL connection string |
| `GROQ_MODEL` | No | `llama-3.3-70b-versatile` | Primary model for analysis, hypotheses & synthesis |
| `GROQ_FAST_MODEL` | No | `llama-3.1-8b-instant` | Fast model for query planning |
| `FRONTEND_URL` | No | — | Extra allowed CORS origin for standalone frontend deploy |
| `CORS_ORIGINS` | No | — | Comma-separated additional CORS origins |

### Frontend (`frontend/.env`)
| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `VITE_API_URL` | No | `http://127.0.0.1:8000` (dev) / `""` (prod) | Set only when deploying `frontend/` and `backend/` as separate Vercel projects |

---

## 9. Local Installation & Running

### Prerequisites
- Python `3.10+`
- Node.js `18+` and `npm`
- API keys from [Groq Console](https://console.groq.com) and [Tavily AI](https://tavily.com)

### 1. Start the Backend (`backend/`)
```bash
cd backend
python -m venv venv

# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # Fill in GROQ_API_KEY, TAVILY_API_KEY, SECRET_KEY
python main.py
```
Backend runs at `http://127.0.0.1:8000` (Swagger UI at `http://127.0.0.1:8000/docs`).

### 2. Start the Frontend (`frontend/`)
```bash
cd frontend
npm install
npm run dev
```
Frontend runs at `http://localhost:5173`.

### 3. Optional: Run the CLI Pipeline
```bash
cd backend
python agents/pipeline.py
```

---

## 10. Deploying to Vercel

### Option A: Single-Project Monorepo (Recommended)
1. Import the repository root into Vercel.
2. Root `vercel.json` automatically configures `frontend/` (Vite) and `backend/` (`main:app`) on one domain, routing `/auth/*`, `/research`, `/api/*`, `/docs`, and `/openapi.json` to FastAPI and everything else to React.
3. Add `GROQ_API_KEY`, `TAVILY_API_KEY`, `SECRET_KEY`, and (recommended for persistence) a PostgreSQL `DATABASE_URL` in Vercel Environment Variables.

### Option B: Separate Frontend & Backend Projects
1. **Backend Project**: Import the repo with Root Directory `backend`. Add `GROQ_API_KEY`, `TAVILY_API_KEY`, `SECRET_KEY`, `FRONTEND_URL`, and `DATABASE_URL`.
2. **Frontend Project**: Import the repo with Root Directory `frontend`. Set `VITE_API_URL` to your deployed backend URL (e.g. `https://your-backend.vercel.app`).

> **Production Database Note**: Vercel serverless functions only allow writes inside `/tmp`, which is ephemeral. For persistent accounts and saved research briefs in production, set `DATABASE_URL` to a managed PostgreSQL database (such as Neon or Supabase) and uncomment `psycopg2-binary` in `backend/requirements.txt`.
