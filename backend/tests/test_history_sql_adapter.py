"""SQLAlchemy adapter honours the TranscriptionHistoryPort contract (C3/A1)."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.src.application.history import TranscriptionHistoryService
from backend.src.domain.exceptions import JobNotFoundError
from backend.src.infrastructure.persistence.history import SQLAlchemyTranscriptionHistory
from backend.src.infrastructure.persistence.models import Base


@pytest.fixture
def svc():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return TranscriptionHistoryService(SQLAlchemyTranscriptionHistory(sessionmaker(bind=engine)))


def save(svc, owner="ana@x.com", **kw):
    data = dict(job_id=None, audio_filename="a.mp3", mode="resumen", transcription_text="texto",
                summary_output="R", email=None, audio_path=None)
    data.update(kw)
    return svc.save(owner, **data)


def test_roundtrip_with_grouped_modes(svc):
    job_id = save(svc)
    assert save(svc, mode="tecnico", summary_output="T", transcription_text="") == job_id
    rec = svc.get("ana@x.com", job_id)
    assert rec.summaries == {"resumen": "R", "tecnico": "T"}
    assert rec.transcription_text == "texto" and rec.status == "completed" and rec.created_at is not None


def test_listing_is_scoped_to_owner_and_newest_first(svc):
    first = save(svc, audio_filename="uno.mp3")
    second = save(svc, audio_filename="dos.mp3")
    save(svc, owner="bob@x.com", audio_filename="bob.mp3")
    assert [r.job_id for r in svc.list("ana@x.com")] == [second, first]


def test_other_users_job_is_invisible_and_cannot_be_overwritten(svc):
    job_id = save(svc)
    with pytest.raises(JobNotFoundError):
        svc.get("bob@x.com", job_id)
    with pytest.raises(JobNotFoundError):
        save(svc, owner="bob@x.com", job_id=job_id)
    with pytest.raises(JobNotFoundError):
        svc.delete("bob@x.com", job_id)
    assert svc.get("ana@x.com", job_id).summaries == {"resumen": "R"}


def test_rename_delete_and_conversation(svc):
    job_id = save(svc)
    svc.rename("ana@x.com", job_id, "nuevo.mp3")
    assert svc.get("ana@x.com", job_id).audio_filename == "nuevo.mp3"
    svc.add_message("ana@x.com", job_id, "user", "hola")
    svc.add_message("ana@x.com", job_id, "assistant", "qué tal")
    assert [(m.role, m.content) for m in svc.conversation("ana@x.com", job_id)] == [("user", "hola"), ("assistant", "qué tal")]
    svc.delete("ana@x.com", job_id)
    with pytest.raises(JobNotFoundError):
        svc.get("ana@x.com", job_id)


def test_legacy_summary_output_is_exposed_when_mode_row_missing(svc):
    job_id = save(svc)
    from backend.src.infrastructure.persistence.models import TranscriptionMode
    adapter = svc.history
    with adapter._session_factory() as s:
        s.query(TranscriptionMode).delete()
        s.commit()
    assert svc.get("ana@x.com", job_id).summaries == {"resumen": "R"}


def test_job_lifecycle_pending_then_completed(svc):
    h = svc.history
    h.start_job("ana@x.com", job_id="j1", audio_filename="a", mode="resumen", email=None)
    assert svc.get("ana@x.com", "j1").status == "pending"
    h.finish_job("j1", transcription_text="T", summary_output="S")
    rec = svc.get("ana@x.com", "j1")
    assert (rec.status, rec.transcription_text, rec.summary_output) == ("completed", "T", "S")


def test_job_failure_keeps_the_error_message(svc):
    h = svc.history
    h.start_job("ana@x.com", job_id="j2", audio_filename="a", mode="resumen", email=None)
    h.fail_job("j2", "boom")
    rec = svc.get("ana@x.com", "j2")
    assert (rec.status, rec.error_message) == ("failed", "boom")


def test_failed_job_can_keep_its_transcription(svc):
    h = svc.history
    h.start_job("ana@x.com", job_id="j3", audio_filename="a", mode="resumen", email=None)
    h.fail_job("j3", "boom", transcription_text="T")
    rec = svc.get("ana@x.com", "j3")
    assert (rec.status, rec.error_message, rec.transcription_text) == ("failed", "boom", "T")


def test_restarting_a_failed_job_clears_the_error_and_keeps_the_transcription(svc):
    h = svc.history
    h.start_job("ana@x.com", job_id="j4", audio_filename="a", mode="resumen", email=None)
    h.fail_job("j4", "boom", transcription_text="T")
    h.restart_job("j4")
    rec = svc.get("ana@x.com", "j4")
    assert (rec.status, rec.error_message, rec.transcription_text) == ("processing", None, "T")


def test_find_returns_none_for_unknown_or_foreign_jobs(svc):
    job_id = save(svc)
    assert svc.find("bob@x.com", job_id) is None
    assert svc.find("ana@x.com", "nope") is None
    assert svc.find("ana@x.com", job_id).job_id == job_id


def test_interrupted_jobs_are_failed_and_finished_ones_untouched(svc):
    h = svc.history
    h.start_job("ana@x.com", job_id="p", audio_filename="a", mode="resumen", email=None)
    h.start_job("ana@x.com", job_id="q", audio_filename="a", mode="resumen", email=None)
    h.restart_job("q")
    h.start_job("ana@x.com", job_id="ok", audio_filename="a", mode="resumen", email=None)
    h.finish_job("ok", transcription_text="T", summary_output="S")
    assert h.fail_unfinished_jobs("reinicio") == 2
    assert [(svc.get("ana@x.com", j).status, svc.get("ana@x.com", j).error_message) for j in ("p", "q", "ok")] == [
        ("failed", "reinicio"), ("failed", "reinicio"), ("completed", None)]


def test_interrupted_job_keeps_its_transcription(svc):
    h = svc.history
    h.start_job("ana@x.com", job_id="t", audio_filename="a", mode="resumen", email=None)
    h.fail_unfinished_jobs("reinicio")
    h.restart_job("t")
    assert svc.get("ana@x.com", "t").status == "processing"


def test_start_job_can_register_an_upload_in_progress(svc):
    h = svc.history
    h.start_job("ana@x.com", job_id="u1", audio_filename="a", mode="resumen", email=None, status="uploading")
    assert h.get("ana@x.com", "u1").status == "uploading"


def test_uploading_jobs_survive_a_restart_unlike_processing_ones(svc):
    h = svc.history
    h.start_job("ana@x.com", job_id="up", audio_filename="a", mode="resumen", email=None, status="uploading")
    h.start_job("ana@x.com", job_id="pr", audio_filename="b", mode="resumen", email=None)
    h.fail_unfinished_jobs("interrumpido")
    assert h.get("ana@x.com", "up").status == "uploading" and h.get("ana@x.com", "pr").status == "failed"
