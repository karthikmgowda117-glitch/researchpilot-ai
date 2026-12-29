import os
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BACKEND_DIR, ".env"), override=False)


def normalize_database_url(raw_url: str) -> str:
    """Validate and normalize a PostgreSQL URL to use the psycopg (v3) driver."""
    url = (raw_url or "").strip()
    if not url:
        raise RuntimeError(
            "DATABASE_URL environment variable is required and cannot be empty. "
            "Configure a PostgreSQL connection string (e.g. Supabase Session Pooler on port 5432)."
        )
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql+psycopg2://"):
        return url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    if not url.startswith("postgresql+psycopg://"):
        raise RuntimeError(
            "DATABASE_URL must be a PostgreSQL connection string "
            "(e.g. Supabase Session Pooler on port 5432 with ?sslmode=require)."
        )
    return url


def _get_database_url() -> str:
    """Load and normalize DATABASE_URL from the environment."""
    return normalize_database_url(os.getenv("DATABASE_URL", ""))


def _get_connect_args(url: str) -> dict:
    """Return psycopg connection arguments enforcing sslmode=require if absent in URL."""
    if not url.startswith("postgresql"):
        return {}
    query_keys = {k.lower() for k in parse_qs(urlparse(url).query)}
    if "sslmode" not in query_keys:
        return {"sslmode": "require"}
    return {}


def build_engine(url: str, **overrides):
    """Create a SQLAlchemy engine with pool_pre_ping, small pool, and SSL enforcement."""
    normalized = normalize_database_url(url)
    kwargs = {
        "pool_pre_ping": True,
        "connect_args": _get_connect_args(normalized),
    }
    if normalized.startswith("postgresql") and "poolclass" not in overrides:
        kwargs.update({"pool_size": 5, "max_overflow": 2})
    kwargs.update(overrides)
    return create_engine(normalized, **kwargs)


SQLALCHEMY_DATABASE_URL = _get_database_url()
engine = build_engine(SQLALCHEMY_DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI dependency yielding a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
