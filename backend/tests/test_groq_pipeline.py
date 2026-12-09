"""Groq pipeline performance: speech-sized transcode and parallel chunk transcription."""
import threading
from unittest.mock import Mock, patch

import pytest

from backend.src.domain.exceptions import TranscriptionError
from backend.src.infrastructure.transcription.groq_audio_transcriber import GroqAudioTranscriber


@pytest.fixture
def transcriber():
    return GroqAudioTranscriber(api_key="k")


def test_transcode_targets_whisper_native_format(transcriber, tmp_path):
    """Whisper works on 16 kHz mono: no point shipping 44.1 kHz / 128 kbps."""
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        (tmp_path / "x").write_bytes(b"")
        out = cmd[-1]
        open(out, "wb").write(b"a" * 100)
        return Mock(returncode=0, stdout="")

    with patch("subprocess.run", side_effect=fake_run):
        chunks, tmp_dir = transcriber._to_mp3_chunks(str(tmp_path / "in.webm"))
    cmd = calls[0]
    assert cmd[cmd.index("-ar") + 1] == "16000"
    assert cmd[cmd.index("-ac") + 1] == "1"
    assert cmd[cmd.index("-b:a") + 1] == "32k"
    assert len(chunks) == 1


def test_chunks_are_sent_in_parallel_but_joined_in_order(transcriber):
    barrier = threading.Barrier(2, timeout=5)  # sequential sending would never meet at the barrier

    def fake_send(path, name, ctype):
        barrier.wait()
        return f"text-{name}"

    with patch.object(transcriber, "_to_mp3_chunks", return_value=(["/t/a", "/t/b"], "/nonexistent")), \
         patch.object(transcriber, "_send_chunk", side_effect=fake_send), \
         patch("os.path.getsize", return_value=1):
        text, meta = transcriber.transcribe("/t/in.mp3")
    assert text == "text-chunk_000.mp3\ntext-chunk_001.mp3"
    assert meta["chunks"] == 2


def test_failure_in_any_chunk_fails_the_transcription(transcriber):
    def fake_send(path, name, ctype):
        if name.endswith("001.mp3"):
            raise TranscriptionError("boom")
        return "ok"

    with patch.object(transcriber, "_to_mp3_chunks", return_value=(["/t/a", "/t/b", "/t/c"], "/nonexistent")), \
         patch.object(transcriber, "_send_chunk", side_effect=fake_send), \
         patch("os.path.getsize", return_value=1):
        with pytest.raises(TranscriptionError):
            transcriber.transcribe("/t/in.mp3")
