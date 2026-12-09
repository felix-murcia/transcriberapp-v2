"""AudioFile is an immutable value object (M7)."""
import dataclasses

import pytest

from backend.src.domain.entities import AudioFile


def test_audio_file_is_immutable():
    audio = AudioFile(path="/a.mp3", filename="a.mp3", size_bytes=1, extension=".mp3")
    with pytest.raises(dataclasses.FrozenInstanceError):
        audio.filename = "b.mp3"


def test_audio_file_defaults_do_not_share_state():
    a = AudioFile(path="/a", filename="a", size_bytes=1, extension=".mp3")
    b = AudioFile(path="/b", filename="b", size_bytes=1, extension=".mp3")
    assert a.validation_issues == () and b.validation_issues == ()
    assert a.validation_warnings == ()
