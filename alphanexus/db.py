"""Database engine, table definitions and migrations.

SQLite by default, so a fresh checkout needs no database server. Set
DATABASE_URL to a PostgreSQL URL to use Postgres instead. Queries are written
once with SQLAlchemy Core and run on both.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

from alembic import command
from alembic.config import Config
from alembic.util import CommandError
from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

metadata = MetaData()

runs = Table(
    "runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", Text, nullable=False),
    Column("ticker", Text, nullable=False),
    Column("strategy", Text, nullable=False),
    Column("start_date", Text, nullable=False),
    Column("end_date", Text, nullable=False),
    Column("interval", Text, nullable=False),
    Column("total_return", Float(53), nullable=False),
    Column("benchmark_return", Float(53), nullable=False),
    Column("sharpe_ratio", Float(53), nullable=False),
    Column("max_drawdown", Float(53), nullable=False),
    Column("trade_count", Integer, nullable=False),
    # Ids are never reused, so a link to a trimmed run cannot show another one.
    sqlite_autoincrement=True,
)

experiments = Table(
    "experiments",
    metadata,
    Column("run_id", Integer, ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
    Column("snapshot_json", Text, nullable=False),
    Column("size_bytes", Integer, nullable=False),
)

jobs = Table(
    "jobs",
    metadata,
    Column("id", String(32), primary_key=True),
    Column("status", String(16), nullable=False, index=True),
    Column("request_json", Text, nullable=False),
    Column("result_json", Text),
    Column("error", Text),
    Column("attempts", Integer, nullable=False),
    Column("created_at", Float(53), nullable=False),  # Unix seconds
    Column("started_at", Float(53)),
    Column("finished_at", Float(53)),
)


class SchemaError(SQLAlchemyError):
    """The database is at a revision this version of the code does not know."""


def database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if not url:
        return f"sqlite:///{os.getenv('DATABASE_PATH', 'alphanexus.db')}"
    # Hosts hand out postgres:// URLs; SQLAlchemy needs the driver named.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


@lru_cache(maxsize=8)
def _engine(url: str) -> Engine:
    if not url.startswith("sqlite"):
        return create_engine(url, pool_pre_ping=True)
    # A local file needs no pool, and closing each connection releases the file.
    engine = create_engine(url, poolclass=NullPool)

    @event.listens_for(engine, "connect")
    def enforce_foreign_keys(connection, _record) -> None:
        connection.execute("PRAGMA foreign_keys = ON")

    return engine


_migrated: set[str] = set()
_migration_lock = Lock()


def engine() -> Engine:
    """The engine for the configured database, migrated to the latest schema."""
    url = database_url()
    current = _engine(url)
    with _migration_lock:
        stale = url.startswith("sqlite") and not os.path.exists(current.url.database)
        if url not in _migrated or stale:
            config = Config()
            config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
            try:
                with current.begin() as connection:
                    config.attributes["connection"] = connection
                    command.upgrade(config, "head")
            except CommandError as exc:
                raise SchemaError(f"cannot migrate the database: {exc}") from exc
            _migrated.add(url)
    return current


def forget_migrations() -> None:
    """Check the schema again on next use. For tests."""
    _migrated.clear()
