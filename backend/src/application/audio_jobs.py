"""Background processing of an uploaded audio: register, process, persist, notify, clean up."""
import logging
import threading
from pathlib import Path
from typing import Optional

from backend.src.domain.exceptions import InvalidRequestError, JobNotFoundError, PayloadTooLargeError

logger = logging.getLogger(__name__)


def _notify(notifier, email, result, mode, job_id) -> None:
    """Best-effort email: a notification failure never fails the job."""
    if not email:
        return
    try:
        notifier.send_result(
            recipient=email, transcription=result.transcription_text or "",
            summary=result.summary_output or "", mode=mode, job_id=job_id,
        )
    except Exception as exc:
        logger.warning(f"[JOB {job_id}] Email no enviado: {exc}")


class AudioJobService:
    def __init__(self, history, library, processor, notifier, max_concurrent: int = 2):
        """
        history:   TranscriptionHistoryPort (job lifecycle methods)
        library:   AudioLibraryPort (find / delete the uploaded audio)
        processor: object with ``execute(audio_path, mode, email, job_id) -> ProcessingResult`` (ProcessAudioUseCase)
        notifier:  NotificationPort
        """
        self.history = history
        self.library = library
        self.processor = processor
        self.notifier = notifier
        # Each job spawns ffmpeg and calls external APIs: cap how many run at once; the rest wait queued.
        self._slots = threading.BoundedSemaphore(max_concurrent)

    def run(
        self, owner: str, job_id: str, name: str, mode: str, email: Optional[str], audio_key: Optional[str] = None,
        identify_speakers: bool = False,
    ) -> None:
        """Process an already registered job. ``name`` is the display name; ``audio_key`` (default: ``name``) locates the audio."""
        self._process(job_id, name, mode, email, audio_key or name, identify_speakers)

    def register(self, owner: str, job_id: str, name: str, mode: str, email: Optional[str]) -> None:
        """Create the job record (processing) before answering the client, so the job cannot be lost."""
        self.history.start_job(owner, job_id=job_id, audio_filename=name, mode=mode, email=email, status="processing")

    def retry_start(self, owner: str, job_id: str) -> None:
        """Validate that a failed job still has its audio stored and mark it as processing again."""
        record = self.history.get(owner, job_id)
        if record is None:
            raise JobNotFoundError(job_id)
        if record.status != "failed":
            raise InvalidRequestError("Solo se puede reintentar un trabajo fallido")
        if not self._stored_key(job_id, record):
            raise InvalidRequestError("El audio ya no está en el servidor: vuelve a subirlo")
        self.history.restart_job(job_id)

    def retry_run(self, owner: str, job_id: str) -> None:
        """Background step: process again the audio kept after a failure, under the same job."""
        record = self.history.get(owner, job_id)
        self._process(job_id, record.audio_filename, record.mode, None, self._stored_key(job_id, record) or job_id)

    def _stored_key(self, job_id: str, record) -> Optional[str]:
        """Key of the stored audio: the job id, or the display name for audios saved before job-id naming."""
        for key in (job_id, record.audio_filename):
            if self.library.find(key):
                return key
        return None

    def _process(
        self, job_id: str, name: str, mode: str, email: Optional[str], audio_key: str, identify_speakers: bool = False,
    ) -> None:
        """Never raises: any failure is stored on the job. The audio is freed only after a success."""
        try:
            audio_path = self.library.find(audio_key)
            if not audio_path:
                raise FileNotFoundError(f"Audio file not found: {name}")

            with self._slots:
                result = self.processor.execute(
                    audio_path=audio_path, mode=mode, email=email, job_id=job_id, identify_speakers=identify_speakers,
                )
            if not result.success:
                self.history.fail_job(job_id, result.error or "Unknown error")
                return
            self.history.finish_job(
                job_id, transcription_text=result.transcription_text, summary_output=result.summary_output,
            )
            _notify(self.notifier, email, result, mode, job_id)
            self._free_audio(audio_path, job_id)
        except Exception as exc:
            logger.exception(f"[JOB {job_id}] Fallo procesando el audio")
            try:
                self.history.fail_job(job_id, str(exc), transcription_text=getattr(exc, "transcription_text", None))
            except Exception:
                logger.exception(f"[JOB {job_id}] No se pudo marcar el job como fallido")

    def _free_audio(self, audio_path, job_id) -> None:
        try:
            self.library.delete(audio_path)
            logger.info(f"[JOB {job_id}] Audio eliminado: {audio_path}")
        except Exception as exc:
            logger.error(f"[JOB {job_id}] No se pudo eliminar audio: {exc}")


SUPPORTED_EXTENSIONS = (".mp3", ".webm", ".wav", ".m4a", ".ogg")


class AudioIntakeService:
    """Accept one uploaded audio in a single request; processing continues as a background job."""

    def __init__(self, library, max_bytes=500 * 1024 * 1024):
        self.library = library
        self.max_bytes = max_bytes

    def receive(self, filename, data: bytes, job_id: str) -> None:
        """Validate the upload and store it under ``job_id`` so the job can find it."""
        if not filename:
            raise InvalidRequestError("No file provided")
        extension = Path(filename).suffix.lower()
        if extension not in SUPPORTED_EXTENSIONS:
            raise InvalidRequestError(f"Unsupported audio format: {extension}")
        if len(data) > self.max_bytes:
            raise PayloadTooLargeError("El archivo supera el tamaño máximo permitido")
        self.library.save(job_id, extension, data)
