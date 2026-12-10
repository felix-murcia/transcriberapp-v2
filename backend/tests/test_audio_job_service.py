"""Background audio job: orchestration lives in a use case, not in the HTTP adapter (C3)."""
import pytest

from backend.src.application.audio_jobs import AudioJobService
from backend.src.domain.entities import ProcessingResult


class FakeHistory:
    def __init__(self, fail_marking=False):
        self.events = []
        self.fail_marking = fail_marking

    def start_job(self, owner, *, job_id, audio_filename, mode, email, status="pending"):
        self.events.append(("start", owner, job_id, audio_filename, mode, email, status))

    def finish_job(self, job_id, *, transcription_text, summary_output):
        self.events.append(("finish", job_id, transcription_text, summary_output))

    def fail_job(self, job_id, error_message, transcription_text=None):
        if self.fail_marking:
            raise RuntimeError("db down")
        self.events.append(("fail", job_id, error_message))
        self.kept_transcriptions = getattr(self, "kept_transcriptions", []) + [transcription_text]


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


def test_register_creates_the_job_as_processing_without_processing_it():
    svc, history, library, processor, _ = build()
    svc.register("ana", "j1", "reunion", "resumen", "ana@x.com")
    assert history.events == [("start", "ana", "j1", "reunion", "resumen", "ana@x.com", "processing")]
    assert processor.calls == []


def test_success_registers_processes_completes_notifies_and_deletes_audio():
    svc, history, library, processor, notifier = build()
    svc.run("ana", "j1", "reunion", "resumen", "ana@x.com")
    assert [e[0] for e in history.events] == ["finish"]
    assert history.events[0] == ("finish", "j1", "T", "S")
    assert processor.calls == [{"audio_path": "/audios/a.mp3", "mode": "resumen", "email": "ana@x.com", "job_id": "j1",
                                "identify_speakers": False}]
    assert notifier.sent == [("ana@x.com", "T", "S", "resumen", "j1")]
    assert library.deleted == ["/audios/a.mp3"]


def test_no_email_means_no_notification():
    svc, _, _, _, notifier = build()
    svc.run("ana", "j1", "reunion", "resumen", None)
    assert notifier.sent == []


def test_error_result_marks_failed_without_notifying_and_keeps_the_audio_for_a_retry():
    svc, history, library, _, notifier = build(processor=FakeProcessor(ProcessingResult("j1", "a", "resumen", success=False, error="boom", error_type="processing_error")))
    svc.run("ana", "j1", "reunion", "resumen", "ana@x.com")
    assert history.events[-1] == ("fail", "j1", "boom")
    assert notifier.sent == [] and library.deleted == []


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
    assert [e[0] for e in history.events] == ["finish"]


def test_failure_while_marking_failed_is_swallowed():
    svc, *_ = build(history=FakeHistory(fail_marking=True), processor=FakeProcessor(raises=RuntimeError("x")))
    svc.run("ana", "j1", "reunion", "resumen", None)  # must not raise


def test_failed_summary_keeps_the_transcription_in_the_history():
    from backend.src.domain.exceptions import SummarizationError

    svc, history, *_ = build(processor=FakeProcessor(raises=SummarizationError("sin crédito", "texto transcrito")))
    svc.run("ana", "j1", "reunion", "resumen", None)
    assert history.events[-1] == ("fail", "j1", "sin crédito")
    assert history.kept_transcriptions == ["texto transcrito"]


def test_other_failures_keep_no_transcription():
    svc, history, *_ = build(processor=FakeProcessor(raises=RuntimeError("x")))
    svc.run("ana", "j1", "reunion", "resumen", None)
    assert history.kept_transcriptions == [None]


# --- single-request intake (POST /api/process-audio): save now, process in background ---
from backend.src.application.audio_jobs import AudioIntakeService
from backend.src.domain.exceptions import InvalidRequestError, PayloadTooLargeError


class SavingLibrary(FakeLibrary):
    def __init__(self):
        super().__init__()
        self.saved = []

    def save(self, name, extension, data):
        self.saved.append((name, extension, data))
        return f"/audios/{name}{extension}"


def test_intake_saves_the_audio_under_the_job_id():
    library = SavingLibrary()
    AudioIntakeService(library).receive("Talk.MP3", b"data", "j1")
    assert library.saved == [("j1", ".mp3", b"data")]


@pytest.mark.parametrize("filename", ["", None, "a.exe", "noext"])
def test_intake_rejects_missing_or_unsupported_files(filename):
    library = SavingLibrary()
    with pytest.raises(InvalidRequestError):
        AudioIntakeService(library).receive(filename, b"d", "j1")
    assert library.saved == []


def test_intake_rejects_oversized_audio_before_saving():
    library = SavingLibrary()
    with pytest.raises(PayloadTooLargeError):
        AudioIntakeService(library, max_bytes=5).receive("a.mp3", b"123456", "j1")
    assert library.saved == []


def test_job_can_locate_the_audio_by_a_key_other_than_its_display_name():
    class KeyedLibrary(FakeLibrary):
        def find(self, name):
            self.looked_up = name
            return self.path

    library = KeyedLibrary()
    svc = AudioJobService(FakeHistory(), library, FakeProcessor(), FakeNotifier())
    svc.run("owner", "j1", "Reunión", "resumen", None, audio_key="j1")
    assert library.looked_up == "j1"


def test_concurrent_jobs_are_limited_but_all_complete():
    import threading
    import time

    state = {"now": 0, "peak": 0}
    lock = threading.Lock()

    class SlowProcessor(FakeProcessor):
        def execute(self, **kw):
            with lock:
                state["now"] += 1
                state["peak"] = max(state["peak"], state["now"])
            time.sleep(0.05)
            with lock:
                state["now"] -= 1
            return self.result

    history = FakeHistory()
    svc = AudioJobService(history, FakeLibrary(), SlowProcessor(), FakeNotifier(), max_concurrent=2)
    threads = [threading.Thread(target=svc.run, args=("o", f"j{i}", "a", "resumen", None)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert state["peak"] == 2
    assert sum(1 for e in history.events if e[0] == "finish") == 6


# --- retry a failed job with the audio that is still stored on the server ---
from backend.src.domain.entities import TranscriptionRecord
from backend.src.domain.exceptions import JobNotFoundError


class RetryHistory(FakeHistory):
    def __init__(self, record):
        super().__init__()
        self.record = record

    def get(self, owner, job_id):
        return self.record if self.record and job_id == self.record.job_id else None

    def restart_job(self, job_id):
        self.events.append(("restart", job_id))


def failed_record(status="failed"):
    return TranscriptionRecord(job_id="j1", audio_filename="reunion", mode="tecnico", status=status)


def build_retry(record, library=None):
    history = RetryHistory(record)
    library = library or FakeLibrary()
    processor = FakeProcessor()
    return AudioJobService(history, library, processor, FakeNotifier()), history, library, processor


def test_retry_start_puts_the_failed_job_back_to_processing():
    svc, history, *_ = build_retry(failed_record())
    svc.retry_start("ana", "j1")
    assert history.events == [("restart", "j1")]


def test_retry_start_rejects_unknown_jobs_and_jobs_that_did_not_fail():
    with pytest.raises(JobNotFoundError):
        build_retry(None)[0].retry_start("ana", "j1")
    with pytest.raises(InvalidRequestError):
        build_retry(failed_record("completed"))[0].retry_start("ana", "j1")


def test_retry_start_explains_when_the_audio_is_gone_and_leaves_the_job_failed():
    svc, history, *_ = build_retry(failed_record(), library=FakeLibrary(path=None))
    with pytest.raises(InvalidRequestError, match="audio"):
        svc.retry_start("ana", "j1")
    assert history.events == []


def test_retry_run_reprocesses_the_stored_audio_under_the_same_job():
    svc, history, library, processor = build_retry(failed_record())
    svc.retry_run("ana", "j1")
    assert processor.calls == [{"audio_path": "/audios/a.mp3", "mode": "tecnico", "email": None, "job_id": "j1",
                                "identify_speakers": False}]
    assert history.events == [("finish", "j1", "T", "S")]
    assert library.deleted == ["/audios/a.mp3"]


def test_retry_run_failure_is_stored_on_the_job_and_keeps_the_audio():
    svc, history, library, _ = build_retry(failed_record())
    svc.processor.raises = RuntimeError("otra vez")
    svc.retry_run("ana", "j1")
    assert history.events[-1] == ("fail", "j1", "otra vez")
    assert library.deleted == []


class KeyedLibrary(FakeLibrary):
    """Finds audios only under the given names (job id and/or legacy display name)."""

    def __init__(self, stored):
        super().__init__()
        self.stored, self.looked_up = stored, []

    def find(self, name):
        self.looked_up.append(name)
        return f"/audios/{name}.mp3" if name in self.stored else None


def test_retry_locates_the_audio_by_job_id():
    svc, history, library, processor = build_retry(failed_record(), library=KeyedLibrary({"j1"}))
    svc.retry_start("ana", "j1")
    svc.retry_run("ana", "j1")
    assert processor.calls[0]["audio_path"] == "/audios/j1.mp3"


def test_retry_falls_back_to_the_display_name_for_audios_stored_before_job_id_naming():
    svc, history, library, processor = build_retry(failed_record(), library=KeyedLibrary({"reunion"}))
    svc.retry_start("ana", "j1")
    svc.retry_run("ana", "j1")
    assert processor.calls[0]["audio_path"] == "/audios/reunion.mp3"


def test_the_speaker_option_reaches_the_processor_and_defaults_to_off():
    service, _, _, processor, _ = build()
    service.run("ana", "j1", "a", "resumen", None, audio_key="a", identify_speakers=True)
    service.run("ana", "j2", "a", "resumen", None, audio_key="a")
    assert [c["identify_speakers"] for c in processor.calls] == [True, False]
