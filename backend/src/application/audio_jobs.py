"""Background processing of an uploaded audio: register, process, persist, notify, clean up."""
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class AudioJobService:
    def __init__(self, history, library, processor, notifier):
        """
        history:   TranscriptionHistoryPort (job lifecycle methods)
        library:   AudioLibraryPort (find / delete the uploaded audio)
        processor: object with ``execute(audio_path, mode, email, job_id) -> dict`` (ProcessAudioUseCase)
        notifier:  NotificationPort
        """
        self.history = history
        self.library = library
        self.processor = processor
        self.notifier = notifier

    def run(self, owner: str, job_id: str, name: str, mode: str, email: Optional[str]) -> None:
        self.history.start_job(owner, job_id=job_id, audio_filename=name, mode=mode, email=email)
        try:
            audio_path = self.library.find(name)
            if not audio_path:
                raise FileNotFoundError(f"Audio file not found: {name}")

            result = self.processor.execute(audio_path=audio_path, mode=mode, email=email, job_id=job_id)
            failed = result.get("status") == "error" or bool(result.get("error"))
            if failed:
                self.history.fail_job(job_id, result.get("error", "Unknown error"))
            else:
                self.history.finish_job(
                    job_id, transcription_text=result.get("transcription"), summary_output=result.get("summary"),
                )
                self._notify(email, result, mode, job_id)
            self._free_audio(audio_path, job_id)
        except Exception as exc:
            logger.exception(f"[JOB {job_id}] Fallo procesando el audio")
            try:
                self.history.fail_job(job_id, str(exc))
            except Exception:
                logger.exception(f"[JOB {job_id}] No se pudo marcar el job como fallido")

    def _notify(self, email, result, mode, job_id) -> None:
        if not email:
            return
        try:
            self.notifier.send_result(
                recipient=email, transcription=result.get("transcription", ""),
                summary=result.get("summary", ""), mode=mode, job_id=job_id,
            )
        except Exception as exc:
            logger.warning(f"[JOB {job_id}] Email no enviado: {exc}")

    def _free_audio(self, audio_path, job_id) -> None:
        try:
            self.library.delete(audio_path)
            logger.info(f"[JOB {job_id}] Audio eliminado: {audio_path}")
        except Exception as exc:
            logger.error(f"[JOB {job_id}] No se pudo eliminar audio: {exc}")
