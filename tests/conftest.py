"""Isolated SQLite fixtures for MerchantShield backend tests."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy.orm import Session

from backend import database
from backend.database import Base, SessionLocal, init_db


@pytest.fixture
def db_session(tmp_path) -> Generator[Session, None, None]:
    """Return a fresh relational database for every service-level test."""

    database_path = tmp_path / "merchantshield-test.db"
    active_engine = init_db(f"sqlite:///{database_path.as_posix()}")
    Base.metadata.drop_all(bind=active_engine)
    Base.metadata.create_all(bind=active_engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        active_engine.dispose()
        database.engine = None
