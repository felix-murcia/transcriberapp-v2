"""Groq pipeline performance: speech-sized transcode and parallel chunk transcription."""
import threading
from unittest.mock import Mock, mock_open, patch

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
        return {"text": f"text-{name}", "segments": []}

    with patch.object(transcriber, "_to_mp3_chunks", return_value=(["/t/a", "/t/b"], "/nonexistent")), \
         patch.object(transcriber, "_send_chunk", side_effect=fake_send), \
         patch("os.path.getsize", return_value=1):
        text, meta = transcriber.transcribe("/t/in.mp3")
    assert text == "text-in-chunk-000.mp3\ntext-in-chunk-001.mp3"
    assert meta["chunks"] == 2


def test_failure_in_any_chunk_fails_the_transcription(transcriber):
    def fake_send(path, name, ctype):
        if name.endswith("001.mp3"):
            raise TranscriptionError("boom")
        return {"text": "ok", "segments": []}

    with patch.object(transcriber, "_to_mp3_chunks", return_value=(["/t/a", "/t/b", "/t/c"], "/nonexistent")), \
         patch.object(transcriber, "_send_chunk", side_effect=fake_send), \
         patch("os.path.getsize", return_value=1):
        with pytest.raises(TranscriptionError):
            transcriber.transcribe("/t/in.mp3")


def test_intermediate_files_are_named_after_the_audio_which_is_the_job_id(transcriber, tmp_path):
    """The stored audio is <job_id>.<ext>, so its stem tags every temporary file of the job."""
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd[-1])
        open(cmd[-1], "wb").write(b"a" * 100)
        return Mock(returncode=0, stdout="")

    with patch("subprocess.run", side_effect=fake_run):
        chunks, tmp_dir = transcriber._to_mp3_chunks(str(tmp_path / "job-123.mp3"))
    import os
    assert os.path.basename(tmp_dir).startswith("job-123-groq-")
    assert os.path.basename(seen[0]) == "job-123-full.mp3"
    shutil_rmtree(tmp_dir)


def shutil_rmtree(path):
    import shutil
    shutil.rmtree(path, ignore_errors=True)


def test_timed_segments_are_returned_shifted_by_the_duration_of_previous_chunks(transcriber):
    replies = {
        "in-chunk-000.mp3": {"text": "a b", "segments": [{"start": 0.0, "end": 2.0, "text": "a"}, {"start": 2.0, "end": 4.0, "text": "b"}]},
        "in-chunk-001.mp3": {"text": "c", "segments": [{"start": 0.5, "end": 1.5, "text": "c"}]},
    }
    with patch.object(transcriber, "_to_mp3_chunks", return_value=(["/t/a", "/t/b"], "/nonexistent")), \
         patch.object(transcriber, "_send_chunk", side_effect=lambda p, name, c: replies[name]), \
         patch.object(transcriber, "_chunk_duration", return_value=600.0), \
         patch("os.path.getsize", return_value=1):
        text, meta = transcriber.transcribe("/t/in.mp3")
    assert text == "a b\nc"
    assert meta["segments"] == [
        {"start": 0.0, "end": 2.0, "text": "a"}, {"start": 2.0, "end": 4.0, "text": "b"},
        {"start": 600.5, "end": 601.5, "text": "c"},
    ]


def test_requests_ask_for_verbose_json_to_get_segment_times(transcriber):
    resp = Mock(status_code=200, headers={})
    resp.json.return_value = {"text": " hola ", "segments": [{"start": 0, "end": 1, "text": " hola ", "avg_logprob": -0.1}]}
    with patch("requests.post", return_value=resp) as post, patch("builtins.open", mock_open()):
        out = transcriber._send_chunk("/t/a.mp3", "a.mp3", "audio/mpeg")
    assert post.call_args.kwargs["data"]["response_format"] == "verbose_json"
    assert out == {"text": "hola", "segments": [{"start": 0.0, "end": 1.0, "text": "hola"}]}
