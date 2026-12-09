"""Retrying only the summary of a failed job: the stored transcription is reused, Groq is not called again."""
import pytest

from backend.src.application.summary_retry import SummaryRetryService
from backend.src.domain.entities import ProcessingResult, TranscriptionRecord
from backend.src.domain.exceptions import InvalidRequestError, JobNotFoundError


class FakeHistory:
    def __init__(self, record):
        self.record, self.events = record, []

    def get(self, owner, job_id):
        return self.record if self.record and job_id == self.record.job_id else None

    def restart_job(self, job_id):
        self.events.append(("restart", job_id))

    def finish_job(self, job_id, *, transcription_text, summary_output):
        self.events.append(("finish", job_id, transcription_text, summary_output))

    def fail_job(self, job_id, error_message, transcription_text=None):
        self.events.append(("fail", job_id, error_message, transcription_text))


class FakeTextProcessor:
    def __init__(self, raises=None):
        self.raises, self.calls = raises, []

    def execute(self, **kw):
        self.calls.append(kw)
        if self.raises:
            raise self.raises
        return ProcessingResult(kw["job_id"], kw["filename"], kw["mode"], kw["text"], "RESUMEN", success=True)


def record(status="failed", text="texto transcrito"):
    return TranscriptionRecord(job_id="j1", audio_filename="charla", mode="resumen", status=status, transcription_text=text)


def build(rec=None, processor=None):
    history = FakeHistory(rec)
    processor = processor or FakeTextProcessor()
    return SummaryRetryService(history, processor), history, processor


def test_start_marks_the_failed_job_as_processing_again():
    svc, history, _ = build(record())
    svc.start("ana", "j1")
    assert history.events == [("restart", "j1")]


def test_start_rejects_unknown_jobs():
    svc, *_ = build(None)
    with pytest.raises(JobNotFoundError):
        svc.start("ana", "j1")


@pytest.mark.parametrize("rec", [record(status="completed"), record(status="processing"), record(text=None)])
def test_start_rejects_jobs_that_are_not_retryable(rec):
    svc, history, _ = build(rec)
    with pytest.raises(InvalidRequestError):
        svc.start("ana", "j1")
    assert history.events == []


def test_run_summarizes_the_stored_transcription_and_finishes_the_job():
    svc, history, processor = build(record())
    svc.run("ana", "j1")
    assert processor.calls[0]["text"] == "texto transcrito"
    assert processor.calls[0]["mode"] == "resumen" and processor.calls[0]["job_id"] == "j1"
    assert history.events == [("finish", "j1", "texto transcrito", "RESUMEN")]


def test_run_keeps_the_transcription_when_the_summary_fails_again():
    svc, history, _ = build(record(), FakeTextProcessor(raises=RuntimeError("402")))
    svc.run("ana", "j1")  # must not raise
    assert history.events == [("fail", "j1", "402", "texto transcrito")]
