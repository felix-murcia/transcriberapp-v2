"""The transcription engine is chosen by STT_PROVIDER: Groq (default) or a local Whisper server."""
from unittest.mock import Mock, mock_open, patch

import pytest

from backend.src.domain.exceptions import TranscriptionError
from backend.src.infrastructure.settings import Settings
from backend.src.infrastructure.transcription import providers

LOCAL_URL = "http://whisper.local:8081/v1/audio/transcriptions"


def build(**env):
    return providers.build_transcriber(Settings.from_env(env))


def post_chunk(transcriber, status=200):
    resp = Mock(status_code=status, headers={}, text="boom")
    resp.json.return_value = {"text": "hola", "segments": []}
    with patch("requests.post", return_value=resp) as post, patch("builtins.open", mock_open()):
        transcriber._send_chunk("/t/a.mp3", "a.mp3", "audio/mpeg")
    return post.call_args


def test_groq_is_the_default_provider():
    call = post_chunk(build(GROQ_API_KEY="gk"))
    assert call.args[0] == "https://api.groq.com/openai/v1/audio/transcriptions"
    assert call.kwargs["headers"] == {"Authorization": "Bearer gk"}
    assert call.kwargs["data"]["model"] == "whisper-large-v3"


def test_local_provider_uses_its_own_url_and_model_without_authorization():
    call = post_chunk(build(STT_PROVIDER="local", LOCAL_STT_URL=LOCAL_URL, LOCAL_STT_MODEL="small", GROQ_API_KEY="gk"))
    assert call.args[0] == LOCAL_URL
    assert call.kwargs["headers"] == {}  # the Groq key is never sent to another server
    assert call.kwargs["data"] == {"model": "small", "response_format": "verbose_json", "language": "es"}


def test_local_provider_sends_its_key_when_it_has_one():
    call = post_chunk(build(STT_PROVIDER="local", LOCAL_STT_URL=LOCAL_URL, LOCAL_STT_API_KEY="lk"))
    assert call.kwargs["headers"] == {"Authorization": "Bearer lk"}


def test_local_server_gets_one_chunk_at_a_time():
    """A single GPU serves the local model: parallel requests would only compete for it."""
    assert build(STT_PROVIDER="local", LOCAL_STT_URL=LOCAL_URL).max_parallel == 1
    assert build(GROQ_API_KEY="gk").max_parallel == 3


def test_local_provider_without_url_fails_at_startup():
    with pytest.raises(ValueError, match="LOCAL_STT_URL"):
        build(STT_PROVIDER="local")


def test_unknown_provider_fails_listing_the_available_ones():
    with pytest.raises(ValueError, match="groq, local"):
        build(STT_PROVIDER="nope")


def test_errors_name_the_provider_that_failed():
    with pytest.raises(TranscriptionError, match="local"):
        post_chunk(build(STT_PROVIDER="local", LOCAL_STT_URL=LOCAL_URL), status=500)


def test_groq_without_key_still_refuses_to_transcribe():
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        build().transcribe("/t/in.mp3")


def test_the_service_is_wired_with_the_configured_provider():
    from backend.src.infrastructure import dependency_injection as di

    settings = Settings.from_env({"STT_PROVIDER": "local", "LOCAL_STT_URL": LOCAL_URL, "GEMINI_API_KEY": "k"})
    assert di.create_transcription_service(settings).transcriber.url == LOCAL_URL


def test_an_unreachable_server_raises_a_transcription_error_naming_the_provider():
    import requests

    transcriber = build(STT_PROVIDER="local", LOCAL_STT_URL=LOCAL_URL)
    with patch("requests.post", side_effect=requests.ConnectionError("refused")), patch("builtins.open", mock_open()):
        with pytest.raises(TranscriptionError, match="local"):
            transcriber._send_chunk("/t/a.mp3", "a.mp3", "audio/mpeg")


def test_local_server_is_given_twenty_minutes_per_request_and_groq_five():
    """A local GPU runs long meetings at a few times realtime: 300 s cut off audios of ~35 minutes."""
    assert post_chunk(build(STT_PROVIDER="local", LOCAL_STT_URL=LOCAL_URL)).kwargs["timeout"] == 1200
    assert post_chunk(build(GROQ_API_KEY="gk")).kwargs["timeout"] == 300
