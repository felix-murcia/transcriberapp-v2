"""El proveedor de IA se elige con USE_PROVIDER; el resto del código no conoce a Gemini."""
import ast
from pathlib import Path

import pytest

from backend.src.domain.ports import AISummarizerPort, ChatPort
from backend.src.infrastructure.ai import providers
from backend.src.infrastructure.ai.gemini import GeminiAISummarizer, GeminiChat
from backend.src.infrastructure.settings import ProviderConfig, Settings

SRC = Path(__file__).resolve().parents[1] / "src"


class FakeSummarizer(AISummarizerPort):
    def __init__(self, settings):
        self.settings = settings

    def summarize(self, text, mode):
        return "fake"

    def get_agent(self, mode):
        return None


class FakeChat(ChatPort):
    def __init__(self, settings):
        self.settings = settings

    async def stream(self, *a):
        yield "x"


@pytest.fixture
def fake_provider():
    providers.register_provider(providers.AIProvider("fake", FakeSummarizer, FakeChat))
    yield
    providers.unregister_provider("fake")


def test_settings_read_the_provider_from_use_provider_and_default_to_gemini():
    assert Settings().ai_provider == "gemini"
    assert Settings.from_env({}).ai_provider == "gemini"
    assert Settings.from_env({"USE_PROVIDER": "fake"}).ai_provider == "fake"


def test_gemini_is_built_with_its_own_key_and_model():
    s = Settings(ai_provider="gemini", providers={"gemini": ProviderConfig(api_key="k", model="m")})

    summarizer, chat = providers.create_summarizer(s), providers.create_chat(s)

    assert isinstance(summarizer, GeminiAISummarizer) and (summarizer.api_key, summarizer.model) == ("k", "m")
    assert isinstance(chat, GeminiChat) and (chat.api_key, chat.model) == ("k", "m")


def test_provider_name_is_case_and_space_insensitive():
    assert isinstance(providers.create_summarizer(Settings(ai_provider=" Gemini ")), GeminiAISummarizer)


def test_changing_only_the_setting_switches_the_provider(fake_provider):
    s = Settings(ai_provider="fake")

    assert isinstance(providers.create_summarizer(s), FakeSummarizer)
    assert isinstance(providers.create_chat(s), FakeChat)
    assert providers.create_summarizer(s).settings is s


def test_unknown_provider_fails_clearly_and_lists_the_available_ones():
    with pytest.raises(providers.UnknownProviderError) as exc:
        providers.create_summarizer(Settings(ai_provider="nope"))

    assert "nope" in str(exc.value) and "gemini" in str(exc.value)


def test_the_transcription_service_is_wired_with_the_chosen_provider(fake_provider, monkeypatch):
    # create_transcription_service() fills the job-status singleton; restore it afterwards.
    monkeypatch.setattr("backend.src.infrastructure.job_status._job_status_repo_instance", None)
    from backend.src.infrastructure.dependency_injection import create_transcription_service

    service = create_transcription_service(Settings(ai_provider="fake"))

    assert isinstance(service.summarizer, FakeSummarizer)


def test_only_the_gemini_package_and_the_registry_know_about_gemini():
    """Wiring and the web layer reach providers through the registry, never a vendor module."""
    allowed = SRC / "infrastructure" / "ai" / "gemini"
    offenders = []
    for path in SRC.rglob("*.py"):
        if allowed in path.parents or path.name in ("settings.py", "providers.py"):
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [a.name for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            if any("gemini" in n.lower() for n in names):
                offenders.append(str(path.relative_to(SRC)))
    assert offenders == []
