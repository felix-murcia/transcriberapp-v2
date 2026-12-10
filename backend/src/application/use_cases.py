"""
Application layer – use cases.
Defines specific business operations the application can perform.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4
from typing import Optional

from backend.src.domain.ports import JobStatusRepositoryPort
from backend.src.domain.services import TranscriptionService
from backend.src.domain.entities import ProcessingResult, TranscriptionJob
from backend.src.domain.exceptions import AudioValidationError


class ProcessAudioUseCase:
    """Use case: Process an audio file through transcription pipeline."""

    def __init__(self, transcription_service: TranscriptionService):
        self.transcription_service = transcription_service

    def execute(
        self,
        audio_path: str,
        mode: str,
        email: Optional[str] = None,
        job_id: Optional[str] = None,
        identify_speakers: bool = False,
    ) -> ProcessingResult:
        """Execute audio processing."""
        if job_id is None:
            job_id = str(uuid4())

        audio_filename = Path(audio_path).name

        job = TranscriptionJob(
            job_id=job_id,
            audio_filename=audio_filename,
            audio_path=audio_path,
            mode=mode,
            email=email,
            identify_speakers=identify_speakers,
        )

        try:
            return self.transcription_service.process_audio(job)
        except AudioValidationError as e:
            # An invalid audio is an expected outcome, not a crash: report it as a failed result.
            return ProcessingResult(
                job_id=job_id, audio_name=audio_filename, mode=mode, success=False,
                error=str(e), error_type="validation_error", validation_result=e.validation_result,
            )


class ProcessTextUseCase:
    """Use case: Process existing text through summarization."""

    def __init__(self, transcription_service: TranscriptionService):
        self.transcription_service = transcription_service

    def execute(
        self,
        text: str,
        mode: str,
        filename: str,
        email: Optional[str] = None,
        job_id: Optional[str] = None,
        save_files: bool = True,
    ) -> ProcessingResult:
        """Execute text processing."""
        if job_id is None:
            job_id = str(uuid4())

        job = TranscriptionJob(
            job_id=job_id,
            audio_filename=filename,
            audio_path=None,
            mode=mode,
            email=email,
        )

        return self.transcription_service.process_text(job, text, save_files=save_files)


class GetJobStatusUseCase:
    """Use case: Get job status."""

    def __init__(self, job_repo: JobStatusRepositoryPort):
        self.job_repo = job_repo

    def execute(self, job_id: str) -> dict:
        """Get status of a job."""
        status = self.job_repo.get_status(job_id)
        return status or {"status": "not_found", "job_id": job_id}