"""History use cases run against a port, with no web or database involved (C3/A1)."""
import pytest

from backend.src.application.history import TranscriptionHistoryService
from backend.src.domain.entities import ConversationMessage, TranscriptionRecord
from backend.src.domain.exceptions import InvalidRequestError, JobNotFoundError
from backend.src.domain.ports import TranscriptionHistoryPort


class FakeHistory(TranscriptionHistoryPort):
    def __init__(self):
        self.rows = {}      # job_id -> (owner, TranscriptionRecord)
        self.messages = {}  # job_id -> [ConversationMessage]

    def get(self, owner, job_id):
        row = self.rows.get(job_id)
        return row[1] if row and row[0] == owner else None

    def job_id_taken_by_other(self, owner, job_id):
        row = self.rows.get(job_id)
        return bool(row and row[0] != owner)

    def find_by_filename(self, owner, audio_filename):
        for o, rec in self.rows.values():
            if o == owner and rec.audio_filename == audio_filename:
                return rec
        return None

    def create(self, owner, *, job_id, audio_filename, audio_path, mode, email, transcription_text, summary_output):
        self.rows[job_id] = (owner, TranscriptionRecord(
            job_id=job_id, audio_filename=audio_filename, mode=mode, status="completed",
            transcription_text=transcription_text, summary_output=summary_output, summaries={mode: summary_output},
        ))

    def add_result(self, owner, job_id, *, audio_filename, mode, summary, transcription_text):
        rec = self.rows[job_id][1]
        rec.audio_filename = audio_filename
        rec.status = "completed"
        if transcription_text:
            rec.transcription_text = transcription_text
        rec.summaries[mode] = summary

    def list(self, owner, limit):
        return [r for o, r in self.rows.values() if o == owner][:limit]

    def rename(self, owner, job_id, new_name):
        rec = self.get(owner, job_id)
        if rec:
            rec.audio_filename = new_name
        return rec is not None

    def delete(self, owner, job_id):
        if not self.get(owner, job_id):
            return False
        del self.rows[job_id]
        return True

    def add_message(self, owner, job_id, role, content):
        if not self.get(owner, job_id):
            return False
        self.messages.setdefault(job_id, []).append(ConversationMessage(role=role, content=content))
        return True

    def start_job(self, owner, *, job_id, audio_filename, mode, email):
        self.rows[job_id] = (owner, TranscriptionRecord(job_id=job_id, audio_filename=audio_filename, mode=mode, status="pending"))

    def finish_job(self, job_id, *, transcription_text, summary_output):
        self.rows[job_id][1].status = "completed"

    def restart_job(self, job_id):
        self.rows[job_id][1].status = "processing"

    def fail_job(self, job_id, error_message, transcription_text=None):
        self.rows[job_id][1].status = "failed"

    def fail_unfinished_jobs(self, error_message):
        return 0

    def list_messages(self, owner, job_id):
        return None if not self.get(owner, job_id) else list(self.messages.get(job_id, []))


@pytest.fixture
def svc():
    return TranscriptionHistoryService(FakeHistory())


def save(svc, owner="ana", **kw):
    data = dict(job_id=None, audio_filename="reunion.mp3", mode="resumen", transcription_text="texto",
                summary_output="R", email=None, audio_path=None)
    data.update(kw)
    return svc.save(owner, **data)


def test_save_creates_a_completed_record_and_returns_its_id(svc):
    job_id = save(svc)
    rec = svc.get("ana", job_id)
    assert rec.status == "completed" and rec.summaries == {"resumen": "R"}


def test_save_same_filename_groups_modes_in_one_record(svc):
    first = save(svc)
    second = save(svc, mode="tecnico", summary_output="T", transcription_text="")
    assert first == second
    assert svc.get("ana", first).summaries == {"resumen": "R", "tecnico": "T"}
    assert svc.get("ana", first).transcription_text == "texto"


def test_save_with_someone_elses_job_id_is_not_found(svc):
    job_id = save(svc, owner="ana")
    with pytest.raises(JobNotFoundError):
        save(svc, owner="bob", job_id=job_id)


def test_users_only_see_their_own_records(svc):
    job_id = save(svc, owner="ana")
    assert svc.list("bob") == []
    with pytest.raises(JobNotFoundError):
        svc.get("bob", job_id)


def test_rename_rejects_blank_and_unknown(svc):
    job_id = save(svc)
    with pytest.raises(InvalidRequestError):
        svc.rename("ana", job_id, "   ")
    with pytest.raises(JobNotFoundError):
        svc.rename("bob", job_id, "x")
    svc.rename("ana", job_id, " nuevo ")
    assert svc.get("ana", job_id).audio_filename == "nuevo"


def test_delete_only_own_record(svc):
    job_id = save(svc)
    with pytest.raises(JobNotFoundError):
        svc.delete("bob", job_id)
    svc.delete("ana", job_id)
    with pytest.raises(JobNotFoundError):
        svc.get("ana", job_id)


def test_conversation_roundtrip_and_ownership(svc):
    job_id = save(svc)
    svc.add_message("ana", job_id, "user", "hola")
    assert [(m.role, m.content) for m in svc.conversation("ana", job_id)] == [("user", "hola")]
    with pytest.raises(JobNotFoundError):
        svc.add_message("bob", job_id, "user", "x")
    with pytest.raises(JobNotFoundError):
        svc.conversation("bob", job_id)
