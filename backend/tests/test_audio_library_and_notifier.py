"""Adapters for the audio library and the email notifier ports (C3)."""
from unittest.mock import patch

from backend.src.infrastructure.email.system_email_sender import SystemEmailNotifier
from backend.src.infrastructure.storage.audio_library import LocalAudioLibrary


def test_library_finds_audio_by_name_trying_known_extensions(tmp_path):
    (tmp_path / "reunion.m4a").write_bytes(b"x")
    library = LocalAudioLibrary(tmp_path)
    assert library.find("reunion") == str(tmp_path / "reunion.m4a")
    assert library.find("otra") is None


def test_library_delete_removes_the_file(tmp_path):
    f = tmp_path / "a.mp3"
    f.write_bytes(b"x")
    LocalAudioLibrary(tmp_path).delete(str(f))
    assert not f.exists()


def test_notifier_delegates_to_the_mail_command():
    with patch("backend.src.infrastructure.email.system_email_sender.subprocess.run") as run:
        SystemEmailNotifier().send_result(recipient="a@x.com", transcription="T", summary="S", mode="resumen", job_id="j")
    assert run.call_args[0][0][-1] == "a@x.com"


def test_library_save_writes_the_bytes_and_returns_the_path(tmp_path):
    path = LocalAudioLibrary(tmp_path / "new").save("j1", ".mp3", b"abc")
    assert path == str(tmp_path / "new" / "j1.mp3")
    assert (tmp_path / "new" / "j1.mp3").read_bytes() == b"abc"
