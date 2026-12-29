-- Generated from backend/migrations/versions/0001_initial_schema.py
-- Authoritative ResearchPilot AI PostgreSQL schema for Supabase GitHub Integration

CREATE TABLE IF NOT EXISTS alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

CREATE TABLE IF NOT EXISTS users (
    id SERIAL NOT NULL,
    email VARCHAR NOT NULL,
    hashed_password VARCHAR NOT NULL,
    PRIMARY KEY (id)
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email);

CREATE TABLE IF NOT EXISTS research_sessions (
    id SERIAL NOT NULL,
    user_id INTEGER NOT NULL,
    topic VARCHAR NOT NULL,
    query VARCHAR,
    status VARCHAR(20) DEFAULT 'queued' NOT NULL,
    current_agent VARCHAR(64),
    plan JSONB,
    error TEXT,
    ai_analysis TEXT,
    papers_count INTEGER DEFAULT '0' NOT NULL,
    time_taken VARCHAR,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_research_sessions_status CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_research_sessions_user_id ON research_sessions (user_id);
CREATE INDEX IF NOT EXISTS ix_research_sessions_user_created ON research_sessions (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS research_queries (
    id SERIAL NOT NULL,
    session_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    query TEXT NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(session_id) REFERENCES research_sessions (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_research_queries_session_id ON research_queries (session_id);

CREATE TABLE IF NOT EXISTS sources (
    id SERIAL NOT NULL,
    session_id INTEGER NOT NULL,
    source_key VARCHAR(255) NOT NULL,
    type VARCHAR(20) NOT NULL,
    title TEXT,
    url TEXT,
    authors JSONB,
    published_date VARCHAR(64),
    snippet TEXT,
    retrieved_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_sources_type CHECK (type IN ('web', 'arxiv', 'upload')),
    CONSTRAINT uq_sources_session_source_key UNIQUE (session_id, source_key),
    CONSTRAINT uq_sources_session_url UNIQUE (session_id, url),
    FOREIGN KEY(session_id) REFERENCES research_sessions (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_sources_session_id ON sources (session_id);

CREATE TABLE IF NOT EXISTS findings (
    id SERIAL NOT NULL,
    session_id INTEGER NOT NULL,
    kind VARCHAR(32) NOT NULL,
    statement TEXT NOT NULL,
    position INTEGER DEFAULT '0' NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_findings_kind CHECK (kind IN ('claim', 'finding', 'contradiction', 'gap')),
    FOREIGN KEY(session_id) REFERENCES research_sessions (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_findings_session_id ON findings (session_id);

CREATE TABLE IF NOT EXISTS finding_sources (
    finding_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    PRIMARY KEY (finding_id, source_id),
    FOREIGN KEY(finding_id) REFERENCES findings (id) ON DELETE CASCADE,
    FOREIGN KEY(source_id) REFERENCES sources (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_finding_sources_finding_id ON finding_sources (finding_id);
CREATE INDEX IF NOT EXISTS ix_finding_sources_source_id ON finding_sources (source_id);

CREATE TABLE IF NOT EXISTS hypotheses (
    id SERIAL NOT NULL,
    session_id INTEGER NOT NULL,
    position INTEGER DEFAULT '0' NOT NULL,
    statement TEXT NOT NULL,
    independent_variable TEXT,
    dependent_variable TEXT,
    verification_method TEXT,
    PRIMARY KEY (id),
    FOREIGN KEY(session_id) REFERENCES research_sessions (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_hypotheses_session_id ON hypotheses (session_id);

CREATE TABLE IF NOT EXISTS hypothesis_evidence (
    hypothesis_id INTEGER NOT NULL,
    finding_id INTEGER NOT NULL,
    rank INTEGER,
    score FLOAT,
    PRIMARY KEY (hypothesis_id, finding_id),
    FOREIGN KEY(hypothesis_id) REFERENCES hypotheses (id) ON DELETE CASCADE,
    FOREIGN KEY(finding_id) REFERENCES findings (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_hypothesis_evidence_hypothesis_id ON hypothesis_evidence (hypothesis_id);
CREATE INDEX IF NOT EXISTS ix_hypothesis_evidence_finding_id ON hypothesis_evidence (finding_id);

CREATE TABLE IF NOT EXISTS reports (
    id SERIAL NOT NULL,
    session_id INTEGER NOT NULL,
    original_markdown TEXT NOT NULL,
    original_json JSONB,
    draft_doc JSONB,
    revision INTEGER DEFAULT '0' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(session_id) REFERENCES research_sessions (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_reports_session_id ON reports (session_id);

CREATE TABLE IF NOT EXISTS report_versions (
    id SERIAL NOT NULL,
    report_id INTEGER NOT NULL,
    version_no INTEGER NOT NULL,
    doc JSONB NOT NULL,
    trigger VARCHAR(20) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_report_versions_trigger CHECK (trigger IN ('manual', 'auto', 'pre_restore')),
    CONSTRAINT uq_report_versions_report_version_no UNIQUE (report_id, version_no),
    FOREIGN KEY(report_id) REFERENCES reports (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_report_versions_report_id ON report_versions (report_id);

CREATE TABLE IF NOT EXISTS progress_events (
    id SERIAL NOT NULL,
    session_id INTEGER NOT NULL,
    seq INTEGER NOT NULL,
    agent VARCHAR(64) NOT NULL,
    status VARCHAR(32) NOT NULL,
    message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_progress_events_session_seq UNIQUE (session_id, seq),
    FOREIGN KEY(session_id) REFERENCES research_sessions (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_progress_events_session_id ON progress_events (session_id);

CREATE TABLE IF NOT EXISTS uploads (
    id SERIAL NOT NULL,
    user_id INTEGER NOT NULL,
    session_id INTEGER,
    storage_path TEXT NOT NULL,
    filename VARCHAR(512) NOT NULL,
    mime_type VARCHAR(255),
    size INTEGER DEFAULT '0' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(session_id) REFERENCES research_sessions (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_uploads_user_id ON uploads (user_id);
CREATE INDEX IF NOT EXISTS ix_uploads_session_id ON uploads (session_id);

CREATE OR REPLACE FUNCTION prevent_report_original_mutation()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.original_markdown IS DISTINCT FROM OLD.original_markdown
       OR NEW.original_json IS DISTINCT FROM OLD.original_json THEN
        RAISE EXCEPTION 'reports.original_markdown and reports.original_json are immutable once created';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_reports_immutable_original ON reports;
CREATE TRIGGER trg_reports_immutable_original
BEFORE UPDATE ON reports
FOR EACH ROW
EXECUTE FUNCTION prevent_report_original_mutation();

ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE research_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE research_queries ENABLE ROW LEVEL SECURITY;
ALTER TABLE sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE findings ENABLE ROW LEVEL SECURITY;
ALTER TABLE finding_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE hypotheses ENABLE ROW LEVEL SECURITY;
ALTER TABLE hypothesis_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE report_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE progress_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE uploads ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS alembic_version ENABLE ROW LEVEL SECURITY;

INSERT INTO alembic_version (version_num)
VALUES ('0001_initial_schema')
ON CONFLICT (version_num) DO NOTHING;
