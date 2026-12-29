# ResearchPilot AI — Production Deployment Guide

This guide covers deploying **ResearchPilot AI** using **Supabase** (PostgreSQL + Private Object Storage), **Alembic** schema migrations, and **Vercel** (or a single-worker ASGI container).

---

## 1. Prerequisites

- **Supabase** project (PostgreSQL 15/16 + Storage)
- **Vercel** account (or Docker/VM host with Python 3.12 and Node.js 20)
- **Groq** API key (`GROQ_API_KEY`)
- **Tavily** API key (`TAVILY_API_KEY`)
- Strong random JWT secret (`SECRET_KEY`, e.g., `openssl rand -hex 32`)
- Local tooling (optional for manual migration/backup): `python >= 3.12`, `psql` / `pg_dump` / `pg_restore`, `supabase` CLI

---

## 2. Supabase PostgreSQL Setup

### 2.1 Choose the Session Pooler Connection String (IPv4, Port 5432)

In **Supabase Dashboard → Project Settings → Database → Connection string**:
1. Select **Method: Session pooler** (port **5432**), NOT Direct connection and NOT Transaction pooler (port 6543).
   - **Why Session Pooler (port 5432)?** Serverless platforms (including Vercel) and many CI runners use IPv4 egress, while Supabase's direct connection host is IPv6-only by default. Port `5432` Session Pooler provides IPv4 connectivity **and** supports DDL + SQLAlchemy/Alembic prepared statements.
2. Append `?sslmode=require` to the URI:
   ```text
   postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require
   ```
   > Note: `backend/app/database.py` normalizes `postgresql://` / `postgres://` to `postgresql+psycopg://` and automatically enforces `sslmode=require` if absent.

### 2.2 Row Level Security (RLS)

The initial Alembic migration (`backend/migrations/versions/0001_initial_schema.py`) automatically runs:
```sql
ALTER TABLE <table_name> ENABLE ROW LEVEL SECURITY;
```
on all 12 application tables (`users`, `research_sessions`, `research_queries`, `sources`, `findings`, `finding_sources`, `hypotheses`, `hypothesis_evidence`, `reports`, `report_versions`, `progress_events`, `uploads`) as well as `alembic_version`, with **zero** `anon` or `authenticated` PostgREST policies.

This locks out direct browser/PostgREST access to your database while allowing FastAPI (connecting via `DATABASE_URL` as the database owner role) to enforce per-user ownership in Python (`api/deps_ownership.py`, `services/storage.py`).

It also installs the `trg_reports_immutable_original` PostgreSQL trigger so `reports.original_markdown` and `reports.original_json` cannot be mutated after creation.

---

## 3. Running Database Migrations

ResearchPilot AI uses **Alembic** (`backend/alembic.ini`, `backend/migrations/`) as the authoritative schema source of truth.

### Option A: Alembic Online Migration (Recommended)

Run directly against your Supabase Session Pooler URL:
```bash
cd backend
pip install -r requirements.txt
export DATABASE_URL="postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require"
alembic upgrade head
```

Verify the current revision:
```bash
alembic current
```

### Option B: Supabase SQL Editor (Alembic Offline SQL Export)

If you prefer reviewing and applying SQL in **Supabase Dashboard → SQL Editor**:
```bash
cd backend
DATABASE_URL="postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require" \
  alembic upgrade head --sql > ../supabase_schema.sql
```
1. Open `supabase_schema.sql` and inspect the DDL, RLS `ALTER TABLE` statements, `trg_reports_immutable_original` trigger, and the `alembic_version` insert.
2. Paste into **Supabase Dashboard → SQL Editor → New Query → Run** (or execute via `psql "$DATABASE_URL" -f supabase_schema.sql`).
3. Because Alembic's `--sql` output inserts the revision ID into `alembic_version`, subsequent `alembic upgrade head` runs stay cleanly synchronized.

### Option C: Supabase CLI & GitHub Integration

If you manage Supabase via CLI or **Supabase GitHub Integration**:
```bash
# Authenticate and link your local workspace to your Supabase project
supabase login
supabase link --project-ref <project-ref>

# Inspect remote schema status or push generated SQL
psql "$DATABASE_URL" -c "\dt public.*"
```
> **Important**: Keep schema changes inside `backend/migrations/versions/` (Alembic). Do not create parallel manual tables via `supabase/migrations/` without generating matching SQLAlchemy models and Alembic revisions; otherwise `alembic upgrade head` and `backend/tests/test_db.py` will drift. For automated GitHub deployments, run `cd backend && alembic upgrade head` as a pre-deploy step using a protected `DATABASE_URL` repository/environment secret.

### 3.1 Migrating Existing Local SQLite Data (`backend/test.db`)

To copy legacy `users` and `research_sessions` from a local SQLite database into PostgreSQL:
```bash
cd backend
python scripts/migrate_sqlite.py --sqlite-path test.db --database-url "$DATABASE_URL"
```
This script is **idempotent** (`ON CONFLICT DO NOTHING`), preserves primary keys and bcrypt password hashes, maps legacy statuses (`processing` → `running`, `pending` → `queued`), resets PostgreSQL serial sequences, and prints source vs. destination row counts.

---

## 4. Private Supabase Storage Setup (`research-uploads`)

Uploaded research files are stored in a **private** Supabase Storage bucket and accessed exclusively through backend-generated short-lived signed URLs (`backend/services/storage.py`).

1. In **Supabase Dashboard → Storage → New bucket**:
   - **Name**: `research-uploads`
   - **Public bucket**: **OFF** (must remain private!)
2. Ensure **no** public or `anon` `SELECT` / `INSERT` policies exist on `storage.objects` for `research-uploads`.
3. Configure **backend-only** environment variables:
   ```env
   SUPABASE_URL=https://<project-ref>.supabase.co
   SUPABASE_SERVICE_ROLE_KEY=<your-service-role-key>
   SUPABASE_STORAGE_BUCKET=research-uploads
   ```
4. **Security Guarantees**:
   - `SUPABASE_SERVICE_ROLE_KEY` is NEVER exposed to `frontend/` (`VITE_*`) or client bundles.
   - Uploads enforce a **10 MB** limit (`413` on overflow), strict MIME + extension allowlists (`application/pdf`, `text/plain`, `text/markdown`, `text/csv`, `application/json`; `415` otherwise), and `os.path.basename` sanitization.
   - `GET /api/v1/uploads/{upload_id}/signed-url` verifies `Upload.user_id == current_user.id` (`404` otherwise) before requesting a **60-second** signed URL (`{"expiresIn": 60}`) from Supabase.
   - If Supabase Storage env vars are missing, `POST /api/v1/upload` and signed URL endpoints fail closed with `503` (never writing sensitive files to a public bucket).

---

## 5. Vercel Deployment

### 5.1 Monorepo Deployment (Recommended)

The root `vercel.json` deploys both `frontend/` (Vite) and `backend/` (`main:app`) under a single domain:
- `/research/new` and `/research/new/(.*)` route to `frontend` **before** `/research/(.*)` routes to `backend`.
- `/auth/(.*)`, `/research`, `/research/(.*)`, `/api/(.*)`, `/docs`, `/openapi.json` route to `backend`.
- All remaining paths fallback to `frontend` SPA (`/(.*)`).

Configure these **Vercel Project Environment Variables** (Production & Preview):

| Variable | Scope | Notes |
| :--- | :--- | :--- |
| `DATABASE_URL` | Backend | Supabase Session Pooler URI (port `5432`, `?sslmode=require`) |
| `SECRET_KEY` | Backend | Strong random 32+ byte secret (no fallback exists) |
| `GROQ_API_KEY` | Backend | Groq inference key |
| `GROQ_MODEL` | Backend | `llama-3.3-70b-versatile` |
| `GROQ_FAST_MODEL` | Backend | `llama-3.1-8b-instant` |
| `TAVILY_API_KEY` | Backend | Tavily search key |
| `ENVIRONMENT` | Backend | `production` (disables localhost CORS origins) |
| `FRONTEND_URL` | Backend | Exact HTTPS origin, e.g. `https://researchpilot.vercel.app` |
| `CORS_ORIGINS` | Backend | Comma-separated explicit origins (no `*` wildcards) |
| `SUPABASE_URL` | Backend | `https://<project-ref>.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | Backend | Backend-only Supabase service role key |
| `SUPABASE_STORAGE_BUCKET` | Backend | `research-uploads` |
| `VITE_API_URL` | Frontend | Leave **unset** for monorepo `vercel.json` deployment |

### 5.2 Post-Deploy Verification

1. Check database-backed health endpoint:
   ```bash
   curl -i https://<your-domain>/api/v1/health
   ```
   Expected: `200 OK` with `{"status":"online","message":"ResearchPilot AI Core is running.","docs":"/docs"}`. (Returns `503` if PostgreSQL `SELECT 1` fails.)
2. Verify `/research/new` loads the React SPA (not FastAPI 404/405).
3. Verify `CORS` rejects disallowed origins and allows `FRONTEND_URL`.

---

## 6. One-Worker In-Process Background Job Limitation

> **CRITICAL OPERATIONAL CONSTRAINT**: ResearchPilot AI executes background research missions in-process (`asyncio.create_task` in `backend/main.py`) and delivers live SSE wakeups via in-memory `asyncio.Event` waiters (`backend/services/events.py`) and in-memory sliding-window rate limits (`backend/services/security.py`).

- **Container / VM deployments**: Run **strictly 1 worker process**:
  ```bash
  uvicorn main:app --host 0.0.0.0 --port 8000 --workers 1
  ```
  Running `--workers > 1` or multiple replicas behind a load balancer causes SSE clients to miss in-memory wakeup signals from another worker and splits per-process rate-limit counters.
- **Serverless (Vercel) deployments**: `backend/vercel.json` sets `maxDuration: 60`. Long research missions exceeding function lifetime or interrupted by a cold restart are automatically reconciled to `status='failed'` (`"Server restarted before completion"`) on next startup by `cleanup_stale_running_sessions`, and users can resume via `POST /research/{id}/retry`.
- **Future scale-out**: To run multiple workers, move `_run_session_mission` to an external task queue (e.g., ARQ / Celery / Cloud Tasks) and replace `services/events.py` in-memory waiters + `services/security.py` rate-limit buckets with Redis.

---

## 7. Backup & Rollback Procedures

### 7.1 Pre-Deployment Database Backup

Always take a compressed logical backup before applying new Alembic migrations in production:
```bash
pg_dump "$DATABASE_URL" \
  --format=custom \
  --no-owner \
  --no-privileges \
  --file="backup_$(date +%Y%m%d_%H%M%S).dump"
```

### 7.2 Schema Rollback (Alembic)

To revert the most recent migration:
```bash
cd backend
alembic downgrade -1
```
Inspect the SQL before executing if needed:
```bash
alembic downgrade -1 --sql
```

### 7.3 Full Database Restore from Snapshot

If a migration or bad deployment corrupts data:
```bash
pg_restore \
  --clean \
  --if-exists \
  --no-owner \
  --no-privileges \
  --dbname="$DATABASE_URL" \
  backup_YYYYMMDD_HHMMSS.dump
```

### 7.4 Application Rollback

- **Vercel**: Promote the previous verified deployment in **Vercel Dashboard → Deployments → Instant Rollback** (or `vercel rollback`).
- **Git / Container**: Redeploy the previous release tag/SHA alongside matching `alembic downgrade` revision if schema changed.
