"""Legacy `summaries` migration must be portable, idempotent and not import-time (M8)."""
import json

import sqlalchemy as sa

from backend.src.infrastructure.persistence.migrations import migrate_legacy_summaries


def legacy_engine():
    engine = sa.create_engine("sqlite://", poolclass=sa.pool.StaticPool)
    with engine.begin() as c:
        c.execute(sa.text("CREATE TABLE transcriptions (id INTEGER PRIMARY KEY, summaries JSON)"))
        c.execute(sa.text(
            "CREATE TABLE transcription_modes (id INTEGER PRIMARY KEY, transcription_id INTEGER, "
            "mode TEXT, summary TEXT, status TEXT, created_at TIMESTAMP, UNIQUE(transcription_id, mode))"
        ))
        c.execute(sa.text("INSERT INTO transcriptions VALUES (1, :s)"), {"s": json.dumps({"resumen": "R", "tecnico": "T"})})
        c.execute(sa.text("INSERT INTO transcriptions VALUES (2, '{}')"))
        c.execute(sa.text("INSERT INTO transcriptions VALUES (3, NULL)"))
    return engine


def modes(engine):
    with engine.connect() as c:
        return sorted(c.execute(sa.text("SELECT transcription_id, mode, summary FROM transcription_modes")).fetchall())


def test_moves_legacy_summaries_into_modes():
    engine = legacy_engine()
    migrate_legacy_summaries(engine)
    assert modes(engine) == [(1, "resumen", "R"), (1, "tecnico", "T")]


def test_is_idempotent():
    engine = legacy_engine()
    migrate_legacy_summaries(engine)
    migrate_legacy_summaries(engine)
    assert len(modes(engine)) == 2


def test_adds_missing_summaries_column():
    engine = sa.create_engine("sqlite://", poolclass=sa.pool.StaticPool)
    with engine.begin() as c:
        c.execute(sa.text("CREATE TABLE transcriptions (id INTEGER PRIMARY KEY)"))
        c.execute(sa.text(
            "CREATE TABLE transcription_modes (id INTEGER PRIMARY KEY, transcription_id INTEGER, "
            "mode TEXT, summary TEXT, status TEXT, created_at TIMESTAMP, UNIQUE(transcription_id, mode))"
        ))
    migrate_legacy_summaries(engine)
    assert "summaries" in [c["name"] for c in sa.inspect(engine).get_columns("transcriptions")]


def test_importing_runner_does_not_migrate(monkeypatch):
    import importlib, sys
    calls = []
    import backend.src.infrastructure.persistence.migrations as m
    monkeypatch.setattr(m, "migrate_legacy_summaries", lambda e: calls.append(e))
    sys.modules.pop("backend.src.runner.web", None)
    importlib.import_module("backend.src.runner.web")
    assert calls == []
