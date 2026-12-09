"""Al arrancar, los trabajos que quedaron a medias por un reinicio se marcan como fallidos."""
import importlib

from backend.src.application.history import TranscriptionHistoryService


class FakeHistory:
    def __init__(self):
        self.messages = []

    def fail_unfinished_jobs(self, error_message):
        self.messages.append(error_message)
        return 3


def test_service_marks_unfinished_jobs_with_a_clear_message():
    history = FakeHistory()
    assert TranscriptionHistoryService(history).recover_interrupted_jobs() == 3
    assert "reinici" in history.messages[0].lower()


def test_startup_hook_recovers_interrupted_jobs(monkeypatch):
    from backend.src.runner import web
    web = importlib.reload(web)
    history = FakeHistory()
    monkeypatch.setattr(web, "get_history_service", lambda: TranscriptionHistoryService(history))
    web.recover_interrupted_jobs_on_startup()
    assert len(history.messages) == 1
