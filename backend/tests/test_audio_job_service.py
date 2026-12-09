"""Background audio job: orchestration lives in a use case, not in the HTTP adapter (C3)."""
import pytest

from backend.src.application.audio_jobs import AudioJobService
from backend.src.domain.entities import ProcessingResult


class FakeHistory:
    def __init__(self, fail_marking=False):
        self.events = []
        self.fail_marking = fail_marking

    def start_job(self, owner, *, job_id, audio_filename, mode, email):
        self.events.append(("start", owner, job_id, audio_filename, mode, email))

    def finish_job(self, job_id, *, transcription_text, summary_output):
        self.events.append(("finish", job_id, transcription_text, summary_output))

    def fail_job(self, job_id, error_message):
        if self.fail_marking:
            raise RuntimeError("db down")
        self.events.append(("fail", job_id, error_message))


class FakeLibrary:
    def __init__(self, path="/audios/a.mp3", delete_raises=False):
        self.path, self.deleted, self.delete_raises = path, [], delete_raises

    def find(self, name):
        return self.path

    def delete(self, path):
        if self.delete_raises:
            raise OSError("busy")
        self.deleted.append(path)


class FakeProcessor:
    def __init__(self, result=None, raises=None):
        self.result = result or ProcessingResult("j1", "a", "resumen", "T", "S", success=True)
        self.raises, self.calls = raises, []

    def execute(self, **kw):
        self.calls.append(kw)
        if self.raises:
            raise self.raises
        return self.result


class FakeNotifier:
    def __init__(self, raises=False):
        self.sent, self.raises = [], raises

    def send_result(self, recipient, transcription, summary, mode, job_id):
        if self.raises:
            raise RuntimeError("smtp")
        self.sent.append((recipient, transcription, summary, mode, job_id))


def build(history=None, library=None, processor=None, notifier=None):
    history, library = history or FakeHistory(), library or FakeLibrary()
    processor, notifier = processor or FakeProcessor(), notifier or FakeNotifier()
    return AudioJobService(history, library, processor, notifier), history, library, processor, notifier


def test_success_registers_processes_completes_notifies_and_deletes_audio():
    svc, history, library, processor, notifier = build()
    svc.run("ana", "j1", "reunion", "resumen", "ana@x.com")
    assert [e[0] for e in history.events] == ["start", "finish"]
    assert history.events[1] == ("finish", "j1", "T", "S")
    assert processor.calls == [{"audio_path": "/audios/a.mp3", "mode": "resumen", "email": "ana@x.com", "job_id": "j1"}]
    assert notifier.sent == [("ana@x.com", "T", "S", "resumen", "j1")]
    assert library.deleted == ["/audios/a.mp3"]


def test_no_email_means_no_notification():
    svc, _, _, _, notifier = build()
    svc.run("ana", "j1", "reunion", "resumen", None)
    assert notifier.sent == []


def test_error_result_marks_failed_without_notifying_but_still_frees_the_audio():
    svc, history, library, _, notifier = build(processor=FakeProcessor(ProcessingResult("j1", "a", "resumen", success=False, error="boom", error_type="processing_error")))
    svc.run("ana", "j1", "reunion", "resumen", "ana@x.com")
    assert history.events[-1] == ("fail", "j1", "boom")
    assert notifier.sent == [] and library.deleted == ["/audios/a.mp3"]


def test_missing_audio_marks_job_failed():
    svc, history, *_ = build(library=FakeLibrary(path=None))
    svc.run("ana", "j1", "reunion", "resumen", None)
    assert history.events[-1][0] == "fail" and "reunion" in history.events[-1][2]


def test_unexpected_exception_marks_job_failed():
    svc, history, *_ = build(processor=FakeProcessor(raises=RuntimeError("kaput")))
    svc.run("ana", "j1", "reunion", "resumen", None)
    assert history.events[-1] == ("fail", "j1", "kaput")


def test_notifier_and_delete_failures_do_not_fail_the_job():
    svc, history, *_ = build(notifier=FakeNotifier(raises=True), library=FakeLibrary(delete_raises=True))
    svc.run("ana", "j1", "reunion", "resumen", "ana@x.com")
    assert [e[0] for e in history.events] == ["start", "finish"]


def test_failure_while_marking_failed_is_swallowed():
    svc, *_ = build(history=FakeHistory(fail_marking=True), processor=FakeProcessor(raises=RuntimeError("x")))
    svc.run("ana", "j1", "reunion", "resumen", None)  # must not raise


# --- synchronous processing of a single upload (POST /api/process-audio) ---
from backend.src.application.audio_jobs import ImmediateAudioService
from backend.src.domain.exceptions import InvalidRequestError


class SavingLibrary(FakeLibrary):
    def __init__(self):
        super().__init__()
        self.saved = []

    def save(self, name, extension, data):
        self.saved.append((name, extension, data))
        return f"/audios/{name}{extension}"


def immediate(processor=None, notifier=None):
    library = SavingLibrary()
    processor, notifier = processor or FakeProcessor(), notifier or FakeNotifier()
    return ImmediateAudioService(library, processor, notifier), library, processor, notifier


def test_immediate_saves_processes_and_notifies_on_success():
    svc, library, processor, notifier = immediate()
    result = svc.run("Talk.MP3", b"data", "resumen", "a@x.com", "j1")
    assert library.saved == [("j1", ".mp3", b"data")]
    assert processor.calls[0]["audio_path"] == "/audios/j1.mp3"
    assert result.success is True and result.transcription_text == "T"
    assert notifier.sent == [("a@x.com", "T", "S", "resumen", "j1")]


def test_immediate_error_result_is_not_success_and_not_notified():
    svc, _, _, notifier = immediate(processor=FakeProcessor(ProcessingResult("j1", "a", "resumen", success=False, error="boom", error_type="processing_error")))
    result = svc.run("a.mp3", b"d", "resumen", "a@x.com", "j1")
    assert result.success is False and notifier.sent == []


def test_immediate_notification_failure_does_not_fail_the_request():
    svc, *_ = immediate(notifier=FakeNotifier(raises=True))
    assert svc.run("a.mp3", b"d", "resumen", "a@x.com", "j1").success is True


@pytest.mark.parametrize("filename", ["", None, "a.exe", "noext"])
def test_immediate_rejects_missing_or_unsupported_files(filename):
    svc, library, *_ = immediate()
    with pytest.raises(InvalidRequestError):
        svc.run(filename, b"d", "resumen", None, "j1")
    assert library.saved == []


def test_immediate_rejects_oversized_audio_before_saving():
    from backend.src.domain.exceptions import PayloadTooLargeError
    library = SavingLibrary()
    svc = ImmediateAudioService(library, FakeProcessor(), FakeNotifier(), max_bytes=5)
    with pytest.raises(PayloadTooLargeError):
        svc.run("a.mp3", b"123456", "resumen", None, "j1")
    assert library.saved == []
