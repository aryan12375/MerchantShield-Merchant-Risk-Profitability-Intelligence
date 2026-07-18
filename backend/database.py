"""SQLAlchemy lifecycle helpers.

PostgreSQL is the intended production database. SQLite remains a fully supported
fallback for local demos and automated tests.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import settings

Base = declarative_base()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False)
engine: Engine | None = None
_database_url: str | None = None


def configure_database(database_url: str | None = None) -> Engine:
    """Bind the process-wide session factory to a database URL."""

    global engine, _database_url
    url = database_url or settings.database_url
    if engine is not None and _database_url == url:
        return engine

    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if url in {"sqlite://", "sqlite:///:memory:"}:
            kwargs["poolclass"] = StaticPool

    engine = create_engine(url, **kwargs)
    _database_url = url
    SessionLocal.configure(bind=engine)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection: Any, _: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def init_db(database_url: str | None = None) -> Engine:
    active_engine = configure_database(database_url)
    # Import registers every ORM table on Base.metadata.
    from . import models  # noqa: F401,WPS433

    Base.metadata.create_all(bind=active_engine)
    return active_engine


def get_db() -> Generator[Session, None, None]:
    if engine is None:
        configure_database()
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def database_name() -> str:
    url = _database_url or settings.database_url
    return "sqlite" if url.startswith("sqlite") else "postgresql"
