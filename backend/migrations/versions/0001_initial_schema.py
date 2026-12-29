"""Initial PostgreSQL schema with RLS, cascades, indexes, and report immutability trigger.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-29 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_TABLES = [
    "users",
    "research_sessions",
    "research_queries",
    "sources",
    "findings",
    "finding_sources",
    "hypotheses",
    "hypothesis_evidence",
    "reports",
    "report_versions",
    "progress_events",
    "uploads",
]


def upgrade() -> None:
    # 1. users
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("hashed_password", sa.String(), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # 2. research_sessions
    op.create_table(
        "research_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("topic", sa.String(), nullable=False),
        sa.Column("query", sa.String(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="queued"),
        sa.Column("current_agent", sa.String(length=64), nullable=True),
        sa.Column("plan", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("ai_analysis", sa.Text(), nullable=True),
        sa.Column("papers_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("time_taken", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_research_sessions_status",
        ),
    )
    op.create_index("ix_research_sessions_user_id", "research_sessions", ["user_id"])
    op.create_index(
        "ix_research_sessions_user_created",
        "research_sessions",
        ["user_id", sa.text("created_at DESC")],
    )

    # 3. research_queries
    op.create_table(
        "research_queries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("research_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
    )
    op.create_index("ix_research_queries_session_id", "research_queries", ["session_id"])

    # 4. sources
    op.create_table(
        "sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("research_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_key", sa.String(length=255), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("authors", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("published_date", sa.String(length=64), nullable=True),
        sa.Column("snippet", sa.Text(), nullable=True),
        sa.Column(
            "retrieved_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("type IN ('web', 'arxiv', 'upload')", name="ck_sources_type"),
        sa.UniqueConstraint("session_id", "source_key", name="uq_sources_session_source_key"),
        sa.UniqueConstraint("session_id", "url", name="uq_sources_session_url"),
    )
    op.create_index("ix_sources_session_id", "sources", ["session_id"])

    # 5. findings
    op.create_table(
        "findings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("research_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint(
            "kind IN ('claim', 'finding', 'contradiction', 'gap')",
            name="ck_findings_kind",
        ),
    )
    op.create_index("ix_findings_session_id", "findings", ["session_id"])

    # 6. finding_sources
    op.create_table(
        "finding_sources",
        sa.Column(
            "finding_id",
            sa.Integer(),
            sa.ForeignKey("findings.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "source_id",
            sa.Integer(),
            sa.ForeignKey("sources.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index("ix_finding_sources_finding_id", "finding_sources", ["finding_id"])
    op.create_index("ix_finding_sources_source_id", "finding_sources", ["source_id"])

    # 7. hypotheses
    op.create_table(
        "hypotheses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("research_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("independent_variable", sa.Text(), nullable=True),
        sa.Column("dependent_variable", sa.Text(), nullable=True),
        sa.Column("verification_method", sa.Text(), nullable=True),
    )
    op.create_index("ix_hypotheses_session_id", "hypotheses", ["session_id"])

    # 8. hypothesis_evidence
    op.create_table(
        "hypothesis_evidence",
        sa.Column(
            "hypothesis_id",
            sa.Integer(),
            sa.ForeignKey("hypotheses.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "finding_id",
            sa.Integer(),
            sa.ForeignKey("findings.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
    )
    op.create_index(
        "ix_hypothesis_evidence_hypothesis_id", "hypothesis_evidence", ["hypothesis_id"]
    )
    op.create_index(
        "ix_hypothesis_evidence_finding_id", "hypothesis_evidence", ["finding_id"]
    )

    # 9. reports
    op.create_table(
        "reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("research_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("original_markdown", sa.Text(), nullable=False),
        sa.Column("original_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("draft_doc", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_reports_session_id", "reports", ["session_id"], unique=True)

    # 10. report_versions
    op.create_table(
        "report_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "report_id",
            sa.Integer(),
            sa.ForeignKey("reports.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("doc", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "trigger IN ('manual', 'auto', 'pre_restore')",
            name="ck_report_versions_trigger",
        ),
        sa.UniqueConstraint("report_id", "version_no", name="uq_report_versions_report_version_no"),
    )
    op.create_index("ix_report_versions_report_id", "report_versions", ["report_id"])

    # 11. progress_events
    op.create_table(
        "progress_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("research_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("agent", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("session_id", "seq", name="uq_progress_events_session_seq"),
    )
    op.create_index("ix_progress_events_session_id", "progress_events", ["session_id"])

    # 12. uploads
    op.create_table(
        "uploads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("research_sessions.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("filename", sa.String(length=512), nullable=False),
        sa.Column("mime_type", sa.String(length=255), nullable=True),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_uploads_user_id", "uploads", ["user_id"])
    op.create_index("ix_uploads_session_id", "uploads", ["session_id"])

    # Immutability trigger on reports.original_markdown and reports.original_json
    op.execute(
        """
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
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_reports_immutable_original
        BEFORE UPDATE ON reports
        FOR EACH ROW
        EXECUTE FUNCTION prevent_report_original_mutation();
        """
    )

    # Enable Row Level Security on all application tables and alembic_version
    # with zero anon/authenticated policies (locks out PostgREST direct client access).
    for table_name in APP_TABLES:
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE IF EXISTS alembic_version ENABLE ROW LEVEL SECURITY;")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_reports_immutable_original ON reports;")
    op.execute("DROP FUNCTION IF EXISTS prevent_report_original_mutation();")

    for table_name in reversed(APP_TABLES):
        op.drop_table(table_name)
