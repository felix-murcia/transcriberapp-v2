"""Typed validation contract between the validator port and the service (A3)."""
import pytest

from backend.src.domain.entities import ValidationResult
from backend.src.domain.exceptions import AudioValidationError
from backend.src.domain.services import TranscriptionService
from backend.src.domain.entities import AudioFile, TranscriptionJob


def test_validation_result_is_valid_only_without_issues():
    assert ValidationResult(issues=[]).valid is True
    assert ValidationResult(issues=["No audio streams found"]).valid is False


def test_validation_result_serialises_for_clients():
    result = ValidationResult(issues=["x"], warnings=["w"], metadata={"codec": "mp3"})
    assert result.to_dict() == {
        "valid": False, "issues": ["x"], "warnings": ["w"], "metadata": {"codec": "mp3"}, "error": None,
    }


class Reader:
    def load(self, path):
        return AudioFile(path=path, filename="a.mp3", size_bytes=1, extension=".mp3")


class Validator:
    def __init__(self, result):
        self.result = result

    def validate(self, path):
        return self.result


class Transcriber:
    called = False

    def transcribe(self, path):
        self.called = True
        return "texto", {}


class Summarizer:
    def summarize(self, text, mode):
        return "resumen"


class Formatter:
    def save_transcription(self, *a):
        return "t"

    def save_output(self, *a):
        return "o"

    def save_metrics(self, *a):
        return {}


class Repo:
    def __init__(self):
        self.updates = []

    def set_status(self, job_id, status):
        self.updates.append(status)


def run(validation):
    transcriber, repo = Transcriber(), Repo()
    service = TranscriptionService(Reader(), Validator(validation), transcriber, Summarizer(), Formatter(), repo)
    job = TranscriptionJob(job_id="j", audio_filename="a.mp3", audio_path="/a.mp3", mode="resumen", email=None)
    return service, job, transcriber, repo


def test_invalid_audio_raises_with_serialised_result_and_does_not_transcribe():
    service, job, transcriber, repo = run(ValidationResult(issues=["No audio streams found"]))
    with pytest.raises(AudioValidationError) as err:
        service.process_audio(job)
    assert "No audio streams found" in str(err.value)
    assert err.value.validation_result["valid"] is False
    assert transcriber.called is False
    assert repo.updates[-1]["status"] == "validation_error"
    assert repo.updates[-1]["validation_result"]["issues"] == ["No audio streams found"]


def test_audio_with_only_warnings_is_processed():
    service, job, transcriber, _ = run(ValidationResult(issues=[], warnings=["Audio is longer than 1 hour"]))
    result = service.process_audio(job)
    assert result.success is True and transcriber.called is True
