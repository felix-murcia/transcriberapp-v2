"""
Domain layer - core services.
Contains business logic and domain services.
"""

from __future__ import annotations

import logging

from backend.src.domain.ports import (
    AudioTranscriberPort,
    AudioValidatorPort,
    AudioFileReaderPort,
    OutputFormatterPort,
    JobStatusRepositoryPort,
    AISummarizerPort
)
from backend.src.domain.entities import TranscriptionJob, ProcessingResult
from backend.src.domain.exceptions import AudioValidationError, SummarizationError
from backend.src.domain.speakers import TimedText, label_speakers

logger = logging.getLogger(__name__)


class TranscriptionService:
    """
    Core domain service for transcription processing.
    Orchestrates the transcription workflow using injected ports.
    """

    def __init__(
        self,
        file_reader: AudioFileReaderPort,
        validator: AudioValidatorPort,
        transcriber: AudioTranscriberPort,
        summarizer: AISummarizerPort,
        formatter: OutputFormatterPort,
        job_repo: JobStatusRepositoryPort,
        save_files: bool = True,
        diarizer=None,
        progress=None,
        max_speakers: int = 8,
    ):
        self.file_reader = file_reader
        self.validator = validator
        self.transcriber = transcriber
        self.summarizer = summarizer
        self.formatter = formatter
        self.job_repo = job_repo
        self.save_files = save_files
        self.diarizer = diarizer  # optional SpeakerDiarizerPort
        self.progress = progress  # optional JobProgressPort
        self.max_speakers = max_speakers  # more than this means the clustering failed (a meeting is not a crowd)

    def process_audio(self, job: TranscriptionJob) -> ProcessingResult:
        """Process an audio file through the complete transcription pipeline."""
        try:
            job.status = "processing"
            self._update_job_status(job)

            # 1. Load audio file
            audio_file = self.file_reader.load(job.audio_path)

            # 2. Validate audio
            validation_result = self.validator.validate(audio_file.path)

            if not validation_result.valid:
                raise AudioValidationError(
                    f"Audio not valid: {', '.join(validation_result.issues)}",
                    validation_result.to_dict(),
                )

            # 3. Transcribe
            logger.info("Validación OK. Transcribiendo: %s", audio_file.path)
            self._stage(job.job_id, "transcribing")
            transcription_text, metadata = self.transcriber.transcribe(audio_file.path)
            transcription_text = self._with_speakers(job, audio_file.path, transcription_text, metadata)
            logger.info("Transcripción obtenida (%d caracteres)", len(transcription_text))
            job.transcription_text = transcription_text

            # 4. Save transcription if enabled
            if self.save_files:
                self.formatter.save_transcription(job.job_id, transcription_text)

            # 5. Summarize with AI
            self._stage(job.job_id, "summarizing")
            logger.info("Resumiendo con modo=%s", job.mode)
            try:
                summary_output = self.summarizer.summarize(transcription_text, job.mode)
            except Exception as exc:
                raise SummarizationError(str(exc), transcription_text) from exc
            logger.info("Resumen obtenido (%d caracteres)", len(summary_output))
            job.summary_output = summary_output

            # 6. Save output if enabled
            if self.save_files:
                output_path = self.formatter.save_output(job.job_id, summary_output, job.mode)
            else:
                output_path = None

            # 7. Save metrics
            self.formatter.save_metrics(
                job.job_id, job.audio_filename, summary_output, job.mode
            )

            # Update job status to completed
            job.status = "completed"
            self._update_job_status(job, transcription_text, summary_output)

            return ProcessingResult(
                job_id=job.job_id,
                audio_name=job.audio_filename,
                mode=job.mode,
                transcription_text=transcription_text,
                summary_output=summary_output,
                output_file_path=output_path,
                success=True,
            )

        except AudioValidationError as e:
            job.status = "validation_error"
            job.error_message = str(e)
            self._update_job_status(job, error=str(e), validation_result=e.validation_result)
            raise
        except Exception as e:
            job.status = "error"
            job.error_message = str(e)
            self._update_job_status(job, error=str(e))
            raise
        finally:
            self._stage(job.job_id, None)

    def _stage(self, job_id: str, stage) -> None:
        if self.progress is not None:
            self.progress.report(job_id, stage) if stage else self.progress.clear(job_id)

    def _with_speakers(self, job, audio_path: str, text: str, metadata: dict) -> str:
        """Label the transcript by speaker when possible; any failure keeps the plain transcript."""
        segments = (metadata or {}).get("segments")
        if self.diarizer is None or not segments or not job.identify_speakers:
            return text
        self._stage(job.job_id, "identifying_speakers")
        try:
            turns = self.diarizer.diarize(audio_path)
            found = len({t.speaker for t in turns})
            if found > self.max_speakers:
                logger.warning("Diarización descartada: %d hablantes (máximo %d); se usa la transcripción sin etiquetar", found, self.max_speakers)
                return text
            labelled = label_speakers([TimedText(s["start"], s["end"], s["text"]) for s in segments], turns)
        except Exception:
            logger.exception("No se pudieron identificar los hablantes; se usa la transcripción sin etiquetar")
            return text
        return labelled or text

    def process_text(
        self, job: TranscriptionJob, text: str, save_files: bool | None = None
    ) -> ProcessingResult:
        """Process existing text through the summarization pipeline.

        ``save_files`` overrides the service default for this call only.
        """
        save = self.save_files if save_files is None else save_files
        try:
            job.status = "processing"
            self._update_job_status(job)

            if save:
                self.formatter.save_transcription(job.job_id, text)

            # Summarize with AI
            summary_output = self.summarizer.summarize(text, job.mode)
            job.summary_output = summary_output

            if save:
                output_path = self.formatter.save_output(job.job_id, summary_output, job.mode)
            else:
                output_path = None

            # Save metrics
            self.formatter.save_metrics(
                job.job_id, job.audio_filename, summary_output, job.mode
            )

            # Update job status
            job.status = "completed"
            self._update_job_status(job, text, summary_output)

            return ProcessingResult(
                job_id=job.job_id,
                audio_name=job.audio_filename,
                mode=job.mode,
                transcription_text=text,
                summary_output=summary_output,
                output_file_path=output_path,
                success=True,
            )

        except Exception as e:
            job.status = "error"
            job.error_message = str(e)
            self._update_job_status(job, error=str(e))
            raise

    def _update_job_status(
        self,
        job: TranscriptionJob,
        transcription: str = None,
        summary: str = None,
        error: str = None,
        validation_result: dict = None,
    ) -> None:
        """Update job status in repository."""
        status = {
            "status": job.status,
            "mode": job.mode,
        }
        if transcription is not None:
            status["transcription"] = transcription
        if summary is not None:
            status["summary"] = summary
        if error is not None:
            status["error"] = error
        if validation_result is not None:
            status["validation_result"] = validation_result
        self.job_repo.set_status(job.job_id, status)