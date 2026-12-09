"""
FFmpeg-based audio validator implementation.
"""

import json
import subprocess
from pathlib import Path

from backend.src.domain.entities import ValidationResult
from backend.src.domain.ports import AudioValidatorPort

PROBE_TIMEOUT_SECONDS = 30
LONG_AUDIO_SECONDS = 3600
MAX_FILE_BYTES = 500 * 1024 * 1024
MIN_FILE_BYTES = 1024
KNOWN_CODECS = {"mp3", "wav", "webm", "m4a", "ogg", "flac"}


class FFmpegAudioValidator(AudioValidatorPort):
    """FFmpeg-based audio file validator."""

    def validate(self, file_path: str) -> ValidationResult:
        """Validate audio file using ffprobe."""
        try:
            probe = self._probe(file_path)
        except subprocess.TimeoutExpired:
            return ValidationResult(issues=["Validation timeout"], error="FFprobe timed out")
        except FileNotFoundError:
            return ValidationResult(issues=["FFmpeg not found"], error="FFmpeg/FFprobe is not installed")
        except Exception as e:
            return ValidationResult(issues=["Validation error"], error=str(e))

        if isinstance(probe, ValidationResult):
            return probe

        audio_streams = [s for s in probe.get("streams", []) if s.get("codec_type") == "audio"]
        duration = probe.get("format", {}).get("duration")
        codec = audio_streams[0].get("codec_name") if audio_streams else None
        file_size = self._file_size(file_path)

        issues, warnings = [], []
        if not audio_streams:
            issues.append("No audio streams found")
        if self._seconds(duration) > LONG_AUDIO_SECONDS:
            warnings.append("Audio is longer than 1 hour")
        if codec and codec not in KNOWN_CODECS:
            warnings.append(f"Unusual codec: {codec}")
        if file_size is not None:
            if file_size > MAX_FILE_BYTES:
                warnings.append("File is larger than 500MB")
            elif file_size < MIN_FILE_BYTES:
                issues.append("File is too small")

        return ValidationResult(
            issues=issues,
            warnings=warnings,
            metadata={
                "duration": duration,
                "codec": codec,
                "streams": len(audio_streams),
                "file_size": file_size,
            },
        )

    @staticmethod
    def _probe(file_path: str):
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", file_path],
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT_SECONDS,
        )
        if result.returncode != 0:
            return ValidationResult(issues=["FFmpeg validation failed"], error=result.stderr)
        return json.loads(result.stdout or "{}")

    @staticmethod
    def _seconds(duration) -> float:
        try:
            return float(duration)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _file_size(file_path: str):
        path = Path(file_path)
        return path.stat().st_size if path.exists() else None
