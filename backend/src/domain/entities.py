"""
Domain entities for TranscriberApp (copied from legacy).
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, List, Tuple
from datetime import datetime

from backend.src.domain.clock import utc_now


@dataclass
class TranscriptionJob:
    """Entity representing a transcription job."""

    job_id: str
    audio_filename: str
    audio_path: Optional[str]
    mode: str
    email: Optional[str]
    status: str = "pending"
    transcription_text: Optional[str] = None
    summary_output: Optional[str] = None
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    identify_speakers: bool = False  # opt-in: diarization is slow, so only when the user asks for it

    def __post_init__(self) -> None:
        if self.created_at is None:
            self.created_at = utc_now()


@dataclass(frozen=True)
class AudioFile:
    """Immutable value object representing an audio file."""

    path: str
    filename: str
    size_bytes: int
    extension: str
    is_valid: bool = True
    validation_issues: Tuple[str, ...] = ()
    validation_warnings: Tuple[str, ...] = ()


@dataclass
class ValidationResult:
    """Value object with the outcome of validating an audio file.

    ``issues`` block processing; ``warnings`` are informative only.
    """

    issues: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metadata: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

    @property
    def valid(self) -> bool:
        return not self.issues

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "issues": list(self.issues),
            "warnings": list(self.warnings),
            "metadata": self.metadata,
            "error": self.error,
        }


@dataclass
class ProcessingResult:
    """Value object representing the result of audio processing."""

    job_id: str
    audio_name: str
    mode: str
    transcription_text: Optional[str] = None
    summary_output: Optional[str] = None
    output_file_path: Optional[str] = None
    success: bool = False
    error: Optional[str] = None
    error_type: Optional[str] = None
    validation_result: Optional[dict] = None


@dataclass
class AudioChunk:
    """Entity representing a chunk of audio data for large file uploads."""

    chunk_id: str
    job_id: str
    chunk_index: int
    total_chunks: int
    data: bytes
    filename: str
    extension: str
    is_uploaded: bool = False
    uploaded_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        if self.uploaded_at is None:
            self.uploaded_at = utc_now()


@dataclass
class ChunkUploadSession:
    """Entity representing a chunk upload session."""

    job_id: str
    filename: str
    total_size: int
    total_chunks: int
    uploaded_chunks: int = 0
    is_completed: bool = False
    created_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        if self.created_at is None:
            self.created_at = utc_now()


@dataclass
class TranscriptionRecord:
    """A stored transcription with the summaries generated for it."""

    job_id: str
    audio_filename: str
    mode: str
    status: str
    transcription_text: Optional[str] = None
    summary_output: Optional[str] = None
    summaries: Dict[str, str] = field(default_factory=dict)
    created_at: Optional[datetime] = None
    error_message: Optional[str] = None


@dataclass(frozen=True)
class ConversationMessage:
    """One chat message attached to a transcription."""

    role: str
    content: str
