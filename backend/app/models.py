from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    desc,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)

    sessions = relationship(
        "ResearchSession",
        back_populates="owner",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    uploads = relationship(
        "Upload",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ResearchSession(Base):
    __tablename__ = "research_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_research_sessions_status",
        ),
        Index("ix_research_sessions_user_created", "user_id", desc("created_at")),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    topic = Column(String, nullable=False)
    query = Column(String, nullable=True)
    status = Column(String(20), nullable=False, default="queued", server_default="queued")
    current_agent = Column(String(64), nullable=True)
    plan = Column(JSONB, nullable=True)
    error = Column(Text, nullable=True)
    ai_analysis = Column(Text, nullable=True)
    papers_count = Column(Integer, nullable=False, default=0, server_default="0")
    time_taken = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    owner = relationship("User", back_populates="sessions")
    queries = relationship(
        "ResearchQuery",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    sources = relationship(
        "Source",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    findings = relationship(
        "Finding",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    hypotheses = relationship(
        "Hypothesis",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    report = relationship(
        "Report",
        back_populates="session",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    progress_events = relationship(
        "ProgressEvent",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    uploads = relationship(
        "Upload",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ResearchQuery(Base):
    __tablename__ = "research_queries"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer,
        ForeignKey("research_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position = Column(Integer, nullable=False)
    query = Column(Text, nullable=False)

    session = relationship("ResearchSession", back_populates="queries")


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint(
            "type IN ('web', 'arxiv', 'upload')",
            name="ck_sources_type",
        ),
        UniqueConstraint("session_id", "source_key", name="uq_sources_session_source_key"),
        UniqueConstraint("session_id", "url", name="uq_sources_session_url"),
    )

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer,
        ForeignKey("research_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_key = Column(String(255), nullable=False)
    type = Column(String(20), nullable=False)
    title = Column(Text, nullable=True)
    url = Column(Text, nullable=True)
    authors = Column(JSONB, nullable=True)
    published_date = Column(String(64), nullable=True)
    snippet = Column(Text, nullable=True)
    retrieved_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    session = relationship("ResearchSession", back_populates="sources")
    finding_links = relationship(
        "FindingSource",
        back_populates="source",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('claim', 'finding', 'contradiction', 'gap')",
            name="ck_findings_kind",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer,
        ForeignKey("research_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind = Column(String(32), nullable=False)
    statement = Column(Text, nullable=False)
    position = Column(Integer, nullable=False, default=0, server_default="0")

    session = relationship("ResearchSession", back_populates="findings")
    source_links = relationship(
        "FindingSource",
        back_populates="finding",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    hypothesis_links = relationship(
        "HypothesisEvidence",
        back_populates="finding",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class FindingSource(Base):
    __tablename__ = "finding_sources"

    finding_id = Column(
        Integer,
        ForeignKey("findings.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    source_id = Column(
        Integer,
        ForeignKey("sources.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    finding = relationship("Finding", back_populates="source_links")
    source = relationship("Source", back_populates="finding_links")


class Hypothesis(Base):
    __tablename__ = "hypotheses"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer,
        ForeignKey("research_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    position = Column(Integer, nullable=False, default=0, server_default="0")
    statement = Column(Text, nullable=False)
    independent_variable = Column(Text, nullable=True)
    dependent_variable = Column(Text, nullable=True)
    verification_method = Column(Text, nullable=True)

    session = relationship("ResearchSession", back_populates="hypotheses")
    evidence_links = relationship(
        "HypothesisEvidence",
        back_populates="hypothesis",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class HypothesisEvidence(Base):
    __tablename__ = "hypothesis_evidence"

    hypothesis_id = Column(
        Integer,
        ForeignKey("hypotheses.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    finding_id = Column(
        Integer,
        ForeignKey("findings.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    rank = Column(Integer, nullable=True)
    score = Column(Float, nullable=True)

    hypothesis = relationship("Hypothesis", back_populates="evidence_links")
    finding = relationship("Finding", back_populates="hypothesis_links")


class Report(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer,
        ForeignKey("research_sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    original_markdown = Column(Text, nullable=False)
    original_json = Column(JSONB, nullable=True)
    draft_doc = Column(JSONB, nullable=True)
    revision = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    session = relationship("ResearchSession", back_populates="report")
    versions = relationship(
        "ReportVersion",
        back_populates="report",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ReportVersion(Base):
    __tablename__ = "report_versions"
    __table_args__ = (
        CheckConstraint(
            "trigger IN ('manual', 'auto', 'pre_restore')",
            name="ck_report_versions_trigger",
        ),
        UniqueConstraint("report_id", "version_no", name="uq_report_versions_report_version_no"),
    )

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(
        Integer,
        ForeignKey("reports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_no = Column(Integer, nullable=False)
    doc = Column(JSONB, nullable=False)
    trigger = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    report = relationship("Report", back_populates="versions")


class ProgressEvent(Base):
    __tablename__ = "progress_events"
    __table_args__ = (
        UniqueConstraint("session_id", "seq", name="uq_progress_events_session_seq"),
    )

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer,
        ForeignKey("research_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    seq = Column(Integer, nullable=False)
    agent = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False)
    message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    session = relationship("ResearchSession", back_populates="progress_events")


class Upload(Base):
    __tablename__ = "uploads"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    session_id = Column(
        Integer,
        ForeignKey("research_sessions.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    storage_path = Column(Text, nullable=False)
    filename = Column(String(512), nullable=False)
    mime_type = Column(String(255), nullable=True)
    size = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user = relationship("User", back_populates="uploads")
    session = relationship("ResearchSession", back_populates="uploads")
