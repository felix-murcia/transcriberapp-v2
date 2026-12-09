"""The transcription service is wired once, not per request (M1)."""
import importlib

from backend.src.infrastructure import dependency_injection as di


def test_runner_builds_the_service_only_once(monkeypatch, tmp_path):
    monkeypatch.setenv("POSTGRES_URL", f"sqlite:///{tmp_path}/t.db")
    from backend.src.runner import web
    web = importlib.reload(web)
    built = []
    monkeypatch.setattr(web, "create_transcription_service", lambda settings=None: built.append(1) or object())
    first, second = web.get_transcription_service(), web.get_transcription_service()
    assert first is second
    assert len(built) == 1


def test_di_module_only_exposes_what_is_used():
    public = {n for n in dir(di) if n.startswith(("get_", "create_"))}
    assert public == {"create_transcription_service"}


def test_service_is_wired_with_default_adapters(monkeypatch):
    # create_transcription_service() fills the job-status singleton; restore it afterwards.
    monkeypatch.setattr("backend.src.infrastructure.job_status._job_status_repo_instance", None)
    monkeypatch.setenv("GROQ_API_KEY", "g")
    service = di.create_transcription_service()
    assert service.save_files is True
    assert service.transcriber.api_key == "g"
