import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool

# Ensure backend/ is importable regardless of current working directory.
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.database import (  # noqa: E402
    Base,
    _get_connect_args,
    _get_database_url,
    build_engine,
    normalize_database_url,
)
import app.models  # noqa: E402, F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _resolve_url() -> str:
    """Resolve database URL from Alembic programmatic attributes, config, or env."""
    attr_url = (config.attributes.get("sqlalchemy.url") or "").strip()
    if attr_url:
        return normalize_database_url(attr_url)
    opt_url = (config.get_main_option("sqlalchemy.url") or "").strip()
    if opt_url:
        return normalize_database_url(opt_url)
    return _get_database_url()


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = _resolve_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    url = _resolve_url()
    connectable = build_engine(
        url,
        connect_args=_get_connect_args(url),
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
