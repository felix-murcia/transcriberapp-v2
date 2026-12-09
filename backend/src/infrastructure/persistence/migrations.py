"""One-off data migrations, run explicitly at application startup (never at import time)."""
import json
import logging

import sqlalchemy as sa

logger = logging.getLogger(__name__)


def _ensure_summaries_column(engine) -> None:
    columns = [c["name"] for c in sa.inspect(engine).get_columns("transcriptions")]
    if "summaries" not in columns:
        with engine.begin() as conn:
            conn.execute(sa.text("ALTER TABLE transcriptions ADD COLUMN summaries JSON"))
        logger.info("Columna transcriptions.summaries añadida")


def migrate_legacy_summaries(engine) -> None:
    """Move the legacy `transcriptions.summaries` JSON into `transcription_modes` rows.

    Idempotent and dialect-agnostic: the JSON is parsed in Python and rows that already
    exist are skipped.
    """
    try:
        _ensure_summaries_column(engine)
        with engine.begin() as conn:
            rows = conn.execute(sa.text("SELECT id, summaries FROM transcriptions WHERE summaries IS NOT NULL")).fetchall()
            for tr_id, raw in rows:
                summaries = raw if isinstance(raw, dict) else json.loads(raw or "{}")
                for mode, summary in (summaries or {}).items():
                    conn.execute(
                        sa.text(
                            "INSERT INTO transcription_modes (transcription_id, mode, summary, status, created_at) "
                            "SELECT :tid, :mode, :summary, 'completed', CURRENT_TIMESTAMP "
                            "WHERE NOT EXISTS (SELECT 1 FROM transcription_modes "
                            "WHERE transcription_id = :tid AND mode = :mode)"
                        ),
                        {"tid": tr_id, "mode": mode, "summary": summary},
                    )
    except Exception:
        logger.exception("Falló la migración summaries→transcription_modes")
