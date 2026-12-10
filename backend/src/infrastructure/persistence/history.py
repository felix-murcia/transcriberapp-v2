"""SQLAlchemy adapter for the transcription history port."""
from typing import Callable, List, Optional

from sqlalchemy import update
from sqlalchemy.orm import Session

from backend.src.domain.clock import utc_now
from backend.src.domain.entities import ConversationMessage, TranscriptionRecord
from backend.src.domain.ports import TranscriptionHistoryPort
from backend.src.infrastructure.persistence.models import Transcription
from backend.src.infrastructure.persistence.repositories import (
    ConversationRepository,
    TranscriptionModeRepository,
    TranscriptionRepository,
    UserRepository,
)


class SQLAlchemyTranscriptionHistory(TranscriptionHistoryPort):
    """One short-lived session per operation; ``owner`` is the user's email."""

    def __init__(self, session_factory: Callable[[], Session]):
        self._session_factory = session_factory

    # -- helpers ---------------------------------------------------------

    @staticmethod
    def _user_id(session: Session, owner: str, create: bool = False) -> Optional[int]:
        users = UserRepository(session)
        user = users.get_by_email(owner)
        if user is None and create:
            user = users.create(email=owner, hashed_password="")
            session.commit()
        return user.id if user else None

    @staticmethod
    def _record(session: Session, tr: Transcription) -> TranscriptionRecord:
        summaries = TranscriptionModeRepository(session).summaries_dict(tr.id)
        if tr.mode and tr.summary_output and tr.mode not in summaries:
            summaries[tr.mode] = tr.summary_output
        return TranscriptionRecord(
            job_id=tr.job_id, audio_filename=tr.audio_filename, mode=tr.mode, status=tr.status,
            transcription_text=tr.transcription_text, summary_output=tr.summary_output,
            summaries=summaries, created_at=tr.created_at, error_message=tr.error_message,
        )

    def _owned(self, session: Session, owner: str, job_id: str) -> Optional[Transcription]:
        user_id = self._user_id(session, owner)
        if user_id is None:
            return None
        return TranscriptionRepository(session).get_by_job_id_for_user(job_id, user_id)

    # -- port ------------------------------------------------------------

    def get(self, owner, job_id):
        with self._session_factory() as session:
            tr = self._owned(session, owner, job_id)
            return self._record(session, tr) if tr else None

    def job_id_taken_by_other(self, owner, job_id):
        with self._session_factory() as session:
            tr = TranscriptionRepository(session).get_by_job_id(job_id)
            if tr is None:
                return False
            return tr.user_id != self._user_id(session, owner)

    def find_by_filename(self, owner, audio_filename):
        with self._session_factory() as session:
            user_id = self._user_id(session, owner)
            if user_id is None:
                return None
            tr = TranscriptionRepository(session).get_by_filename_and_user(audio_filename, user_id)
            return self._record(session, tr) if tr else None

    def create(self, owner, *, job_id, audio_filename, audio_path, mode, email, transcription_text, summary_output):
        with self._session_factory() as session:
            user_id = self._user_id(session, owner, create=True)
            repo = TranscriptionRepository(session)
            tr = repo.create(
                user_id=user_id, job_id=job_id, audio_filename=audio_filename,
                audio_path=audio_path, mode=mode, email=email,
            )
            repo.update_status(job_id, "completed", transcription_text=transcription_text, summary_output=summary_output)
            TranscriptionModeRepository(session).add_or_update(tr.id, mode, summary_output)
            session.commit()

    def add_result(self, owner, job_id, *, audio_filename, mode, summary, transcription_text):
        with self._session_factory() as session:
            tr = self._owned(session, owner, job_id)
            if tr is None:
                return
            tr.status = "completed"
            tr.audio_filename = audio_filename
            if transcription_text:
                tr.transcription_text = transcription_text
            TranscriptionModeRepository(session).add_or_update(tr.id, mode, summary)
            session.commit()

    def list(self, owner, limit):
        with self._session_factory() as session:
            user_id = self._user_id(session, owner)
            if user_id is None:
                return []
            items = TranscriptionRepository(session).list_by_user(user_id, limit=limit)
            return [self._record(session, tr) for tr in items]

    def rename(self, owner, job_id, new_name):
        with self._session_factory() as session:
            tr = self._owned(session, owner, job_id)
            if tr is None:
                return False
            tr.audio_filename = new_name
            session.commit()
            return True

    def delete(self, owner, job_id):
        with self._session_factory() as session:
            tr = self._owned(session, owner, job_id)
            if tr is None:
                return False
            session.delete(tr)  # ORM delete so conversations and modes cascade
            session.commit()
            return True

    def add_message(self, owner, job_id, role, content):
        with self._session_factory() as session:
            tr = self._owned(session, owner, job_id)
            if tr is None:
                return False
            ConversationRepository(session).add_message(tr.id, role, content)
            session.commit()
            return True

    def start_job(self, owner, *, job_id, audio_filename, mode, email, status="pending"):
        with self._session_factory() as session:
            TranscriptionRepository(session).create(
                user_id=self._user_id(session, owner, create=True), job_id=job_id,
                audio_filename=audio_filename, audio_path=None, mode=mode, email=email, status=status,
            )
            session.commit()

    def finish_job(self, job_id, *, transcription_text, summary_output):
        with self._session_factory() as session:
            TranscriptionRepository(session).update_status(
                job_id, "completed", transcription_text=transcription_text, summary_output=summary_output,
            )
            session.commit()

    def restart_job(self, job_id):
        with self._session_factory() as session:
            TranscriptionRepository(session).update_status(job_id, "processing", error_message=None)
            session.commit()

    def fail_job(self, job_id, error_message, transcription_text=None):
        extra = {"transcription_text": transcription_text} if transcription_text else {}
        with self._session_factory() as session:
            TranscriptionRepository(session).update_status(job_id, "failed", error_message=error_message, **extra)
            session.commit()

    def fail_unfinished_jobs(self, error_message):
        with self._session_factory() as session:
            result = session.execute(
                update(Transcription)
                .where(Transcription.status.in_(("pending", "processing")))
                .values(status="failed", error_message=error_message, completed_at=utc_now())
            )
            session.commit()
            return result.rowcount

    def list_messages(self, owner, job_id) -> Optional[List[ConversationMessage]]:
        with self._session_factory() as session:
            tr = self._owned(session, owner, job_id)
            if tr is None:
                return None
            messages = ConversationRepository(session).list_by_transcription(tr.id)
            return [ConversationMessage(role=m.role, content=m.content) for m in sorted(messages, key=lambda m: (m.timestamp, m.id))]
