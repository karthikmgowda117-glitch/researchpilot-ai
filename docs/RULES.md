# ResearchPilot AI — Engineering & Architecture Rules

All future implementation phases in this repository MUST strictly adhere to the following rules:

1. **Five Agents in Fixed Order (No Sixth Agent)**
   - Preserve the exact five-agent architecture and execution order:
     1. `PlannerAgent`
     2. `SearchAgent`
     3. `AnalysisAgent`
     4. `HypothesisAgent`
     5. `SynthesisAgent`
   - Do **not** introduce a sixth agent or alter this pipeline ordering.

2. **FAISS Retrieval Restricted to Hypothesis Agent**
   - Only `HypothesisAgent` (via `ResearchOrchestrator` context retrieval for `HypothesisAgent`) may query/retrieve from FAISS (`AgentMemory`). No other agent may retrieve from FAISS.

3. **Core Stack Preservation**
   - Keep **FastAPI**, **React**, **Vite**, **Groq**, **Tavily**, **arXiv** integration, and the **current JWT authentication** (`OAuth2PasswordBearer` / HS256 JWT + `passlib[bcrypt]`).

4. **Minimal, Scoped Changes Only**
   - No full rewrites.
   - No unrelated file changes, cosmetic refactors, or unsolicited edits outside the active phase scope.

5. **Zero Mock Data, Fake Citations, or Dead Buttons**
   - Remove and avoid all hardcoded/mock data (e.g., `random.randint` paper counts, static `RECENT_BRIEFS`, `DASH_STATS`, or hardcoded `briefs * 3` multipliers).
   - Never fabricate citations, paper metadata, or results.
   - Every interactive button, link, tab, and control in the UI must either trigger real, working behavior or be removed—no dead buttons.

6. **Secrets Only in Backend Environment Variables**
   - All API keys, database credentials, and JWT signing secrets must be read exclusively from backend environment variables (`os.getenv(...)`).
   - Never hardcode fallback secrets in source code or expose secrets to `frontend/` (`VITE_*` variables or client bundles).

7. **Report Persistence Beyond Browser Storage**
   - Report drafts and generated research outputs must **never** be stored only in browser storage (`localStorage` / `sessionStorage`). Always persist reports and drafts on the backend database (`ResearchSession` / DB storage).

8. **Phase Discipline & Verification Reporting**
   - Stop immediately after completing the requested phase and wait for user review before starting the next phase.
   - At the end of every phase, explicitly list all changed/created files and report the exact commands and observed results of tests/builds run.
