"""M1: configuration is read once into Settings and injected. M5: summary modes are a domain Enum."""
import pytest

from backend.src.domain.modes import SummaryMode
from backend.src.infrastructure.ai import prompts
from backend.src.infrastructure.settings import Settings


def test_summary_modes_enum_matches_prompts_and_labels():
    values = {m.value for m in SummaryMode}
    assert values == set(prompts.SUMMARY_MODES) == set(prompts.MODE_LABELS)


def test_enum_parses_known_modes_and_rejects_unknown():
    assert SummaryMode.parse("tecnico") is SummaryMode.TECNICO
    with pytest.raises(ValueError):
        SummaryMode.parse("inventado")


def test_upload_service_accepts_exactly_the_enum_modes():
    from backend.src.application.uploads import VALID_MODES
    assert set(VALID_MODES) == {m.value for m in SummaryMode}


def test_settings_defaults():
    s = Settings.from_env({})
    assert (s.gemini_model, s.groq_model, s.language) == ("gemini-2.5-flash-lite", "whisper-large-v3", "es")
    assert (s.max_upload_mb, s.max_chunk_mb, s.app_base_dir) == (500, 8, "/app")
    assert s.gemini_api_key == "" and s.uploads_temp_dir == "/tmp/audios_chunks"


def test_settings_read_from_the_given_mapping():
    s = Settings.from_env({"GEMINI_API_KEY": "g", "GROQ_API_KEY": "q", "USE_MODEL": "m", "LANGUAGE": "en",
                           "MAX_UPLOAD_MB": "1.5", "UPLOADS_TEMP_DIR": "/x", "APP_BASE_DIR": "/b"})
    assert (s.gemini_api_key, s.groq_api_key, s.gemini_model, s.language) == ("g", "q", "m", "en")
    assert (s.max_upload_mb, s.uploads_temp_dir, s.app_base_dir) == (1.5, "/x", "/b")
    assert s.max_upload_bytes == int(1.5 * 1024 * 1024)


def test_service_is_built_from_injected_settings():
    from backend.src.infrastructure.dependency_injection import create_transcription_service
    s = Settings.from_env({"GEMINI_API_KEY": "g", "GROQ_API_KEY": "q", "USE_MODEL": "m", "GROQ_TTS_MODEL": "w",
                           "LANGUAGE": "fr", "APP_BASE_DIR": "/b"})
    service = create_transcription_service(s)
    assert (service.summarizer.api_key, service.summarizer.model) == ("g", "m")
    assert (service.transcriber.api_key, service.transcriber.model, service.transcriber.language) == ("q", "w", "fr")
    assert str(service.formatter.base_dir) == "/b"


def test_adapters_no_longer_read_the_environment(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "from-env")
    monkeypatch.setenv("GROQ_API_KEY", "from-env")
    from backend.src.infrastructure.ai import GeminiAISummarizer
    from backend.src.infrastructure.transcription import GroqAudioTranscriber
    assert GeminiAISummarizer().api_key == "" and GroqAudioTranscriber().api_key == ""
