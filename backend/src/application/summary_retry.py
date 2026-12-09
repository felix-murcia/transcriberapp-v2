"""Retry only the summary of a failed job, reusing the stored transcription (no new Groq call)."""
import logging

from backend.src.domain.exceptions import InvalidRequestError, JobNotFoundError

logger = logging.getLogger(__name__)


class SummaryRetryService:
    def __init__(self, history, text_processor):
        """
        history:        TranscriptionHistoryPort
        text_processor: object with ``execute(text, mode, filename, email, job_id, save_files)`` (ProcessTextUseCase)
        """
        self.history = history
        self.text_processor = text_processor

    def start(self, owner: str, job_id: str) -> None:
        """Validate that the job can be retried and mark it as processing again."""
        record = self.history.get(owner, job_id)
        if record is None:
            raise JobNotFoundError(job_id)
        if record.status != "failed" or not record.transcription_text:
            raise InvalidRequestError("Solo se puede reintentar un trabajo fallido que conserve su transcripción")
        self.history.restart_job(job_id)

    def run(self, owner: str, job_id: str) -> None:
        """Background step: summarize the stored transcription. Never raises; failures are stored on the job."""
        record = self.history.get(owner, job_id)
        text = record.transcription_text if record else None
        try:
            result = self.text_processor.execute(
                text=text, mode=record.mode, filename=record.audio_filename, email=None, job_id=job_id,
            )
            self.history.finish_job(job_id, transcription_text=text, summary_output=result.summary_output)
        except Exception as exc:
            logger.exception(f"[JOB {job_id}] Falló el reintento del resumen")
            try:
                self.history.fail_job(job_id, str(exc), transcription_text=text)
            except Exception:
                logger.exception(f"[JOB {job_id}] No se pudo marcar el job como fallido")
