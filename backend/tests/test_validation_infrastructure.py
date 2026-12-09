"""
Tests for validation infrastructure implementations.
"""
import pytest
from unittest.mock import patch, MagicMock
from backend.src.infrastructure.validation import FFmpegAudioValidator


class TestFFmpegAudioValidator:

    def test_init(self):
        validator = FFmpegAudioValidator()
        assert validator is not None

    @patch('subprocess.run')
    def test_validate_success(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"streams":[{"codec_type":"audio","codec_name":"mp3"}],"format":{"duration":"120.5"}}',
            stderr=""
        )
        validator = FFmpegAudioValidator()
        result = validator.validate("/path/to/audio.mp3")
        assert result.valid is True
        assert result.issues == []
        assert result.metadata is not None

    @patch('subprocess.run')
    def test_validate_ffprobe_failure(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="Invalid data"
        )
        validator = FFmpegAudioValidator()
        result = validator.validate("/path/to/audio.mp3")
        assert result.valid is False
        assert len(result.issues) > 0

    @patch('subprocess.run')
    def test_validate_timeout(self, mock_run):
        import subprocess
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="ffprobe", timeout=30)
        validator = FFmpegAudioValidator()
        result = validator.validate("/path/to/audio.mp3")
        assert result.valid is False
        assert any("timeout" in i.lower() or "Validation timeout" in i for i in result.issues)

    @patch('subprocess.run')
    def test_validate_ffmpeg_not_found(self, mock_run):
        mock_run.side_effect = FileNotFoundError("ffprobe not found")
        validator = FFmpegAudioValidator()
        result = validator.validate("/path/to/audio.mp3")
        assert result.valid is False
        assert any("FFmpeg" in i or "not found" in i.lower() for i in result.issues)

    @patch('subprocess.run')
    def test_validate_no_streams(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"streams":[],"format":{"duration":"10.0"}}',
            stderr=""
        )
        validator = FFmpegAudioValidator()
        result = validator.validate("/path/to/audio.mp3")
        assert result.valid is False
        assert any("stream" in i.lower() for i in result.issues)


    @patch('subprocess.run')
    def test_validate_video_only_file_has_no_audio_stream(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"streams":[{"codec_type":"video","codec_name":"h264"}],"format":{"duration":"10"}}',
            stderr="",
        )
        result = FFmpegAudioValidator().validate("/path/to/video.mp4")
        assert result.valid is False
        assert any("audio" in i.lower() for i in result.issues)

    @patch('subprocess.run')
    def test_validate_warns_on_long_audio(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"streams":[{"codec_type":"audio","codec_name":"mp3"}],"format":{"duration":"7200"}}',
            stderr="",
        )
        result = FFmpegAudioValidator().validate("/path/to/audio.mp3")
        assert result.valid is True
        assert any("longer than 1 hour" in w for w in result.warnings)

    @patch('subprocess.run')
    def test_validate_requests_json_output(self, mock_run):
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="x")
        FFmpegAudioValidator().validate("/path/to/audio.mp3")
        assert "json" in mock_run.call_args[0][0]
