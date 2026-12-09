"""A single database configuration for the whole backend (A2)."""
import pytest

from backend.src.infrastructure import persistence


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("POSTGRES_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)


def test_postgres_url_has_priority(monkeypatch):
    monkeypatch.setenv("POSTGRES_URL", "sqlite:///a.db")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///b.db")
    assert persistence.get_database_url() == "sqlite:///a.db"


def test_database_url_is_used_as_fallback(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///b.db")
    assert persistence.get_database_url() == "sqlite:///b.db"


def test_defaults_to_local_sqlite():
    assert persistence.get_database_url() == "sqlite:///./local.db"


def test_session_uses_configured_url(monkeypatch, tmp_path):
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/one.db")
    session = persistence.get_session()
    try:
        assert str(session.get_bind().url) == f"sqlite:///{tmp_path}/one.db"
    finally:
        session.close()


def test_engine_follows_url_changes(monkeypatch, tmp_path):
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/one.db")
    first = persistence.get_engine()
    assert persistence.get_engine() is first
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/two.db")
    assert persistence.get_engine() is not first


def test_init_db_creates_tables(monkeypatch, tmp_path):
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/init.db")
    persistence.init_db()
    from sqlalchemy import inspect
    assert "transcriptions" in inspect(persistence.get_engine()).get_table_names()
