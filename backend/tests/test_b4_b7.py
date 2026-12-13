"""B7: filename via pathlib. B4: Groq failures raise TranscriptionError."""
from unittest.mock import Mock, patch

import pytest

from backend.src.application.use_cases import ProcessAudioUseCase
from backend.src.domain.exceptions import TranscriptionError
from backend.src.infrastructure.transcription.whisper_api_transcriber import WhisperApiTranscriber


def test_audio_filename_is_taken_with_pathlib():
    service = Mock()
    service.process_audio.return_value = Mock(success=True, job_id="j", transcription_text="t", summary_output="s", mode="m")
    ProcessAudioUseCase(service).execute(audio_path="/data/audios/reunion.mp3", mode="m")
    assert service.process_audio.call_args[0][0].audio_filename == "reunion.mp3"


@pytest.fixture
def transcriber():
    return WhisperApiTranscriber(api_key="k")


def test_http_error_raises_transcription_error(transcriber, tmp_path):
    f = tmp_path / "c.mp3"
    f.write_bytes(b"x")
    with patch("requests.post", return_value=Mock(status_code=500, text="boom", headers={})):
        with pytest.raises(TranscriptionError):
            transcriber._send_chunk(str(f), "c.mp3", "audio/mpeg")


def test_persistent_rate_limit_raises_transcription_error(transcriber, tmp_path):
    f = tmp_path / "c.mp3"
    f.write_bytes(b"x")
    with patch("requests.post", return_value=Mock(status_code=429, text="", headers={"Retry-After": "0"})), \
         patch("time.sleep"):
        with pytest.raises(TranscriptionError):
            transcriber._send_chunk(str(f), "c.mp3", "audio/mpeg")
