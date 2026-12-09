"""Persistence package – single source of truth for the database connection.

The URL comes from ``POSTGRES_URL`` (falling back to ``DATABASE_URL`` and then
to a local SQLite file). Every consumer must obtain its engine and sessions
from here instead of creating its own.
"""

import threading

from backend.src.infrastructure.settings import Settings

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_DATABASE_URL = "sqlite:///./local.db"

_engines: dict[str, Engine] = {}
_lock = threading.Lock()


def get_database_url() -> str:
    return Settings.from_env().database_url


def get_engine() -> Engine:
    """Return the engine for the current URL (one per URL, created lazily)."""
    url = get_database_url()
    with _lock:
        if url not in _engines:
            connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
            _engines[url] = create_engine(url, connect_args=connect_args, echo=False)
        return _engines[url]


def get_session() -> Session:
    """Create a new session bound to the current engine."""
    return sessionmaker(bind=get_engine())()


def init_db() -> None:
    """Create all tables if they do not exist."""
    from backend.src.infrastructure.persistence.models import Base

    Base.metadata.create_all(bind=get_engine())
