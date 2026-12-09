"""SQL job status repository must not corrupt or fail on real data (A2)."""
import pytest

from backend.src.infrastructure import persistence
from backend.src.infrastructure.job_status import SQLAlchemyJobStatusRepository
from backend.src.infrastructure.persistence.models import Transcription, User


@pytest.fixture
def session(monkeypatch, tmp_path):
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/jobs.db")
    persistence.init_db()
    s = persistence.get_session()
    user = User(email="a@b.c", hashed_password="")
    s.add(user)
    s.flush()
    s.add(Transcription(user_id=user.id, job_id="j1", audio_filename="a.mp3", mode="resumen",
                        status="pending", transcription_text="texto", summary_output="resumen"))
    s.commit()
    yield s
    s.close()


def test_status_only_update_keeps_existing_content(session):
    repo = SQLAlchemyJobStatusRepository(session=session)
    repo.set_status("j1", {"status": "processing", "mode": "resumen"})
    row = session.query(Transcription).filter_by(job_id="j1").one()
    assert row.status == "processing"
    assert row.transcription_text == "texto"
    assert row.summary_output == "resumen"


def test_update_with_results_stores_them(session):
    repo = SQLAlchemyJobStatusRepository(session=session)
    repo.set_status("j1", {"status": "completed", "transcription": "nuevo", "summary": "sum"})
    row = session.query(Transcription).filter_by(job_id="j1").one()
    assert (row.status, row.transcription_text, row.summary_output) == ("completed", "nuevo", "sum")


def test_unknown_job_is_ignored_instead_of_inserting_an_invalid_row(session):
    repo = SQLAlchemyJobStatusRepository(session=session)
    repo.set_status("ghost", {"status": "processing"})
    assert session.query(Transcription).filter_by(job_id="ghost").count() == 0
    assert repo.get_status("ghost") is None
