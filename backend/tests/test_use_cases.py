"""
Tests for application use cases.
Covers all scenarios: success, validation errors, processing errors.
"""
import pytest
from unittest.mock import Mock, patch
from backend.src.application.use_cases import ProcessAudioUseCase, ProcessTextUseCase, GetJobStatusUseCase
from backend.src.domain.entities import ProcessingResult, TranscriptionJob
from backend.src.domain.exceptions import AudioValidationError


def test_process_audio_success():
    """Test successful audio processing."""
    # Arrange
    mock_service = Mock()
    mock_service.process_audio.return_value = ProcessingResult(
        job_id="test-job", audio_name="a", mode="test-mode",
        transcription_text="test transcription", summary_output="test summary", success=True,
    )
    use_case = ProcessAudioUseCase(mock_service)

    # Act
    result = use_case.execute("/test/path", "test-mode")

    # Assert
    assert isinstance(result, ProcessingResult)
    assert result.success is True
    assert (result.job_id, result.transcription_text, result.summary_output, result.mode) == (
        "test-job", "test transcription", "test summary", "test-mode")


def test_process_audio_validation_error():
    """Test audio processing with validation error."""
    # Arrange
    mock_service = Mock()
    mock_service.process_audio.side_effect = AudioValidationError(
        "Validation failed",
        validation_result={"valid": False, "issues": ["too long"]},
    )
    use_case = ProcessAudioUseCase(mock_service)

    job = TranscriptionJob(
        job_id="test-job",
        audio_filename="test.mp3",
        audio_path="/test/path",
        mode="test-mode",
        email=None,
    )

    # Act
    result = use_case.execute("/test/path", "test-mode")

    # Assert
    assert result.success is False
    assert result.error_type == "validation_error"
    assert "Validation failed" in result.error
    assert result.validation_result == {"valid": False, "issues": ["too long"]}


def test_process_audio_unexpected_errors_propagate():
    """Programming/infrastructure errors are not turned into data."""
    mock_service = Mock()
    mock_service.process_audio.side_effect = RuntimeError("Unexpected error")
    with pytest.raises(RuntimeError, match="Unexpected error"):
        ProcessAudioUseCase(mock_service).execute("/test/path", "test-mode")


def test_process_text_success():
    """Test successful text processing."""
    # Arrange
    mock_service = Mock()
    mock_service.process_text.return_value = ProcessingResult(
        job_id="test-job", audio_name="a", mode="test-mode",
        transcription_text="test transcription", summary_output="test summary", success=True,
    )
    use_case = ProcessTextUseCase(mock_service)

    # Act
    result = use_case.execute("test text", "test-mode", filename="test.txt")

    # Assert
    assert isinstance(result, ProcessingResult)
    assert result.success is True
    assert (result.job_id, result.transcription_text, result.summary_output) == ("test-job", "test transcription", "test summary")


def test_get_job_status_success():
    """Test successful job status retrieval."""
    # Arrange
    mock_repo = Mock()
    mock_repo.get_status.return_value = {
        "status": "completed",
        "mode": "test-mode",
        "transcription": "test transcription",
        "summary": "test summary",
        "error": None,
    }
    use_case = GetJobStatusUseCase(mock_repo)

    # Act
    result = use_case.execute("test-job")

    # Assert
    assert result["status"] == "completed"
    assert result["mode"] == "test-mode"
    assert result["transcription"] == "test transcription"
    assert result["summary"] == "test summary"
    assert result["error"] is None