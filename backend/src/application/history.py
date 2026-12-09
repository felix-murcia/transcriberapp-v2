"""Use cases for the stored history of transcriptions and their conversations."""
import logging
from typing import List, Optional
from uuid import uuid4

from backend.src.domain.entities import ConversationMessage, TranscriptionRecord
from backend.src.domain.exceptions import InvalidRequestError, JobNotFoundError
from backend.src.domain.ports import JobFilesPort, TranscriptionHistoryPort

logger = logging.getLogger(__name__)

LIST_LIMIT = 50


class TranscriptionHistoryService:
    def __init__(self, history: TranscriptionHistoryPort, files: Optional[JobFilesPort] = None):
        self.history = history
        self.files = files

    def save(
        self, owner: str, *, job_id: Optional[str], audio_filename: str, mode: str,
        transcription_text: Optional[str], summary_output: str, email: Optional[str], audio_path: Optional[str],
    ) -> str:
        """Store a processing result. Results for the same audio are grouped in one record."""
        if job_id and self.history.job_id_taken_by_other(owner, job_id):
            raise JobNotFoundError(job_id)
        existing = (self.history.get(owner, job_id) if job_id else None) or self.history.find_by_filename(
            owner, audio_filename
        )
        if existing:
            self.history.add_result(
                owner, existing.job_id, audio_filename=audio_filename, mode=mode,
                summary=summary_output, transcription_text=transcription_text,
            )
            return existing.job_id
        new_id = job_id or str(uuid4())
        self.history.create(
            owner, job_id=new_id, audio_filename=audio_filename, audio_path=audio_path, mode=mode,
            email=email, transcription_text=transcription_text, summary_output=summary_output,
        )
        return new_id

    def list(self, owner: str) -> List[TranscriptionRecord]:
        return self.history.list(owner, LIST_LIMIT)

    def get(self, owner: str, job_id: str) -> TranscriptionRecord:
        record = self.history.get(owner, job_id)
        if record is None:
            raise JobNotFoundError(job_id)
        return record

    def find(self, owner: str, job_id: str) -> Optional[TranscriptionRecord]:
        return self.history.get(owner, job_id)

    def recover_interrupted_jobs(self) -> int:
        """Jobs run inside the server process, so a restart leaves them unfinished forever: fail them."""
        return self.history.fail_unfinished_jobs(
            "El servidor se reinició mientras se procesaba este trabajo. Vuelve a enviarlo."
        )

    def rename(self, owner: str, job_id: str, new_name: str) -> None:
        new_name = (new_name or "").strip()
        if not new_name:
            raise InvalidRequestError("audio_filename required")
        if not self.history.rename(owner, job_id, new_name):
            raise JobNotFoundError(job_id)

    def delete(self, owner: str, job_id: str) -> None:
        if not self.history.delete(owner, job_id):
            raise JobNotFoundError(job_id)
        if self.files:
            try:
                self.files.delete_job_files(job_id)
            except Exception:  # the record is already gone: report, but do not fail the request
                logger.exception("No se pudieron borrar los ficheros del trabajo %s", job_id)

    def add_message(self, owner: str, job_id: str, role: str, content: str) -> None:
        if not self.history.add_message(owner, job_id, role, content):
            raise JobNotFoundError(job_id)

    def conversation(self, owner: str, job_id: str) -> List[ConversationMessage]:
        messages = self.history.list_messages(owner, job_id)
        if messages is None:
            raise JobNotFoundError(job_id)
        return messages
