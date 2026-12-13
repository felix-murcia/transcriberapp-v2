"""
Domain ports (interfaces) for TranscriberApp hexagonal architecture.
Copied from legacy and adjusted import paths.
"""

from abc import ABC, abstractmethod
from typing import Optional, List, Dict, Any

from .speakers import SpeakerTurn
from .entities import AudioFile, ConversationMessage, TranscriptionRecord, ValidationResult


class AudioTranscriberPort(ABC):
    """Port for audio transcription services (driven)."""

    @abstractmethod
    def transcribe(self, audio_path: str) -> tuple[str, Dict[str, Any]]:
        """Transcribe an audio file to text.

        Returns a tuple ``(transcription_text, metadata)``. ``metadata["segments"]`` is a list of
        ``speakers.TimedText`` on the timeline of the whole audio; without it speakers cannot be identified.
        """
        ...


class SpeakerDiarizerPort(ABC):
    """Port that finds who speaks when in an audio (driven)."""

    @abstractmethod
    def diarize(self, audio_path: str) -> List[SpeakerTurn]:
        """Speaker turns of the audio, in any order; empty if it cannot tell."""
        ...


class JobProgressPort(ABC):
    """Port for the stage a running job is in, so the user can see what is happening (driven)."""

    @abstractmethod
    def report(self, job_id: str, stage: str) -> None: ...

    @abstractmethod
    def get(self, job_id: str) -> Optional[str]: ...

    @abstractmethod
    def clear(self, job_id: str) -> None: ...


class AISummarizerPort(ABC):
    """Port for AI summarization services (driven)."""

    @abstractmethod
    def summarize(self, text: str, mode: str) -> str:
        """Summarize text using AI agents based on the specified mode."""
        ...

    @abstractmethod
    def get_agent(self, mode: str) -> Any:
        """Get the appropriate agent for the given mode."""
        ...


class AudioValidatorPort(ABC):
    """Port for audio validation services (driven)."""

    @abstractmethod
    def validate(self, audio_path: str) -> ValidationResult:
        """Validate an audio file; blocking problems go in ``issues``, the rest in ``warnings``."""
        ...


class AudioFileReaderPort(ABC):
    """Port for reading audio files (driven)."""

    @abstractmethod
    def load(self, audio_path: str) -> AudioFile:
        """Load an audio file and return its metadata as :class:`AudioFile`."""
        ...


class OutputFormatterPort(ABC):
    """Port for formatting and persisting output (driven)."""

    @abstractmethod
    def save_transcription(self, job_id: str, text: str) -> str:
        ...

    @abstractmethod
    def save_output(self, job_id: str, content: str, mode: str) -> str:
        ...

    @abstractmethod
    def save_metrics(self, job_id: str, audio_name: str, summary: str, mode: str) -> Dict[str, Any]:
        ...


class JobFilesPort(ABC):
    """Port for the files a job stores or generates (driven)."""

    @abstractmethod
    def delete_job_files(self, job_id: str) -> int:
        """Remove every file of the job; returns how many were removed."""
        ...


class JobStatusRepositoryPort(ABC):
    """Port for tracking job status (driven)."""

    @abstractmethod
    def set_status(self, job_id: str, status: Dict[str, Any]) -> None:
        ...

    @abstractmethod
    def get_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        ...

    @abstractmethod
    def clear_all(self) -> None:
        ...


class JobQueuePort(ABC):
    """Port for background job queue (driven)."""

    @abstractmethod
    def add_task(self, func, *args, **kwargs) -> None:
        ...


class FileStoragePort(ABC):
    """Port for file storage operations (driven)."""

    @abstractmethod
    def save_file(self, content: bytes, filename: str, directory: str) -> str:
        ...


class TranscriptionHistoryPort(ABC):
    """Port for the stored history of transcriptions and their conversations (driven).

    ``owner`` identifies the user (a stable string such as the email). Every read or
    write is scoped to it: another user's data is simply absent.
    """

    @abstractmethod
    def get(self, owner: str, job_id: str) -> Optional[TranscriptionRecord]: ...

    @abstractmethod
    def job_id_taken_by_other(self, owner: str, job_id: str) -> bool:
        """True if ``job_id`` exists and belongs to a different user."""

    @abstractmethod
    def find_by_filename(self, owner: str, audio_filename: str) -> Optional[TranscriptionRecord]: ...

    @abstractmethod
    def create(
        self, owner: str, *, job_id: str, audio_filename: str, audio_path: Optional[str], mode: str,
        email: Optional[str], transcription_text: Optional[str], summary_output: str,
    ) -> None:
        """Create a completed record holding one mode summary."""

    @abstractmethod
    def add_result(
        self, owner: str, job_id: str, *, audio_filename: str, mode: str, summary: str,
        transcription_text: Optional[str],
    ) -> None:
        """Mark an existing record completed and store one more mode summary."""

    @abstractmethod
    def list(self, owner: str, limit: int) -> List[TranscriptionRecord]: ...

    @abstractmethod
    def rename(self, owner: str, job_id: str, new_name: str) -> bool: ...

    @abstractmethod
    def delete(self, owner: str, job_id: str) -> bool: ...

    @abstractmethod
    def add_message(self, owner: str, job_id: str, role: str, content: str) -> bool: ...

    @abstractmethod
    def start_job(
        self, owner: str, *, job_id: str, audio_filename: str, mode: str, email: Optional[str], status: str = "pending",
    ) -> None:
        """Register a job (``pending`` by default; ``uploading`` while its audio is still arriving)."""

    @abstractmethod
    def finish_job(self, job_id: str, *, transcription_text: Optional[str], summary_output: Optional[str]) -> None: ...

    @abstractmethod
    def restart_job(self, job_id: str) -> None:
        """Put a failed job back to ``processing`` and clear its error."""

    @abstractmethod
    def fail_job(self, job_id: str, error_message: str, transcription_text: Optional[str] = None) -> None:
        """Mark a job failed; ``transcription_text`` keeps an already-paid transcription for a later retry."""

    @abstractmethod
    def fail_unfinished_jobs(self, error_message: str) -> int:
        """Mark every ``pending``/``processing`` job failed (it was interrupted); return how many."""

    @abstractmethod
    def list_messages(self, owner: str, job_id: str) -> Optional[List[ConversationMessage]]:
        """Messages of a transcription, or ``None`` if it is not the owner's."""


class NotificationPort(ABC):
    """Port to notify a user that a transcription is ready (driven)."""

    @abstractmethod
    def send_result(self, recipient: str, transcription: str, summary: str, mode: str, job_id: str) -> None: ...


class AudioLibraryPort(ABC):
    """Port to the uploaded audios waiting to be processed (driven)."""

    @abstractmethod
    def find(self, name: str) -> Optional[str]:
        """Path of the uploaded audio called ``name`` (any supported extension), if any."""

    @abstractmethod
    def save(self, name: str, extension: str, data: bytes) -> str:
        """Store ``data`` as ``name``+``extension`` and return its path."""

    @abstractmethod
    def delete(self, path: str) -> None: ...


class ChatPort(ABC):
    """Port to a conversational model that answers about a transcription (driven)."""

    @abstractmethod
    def stream(self, message, transcription, summaries, history):
        """Async iterator of text chunks answering ``message``."""


class UploadStorePort(ABC):
    """Port to the staging area of chunked uploads, namespaced per owner (driven)."""

    @abstractmethod
    def put_chunk(self, owner: str, upload_id: str, index: int, data: bytes) -> None: ...

    @abstractmethod
    def put_metadata(self, owner: str, upload_id: str, meta: dict) -> None: ...

    @abstractmethod
    def exists(self, owner: str, upload_id: str) -> bool: ...

    @abstractmethod
    def get_metadata(self, owner: str, upload_id: str) -> Optional[dict]: ...

    @abstractmethod
    def stored_bytes(self, owner: str, upload_id: str) -> int:
        """Total size of the chunks stored so far."""

    @abstractmethod
    def received_indices(self, owner: str, upload_id: str) -> list:
        """Sorted indices of the chunks stored so far (empty if the upload is unknown)."""

    @abstractmethod
    def chunk_count(self, owner: str, upload_id: str) -> int: ...

    @abstractmethod
    def assemble(self, owner: str, upload_id: str, name: str, extension: str) -> None:
        """Join the chunks into the audio library as ``name.extension`` and drop the staging area."""

    @abstractmethod
    def discard(self, owner: str, upload_id: str) -> None: ...

    @abstractmethod
    def purge_older_than(self, max_age_seconds: float) -> int:
        """Drop staged uploads (any owner) untouched for longer than this; return how many."""
