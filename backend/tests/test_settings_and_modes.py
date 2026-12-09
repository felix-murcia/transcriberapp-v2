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
    assert (s.groq_model, s.language) == ("whisper-large-v3", "es")
    assert (s.max_upload_mb, s.max_chunk_mb, s.app_base_dir) == (500, 8, "/app")
    assert s.provider("gemini").api_key == "" and s.uploads_temp_dir == "/tmp/audios_chunks"


def test_settings_read_from_the_given_mapping():
    s = Settings.from_env({"GEMINI_API_KEY": "g", "GROQ_API_KEY": "q", "GEMINI_MODEL": "m", "LANGUAGE": "en",
                           "MAX_UPLOAD_MB": "1.5", "UPLOADS_TEMP_DIR": "/x", "APP_BASE_DIR": "/b"})
    assert (s.provider("gemini").api_key, s.groq_api_key, s.provider("gemini").model, s.language) == ("g", "q", "m", "en")
    assert (s.max_upload_mb, s.uploads_temp_dir, s.app_base_dir) == (1.5, "/x", "/b")
    assert s.max_upload_bytes == int(1.5 * 1024 * 1024)


def test_service_is_built_from_injected_settings():
    from backend.src.infrastructure.dependency_injection import create_transcription_service
    s = Settings.from_env({"GEMINI_API_KEY": "g", "GROQ_API_KEY": "q", "GEMINI_MODEL": "m", "GROQ_TTS_MODEL": "w",
                           "LANGUAGE": "fr", "APP_BASE_DIR": "/b"})
    service = create_transcription_service(s)
    assert (service.summarizer.api_key, service.summarizer.model) == ("g", "m")
    assert (service.transcriber.api_key, service.transcriber.model, service.transcriber.language) == ("q", "w", "fr")
    assert str(service.formatter.base_dir) == "/b"


def test_adapters_no_longer_read_the_environment(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "from-env")
    monkeypatch.setenv("GROQ_API_KEY", "from-env")
    from backend.src.infrastructure.ai.gemini import GeminiAISummarizer
    from backend.src.infrastructure.transcription import GroqAudioTranscriber
    assert GeminiAISummarizer().api_key == "" and GroqAudioTranscriber().api_key == ""


# --- remaining configuration moved into Settings ---
def test_database_url_precedence_and_default():
    assert Settings.from_env({}).database_url == "sqlite:///./local.db"
    assert Settings.from_env({"DATABASE_URL": "d"}).database_url == "d"
    assert Settings.from_env({"DATABASE_URL": "d", "POSTGRES_URL": "p"}).database_url == "p"


def test_sql_job_status_only_in_production_or_with_database_url():
    assert Settings.from_env({}).use_sql_job_status is False
    assert Settings.from_env({"DATABASE_URL": "d"}).use_sql_job_status is True
    assert Settings.from_env({"ENVIRONMENT": "production"}).use_sql_job_status is True
    assert Settings.from_env({"POSTGRES_URL": "p"}).use_sql_job_status is False


def test_cors_origins_are_parsed_trimmed_and_blank_ignored():
    assert Settings.from_env({}).cors_allowed_origins == ()
    s = Settings.from_env({"CORS_ALLOWED_ORIGINS": " https://a , ,https://b "})
    assert s.cors_allowed_origins == ("https://a", "https://b")


def test_log_level_and_session_secret():
    s = Settings.from_env({"LOG_LEVEL": "DEBUG", "SESSION_SECRET": "x"})
    assert (s.log_level, s.session_secret) == ("DEBUG", "x")
    assert (Settings.from_env({}).log_level, Settings.from_env({}).session_secret) == ("INFO", "")


def test_oauth_settings_defaults_and_trailing_slash():
    d = Settings.from_env({})
    assert (d.oauth2_url, d.oauth2_internal_url, d.oauth2_client_id) == ("http://localhost:8080",) * 2 + ("transcriberapp",)
    assert (d.oauth2_token_endpoint, d.oauth2_userinfo_endpoint) == ("/oauth2/token", "/userinfo")
    assert d.oauth2_redirect_uri == "http://localhost:8002/oauth/callback"
    s = Settings.from_env({"PUBLIC_OAUTH2_URL": "https://sso/", "OAUTH2_URL": "http://sso:8080/", "OAUTH2_CLIENT_SECRET": "s"})
    assert (s.oauth2_url, s.oauth2_internal_url, s.oauth2_client_secret) == ("https://sso", "http://sso:8080", "s")


def test_no_module_outside_settings_reads_the_environment():
    import ast
    from pathlib import Path
    src = Path(__file__).resolve().parents[1] / "src"
    offenders = []
    for f in src.rglob("*.py"):
        if f.name == "settings.py":
            continue
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os" \
                    and node.attr in {"getenv", "environ"}:
                offenders.append(str(f.relative_to(src)))
    assert offenders == []


# --- URL de transcripción de Groq (GROQ_API_URL_TTS) ---
GROQ_DEFAULT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"


def test_groq_transcription_url_defaults_and_ignores_blank_values():
    assert Settings.from_env({}).groq_transcription_url == GROQ_DEFAULT_URL
    assert Settings.from_env({"GROQ_API_URL_TTS": ""}).groq_transcription_url == GROQ_DEFAULT_URL


def test_groq_transcription_url_is_read_from_groq_api_url_tts():
    assert Settings.from_env({"GROQ_API_URL_TTS": "https://g.test/audio/transcriptions"}).groq_transcription_url == "https://g.test/audio/transcriptions"


def test_groq_chat_url_and_timeout_do_not_affect_transcription():
    """GROQ_API_URL is the chat endpoint and GROQ_TIMEOUT is for LLM calls: large audios need the long timeout."""
    s = Settings.from_env({"GROQ_API_URL": "https://g.test/chat/completions", "GROQ_TIMEOUT": "45"})
    assert s.groq_transcription_url == GROQ_DEFAULT_URL


def test_transcriber_is_built_with_the_configured_url():
    from backend.src.infrastructure.dependency_injection import create_transcription_service
    s = Settings.from_env({"GROQ_API_URL_TTS": "https://g.test/audio/transcriptions", "GROQ_API_KEY": "q"})
    assert create_transcription_service(s).transcriber.base_url == "https://g.test/audio/transcriptions"
