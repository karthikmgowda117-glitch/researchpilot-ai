import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _get_database_url() -> str:
    env_url = os.getenv("DATABASE_URL")
    if os.getenv("VERCEL"):
        # Vercel serverless filesystems are read-only outside /tmp.
        if not env_url or env_url.startswith("sqlite:///./"):
            return "sqlite:////tmp/test.db"
    if env_url:
        if env_url.startswith("postgres://"):
            return env_url.replace("postgres://", "postgresql://", 1)
        if env_url.startswith("sqlite:///./"):
            rel_path = env_url.replace("sqlite:///./", "", 1)
            abs_path = os.path.join(BACKEND_DIR, rel_path).replace("\\", "/")
            return f"sqlite:///{abs_path}"
        return env_url
    default_db = os.path.join(BACKEND_DIR, "test.db").replace("\\", "/")
    return f"sqlite:///{default_db}"


SQLALCHEMY_DATABASE_URL = _get_database_url()

connect_args = (
    {"check_same_thread": False}
    if SQLALCHEMY_DATABASE_URL.startswith("sqlite")
    else {}
)

engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
