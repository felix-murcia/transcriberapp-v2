"""Infrastructure layer - dependency injection container.
Factory functions to create and wire all port implementations.
"""
from backend.src.infrastructure.file_processing import LocalAudioFileReader
from backend.src.infrastructure.validation import FFmpegAudioValidator
from backend.src.infrastructure.transcription import GroqAudioTranscriber
from backend.src.infrastructure.ai import GeminiAISummarizer
from backend.src.infrastructure.output import LocalOutputFormatter


def create_transcription_service():
    """Create a fully wired transcription service with all dependencies."""
    from backend.src.domain.services import TranscriptionService
    from backend.src.infrastructure.job_status import get_job_status_repository
    
    # Create all port implementations
    file_reader = LocalAudioFileReader()
    validator = FFmpegAudioValidator()
    transcriber = GroqAudioTranscriber()
    summarizer = GeminiAISummarizer()
    formatter = LocalOutputFormatter()
    job_repo = get_job_status_repository()  # Uses appropriate implementation based on environment
    
    return TranscriptionService(
        file_reader=file_reader,
        validator=validator,
        transcriber=transcriber,
        summarizer=summarizer,
        formatter=formatter,
        job_repo=job_repo,
        save_files=True,
    )
