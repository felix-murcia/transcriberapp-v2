"""All timestamps are naive UTC, from a single source (M9)."""
from datetime import datetime, timedelta, timezone

from backend.src.domain.clock import utc_now
from backend.src.domain.entities import TranscriptionJob


def _utc_naive():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def test_utc_now_is_naive_and_current_utc():
    now = utc_now()
    assert now.tzinfo is None
    assert abs(now - _utc_naive()) < timedelta(seconds=5)


def test_job_created_at_uses_utc(monkeypatch):
    job = TranscriptionJob(job_id="j", audio_filename="a", audio_path="/a", mode="m", email=None)
    assert abs(job.created_at - _utc_naive()) < timedelta(seconds=5)
