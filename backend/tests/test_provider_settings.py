"""Los parámetros de cada proveedor se leen de las variables estándar de ai-keys.env."""
import json
from unittest.mock import Mock, patch

import pytest

from backend.src.infrastructure.ai import providers
from backend.src.infrastructure.ai.gemini import GeminiAISummarizer, GeminiChat
from backend.src.infrastructure.settings import ProviderConfig, Settings

GEMINI_ENV = {
    "GEMINI_API_KEY": "k", "GEMINI_API_URL": "https://example.test/v1beta/openai/chat/completions", "GEMINI_MODEL": "gemini-x",
    "GEMINI_TEMPERATURE": "0.7", "GEMINI_TOP_P": "0.5",
    "GEMINI_RESPONSE_FORMAT": "text",
}
OK = {"candidates": [{"content": {"parts": [{"text": "r"}]}}]}


def test_ai_provider_has_priority_over_use_provider():
    assert Settings.from_env({"AI_PROVIDER": "kilo", "USE_PROVIDER": "gemini"}).ai_provider == "kilo"


def test_blank_variables_fall_through_as_in_the_example_template():
    assert Settings.from_env({"AI_PROVIDER": "", "USE_PROVIDER": "groq"}).ai_provider == "groq"
    assert Settings.from_env({"AI_PROVIDER": " ", "USE_PROVIDER": ""}).ai_provider == "gemini"


def test_provider_block_is_parsed_with_types():
    cfg = Settings.from_env(GEMINI_ENV).provider("gemini")

    assert cfg == ProviderConfig(
        api_key="k", api_url="https://example.test/v1beta/openai/chat/completions", model="gemini-x",
        top_p=0.5, response_format=None,
    )


def test_blank_values_of_the_template_mean_not_set():
    blanks = {k: "" for k in GEMINI_ENV}

    assert Settings.from_env(blanks).provider("gemini") == ProviderConfig()


def test_each_provider_reads_its_own_prefix():
    s = Settings.from_env({"KILOCODE_MODEL": "kilo-m", "NVIDIA_MODEL": "nv-m", "GEMINI_MODEL": "g-m"})

    assert (s.provider("kilo").model, s.provider("nvidia").model, s.provider("gemini").model) == ("kilo-m", "nv-m", "g-m")


def test_legacy_use_model_is_no_longer_read():
    assert Settings.from_env({"USE_MODEL": "old"}).provider("gemini").model is None


def test_a_non_numeric_value_names_the_offending_variable():
    with pytest.raises(ValueError, match="GEMINI_TOP_P"):
        Settings.from_env({"GEMINI_TOP_P": "alto"})


def test_unknown_provider_has_an_empty_config():
    assert Settings().provider("nope") == ProviderConfig()


def test_gemini_summarizer_honours_the_provider_block():
    settings = Settings.from_env(GEMINI_ENV)
    with patch("requests.post", return_value=Mock(status_code=200, json=lambda: OK)) as post:
        providers.create_summarizer(settings).summarize("hola", "resumen")

    call = post.call_args
    gen = json.loads(call.kwargs["data"])["generationConfig"]
    assert (gen["maxOutputTokens"], gen["temperature"], gen["topP"]) == (8192, 0.3, 0.5)
    assert call.kwargs["timeout"] == 120
    assert call.args[0] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-x:generateContent"


def test_gemini_chat_honours_the_provider_block():
    chat = providers.create_chat(Settings.from_env(GEMINI_ENV))

    assert isinstance(chat, GeminiChat)
    assert (chat.model, chat.timeout, chat.max_tokens, chat.temperature) == ("gemini-x", 60, 4096, 0.4)


def test_defaults_apply_when_the_block_is_empty():
    s = providers.create_summarizer(Settings.from_env({"GEMINI_API_KEY": "k"}))
    c = providers.create_chat(Settings.from_env({"GEMINI_API_KEY": "k"}))

    assert isinstance(s, GeminiAISummarizer) and s.model == "gemini-2.5-flash-lite"
    assert (s.max_tokens, s.temperature, s.timeout) == (8192, 0.3, 120)
    assert (c.max_tokens, c.temperature, c.timeout) == (4096, 0.4, 60)


def test_an_openai_compatible_api_url_does_not_break_the_native_gemini_endpoint():
    """ai-keys.env's GEMINI_API_URL points at the OpenAI-compatible endpoint; the native adapter must not build on it."""
    env = {"GEMINI_API_KEY": "k", "GEMINI_MODEL": "m",
           "GEMINI_API_URL": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"}
    with patch("requests.post", return_value=Mock(status_code=200, json=lambda: OK)) as post:
        providers.create_summarizer(Settings.from_env(env)).summarize("hola", "resumen")

    assert post.call_args.args[0] == "https://generativelanguage.googleapis.com/v1beta/models/m:generateContent"


@pytest.mark.parametrize("prefix", ["GEMINI", "GROQ", "OPENROUTER", "NVIDIA", "OPENCODE", "KILOCODE"])
def test_timeouts_and_max_tokens_are_fixed_by_the_application_for_every_provider(prefix):
    """Ni se usan ni un valor inválido puede romper el arranque (tampoco la temperatura)."""
    s = Settings.from_env({f"{prefix}_TIMEOUT": "no-es-un-número", f"{prefix}_MAX_TOKENS": "4096",
                           f"{prefix}_TEMPERATURE": "templado"})

    assert not hasattr(s.provider(prefix.lower().replace("kilocode", "kilo")), "timeout")
    assert not hasattr(s.provider(prefix.lower().replace("kilocode", "kilo")), "max_tokens")
    assert not hasattr(s.provider(prefix.lower().replace("kilocode", "kilo")), "temperature")


def test_gemini_response_format_is_never_read():
    assert Settings.from_env({"GEMINI_RESPONSE_FORMAT": '{"type": "json_object"}'}).provider("gemini").response_format is None


def test_the_fixed_values_are_named_constants_of_the_adapters():
    from backend.src.infrastructure.transcription import groq_audio_transcriber as groq
    assert groq.REQUEST_TIMEOUT_S == 300
