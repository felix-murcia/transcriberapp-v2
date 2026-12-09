"""process_text must take `save_files` per call instead of mutating shared state (A5)."""
from backend.src.application.use_cases import ProcessTextUseCase
from backend.src.domain.entities import TranscriptionJob
from backend.src.domain.services import TranscriptionService


class FakeFormatter:
    def __init__(self):
        self.saved = []

    def save_transcription(self, job_id, audio_name, text):
        self.saved.append("transcription")

    def save_output(self, job_id, audio_name, content, mode):
        self.saved.append("output")
        return "/out.md"

    def save_metrics(self, job_id, audio_name, summary, mode):
        return {}


class FakeRepo:
    def set_status(self, job_id, status):
        pass


class SpySummarizer:
    def __init__(self):
        self.service = None
        self.save_files_seen = None

    def summarize(self, text, mode):
        self.save_files_seen = self.service.save_files
        return "resumen"


def make_service(save_files=True):
    formatter, summarizer = FakeFormatter(), SpySummarizer()
    service = TranscriptionService(
        file_reader=None, validator=None, transcriber=None, summarizer=summarizer,
        formatter=formatter, job_repo=FakeRepo(), save_files=save_files,
    )
    summarizer.service = service
    return service, formatter, summarizer


def make_job():
    return TranscriptionJob(job_id="j", audio_filename="a.txt", audio_path=None, mode="resumen", email=None)


def test_process_text_can_skip_saving_per_call():
    service, formatter, _ = make_service(save_files=True)
    service.process_text(make_job(), "hola", save_files=False)
    assert formatter.saved == []


def test_process_text_defaults_to_service_setting():
    service, formatter, _ = make_service(save_files=True)
    service.process_text(make_job(), "hola")
    assert formatter.saved == ["transcription", "output"]


def test_use_case_does_not_mutate_shared_service_while_running():
    service, formatter, summarizer = make_service(save_files=True)
    ProcessTextUseCase(service).execute(text="hola", mode="resumen", filename="a.txt", save_files=False)
    assert summarizer.save_files_seen is True
    assert service.save_files is True
    assert formatter.saved == []


def test_domain_service_does_not_print(capsys):
    service, _, _ = make_service()
    service.process_text(make_job(), "hola")
    assert capsys.readouterr().out == ""


def test_process_audio_does_not_print(capsys):
    from backend.tests.test_validation_result import run
    from backend.src.domain.entities import ValidationResult
    service, job, _, _ = run(ValidationResult())
    service.process_audio(job)
    assert capsys.readouterr().out == ""


# --- a failed summary must not lose the (paid) transcription ---
import pytest

from backend.src.domain.exceptions import SummarizationError


class _Reader:
    def load(self, path):
        class _Audio:
            pass
        audio = _Audio()
        audio.path = path
        return audio


class _Validator:
    def validate(self, path):
        class _Ok:
            valid = True
        return _Ok()


class _Transcriber:
    def transcribe(self, path):
        return "texto transcrito", {}


class _FailingSummarizer:
    def summarize(self, text, mode):
        raise Exception("402 sin crédito")


def test_failed_summary_raises_an_error_that_carries_the_transcription():
    service = TranscriptionService(
        file_reader=_Reader(), validator=_Validator(), transcriber=_Transcriber(),
        summarizer=_FailingSummarizer(), formatter=FakeFormatter(), job_repo=FakeRepo(),
    )
    job = TranscriptionJob(job_id="j", audio_filename="a.mp3", audio_path="/a.mp3", mode="resumen", email=None)

    with pytest.raises(SummarizationError) as info:
        service.process_audio(job)

    assert info.value.transcription_text == "texto transcrito"
    assert "402 sin crédito" in str(info.value)
