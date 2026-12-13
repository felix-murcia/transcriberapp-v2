"""
Groq API-based audio transcriber implementation.
Handles large files by splitting into chunks using local ffmpeg.
"""

import logging
import os
import math
import json
import time
import shutil
import tempfile
import subprocess
import requests
from concurrent.futures import ThreadPoolExecutor

from backend.src.domain.exceptions import TranscriptionError
from backend.src.domain.job_files import safe_part
from backend.src.domain.ports import AudioTranscriberPort
from backend.src.domain.speakers import TimedText

logger = logging.getLogger(__name__)

MAX_GROQ_MB = 22  # stay under Groq's 25MB hard limit
# Whisper resamples to 16 kHz mono internally, so that is all we need to ship (~14 MB/hour at 32 kbps).
SAMPLE_RATE = "16000"
BITRATE = "32k"
MAX_PARALLEL_CHUNKS = 3


# Fixed here on purpose (not GROQ_TIMEOUT): a 70 MB audio takes minutes to transcribe.
REQUEST_TIMEOUT_S = 300


class GroqAudioTranscriber(AudioTranscriberPort):
    """Groq API-based audio transcriber with chunked support for large files."""

    def __init__(self, api_key: str = "", model: str = "whisper-large-v3", language: str = "es",
                 api_url: str = "https://api.groq.com/openai/v1/audio/transcriptions"):
        self.api_key = api_key
        self.model = model
        self.base_url = api_url
        self.language = language

    # ── internal helpers ────────────────────────────────────────────────────

    def _to_mp3_chunks(self, audio_path: str) -> tuple[list[str], str]:
        """Convert audio to 16 kHz mono 32 kbps MP3 and split if > MAX_GROQ_MB.

        Returns (chunk_paths, temp_dir). Caller must delete temp_dir when done.
        """
        # The stored audio is named after the job id, so its stem tags every temporary file of the job.
        tag = safe_part(os.path.splitext(os.path.basename(audio_path))[0], "audio")
        tmp_dir = tempfile.mkdtemp(prefix=f"{tag}-groq-")
        full_mp3 = os.path.join(tmp_dir, f"{tag}-full.mp3")

        subprocess.run(
            ["ffmpeg", "-y", "-i", audio_path,
             "-vn", "-ar", SAMPLE_RATE, "-ac", "1", "-b:a", BITRATE, full_mp3],
            capture_output=True, timeout=600, check=True
        )

        mp3_size = os.path.getsize(full_mp3)
        max_bytes = MAX_GROQ_MB * 1024 * 1024

        if mp3_size <= max_bytes:
            return [full_mp3], tmp_dir

        # Get duration
        probe = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", full_mp3],
            capture_output=True, text=True, timeout=30, check=True
        )
        duration_s = float(json.loads(probe.stdout)["format"]["duration"])

        n_chunks = math.ceil(mp3_size / max_bytes)
        segment_s = math.ceil(duration_s / n_chunks)

        pattern = os.path.join(tmp_dir, f"{tag}-chunk-%03d.mp3")
        subprocess.run(
            ["ffmpeg", "-y", "-i", full_mp3,
             "-f", "segment", "-segment_time", str(segment_s),
             "-c", "copy", "-reset_timestamps", "1", pattern],
            capture_output=True, timeout=600, check=True
        )

        chunks = sorted(
            [os.path.join(tmp_dir, f) for f in os.listdir(tmp_dir) if f.startswith(f"{tag}-chunk-")]
        )
        return chunks, tmp_dir

    def _send_chunk(self, path: str, filename: str, content_type: str) -> dict:
        """Send one audio file to Groq with retry on 429; returns ``{"text", "segments"}`` (times relative to the file)."""
        max_retries = 5
        for attempt in range(1, max_retries + 1):
            with open(path, "rb") as f:
                resp = requests.post(
                    self.base_url,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    files={"file": (filename, f, content_type)},
                    data={"model": self.model, "response_format": "verbose_json", "language": self.language},
                    timeout=REQUEST_TIMEOUT_S,
                )
            logger.info(f"[GROQ] chunk={filename} attempt={attempt} status={resp.status_code}")
            if resp.status_code == 429:
                wait = int(resp.headers.get("Retry-After", 30 * attempt))
                logger.warning(f"[GROQ] rate limited, waiting {wait}s")
                if attempt < max_retries:
                    time.sleep(wait)
                    continue
            if resp.status_code != 200:
                logger.error(f"[Groq API Error] HTTP {resp.status_code}: {resp.text[:300]}")
                raise TranscriptionError("Error interno al transcribir el audio. Por favor, verifica la configuración de Groq o intenta más tarde.")
            body = resp.json()
            text = body.get("text", "").strip()
            segments = [
                {"start": float(sg.get("start", 0)), "end": float(sg.get("end", 0)), "text": str(sg.get("text", "")).strip()}
                for sg in body.get("segments") or []
            ]
            logger.info(f"[GROQ] got {len(text)} chars, {len(segments)} segments")
            return {"text": text, "segments": segments}
        raise TranscriptionError("Groq rate limit persists after max retries")

    @staticmethod
    def _chunk_duration(path: str) -> float:
        probe = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", path],
            capture_output=True, text=True, timeout=30, check=True,
        )
        return float(json.loads(probe.stdout)["format"]["duration"])

    def _timeline(self, chunks: list, replies: list) -> list:
        """Segments of every chunk on the timeline of the whole audio (best effort: [] if durations are unknown)."""
        segments, offset = [], 0.0
        try:
            for i, reply in enumerate(replies):
                segments += [TimedText(sg["start"] + offset, sg["end"] + offset, sg["text"]) for sg in reply["segments"]]
                if i < len(chunks) - 1:
                    offset += self._chunk_duration(chunks[i])
        except Exception as exc:
            logger.warning(f"[GROQ] sin marcas de tiempo globales: {exc}")
            return []
        return segments

    # ── public interface ────────────────────────────────────────────────────

    def transcribe(self, audio_path: str) -> tuple[str, dict]:
        """Transcribe audio file using Groq API, chunking if necessary."""
        if not self.api_key:
            raise RuntimeError("GROQ_API_KEY not set")

        file_size = os.path.getsize(audio_path)
        logger.info(f"[GROQ] transcribing {audio_path} ({file_size / 1024 / 1024:.1f} MB)")

        tmp_dir = None
        try:
            # Always convert+chunk so we control format and size
            chunks, tmp_dir = self._to_mp3_chunks(audio_path)
            logger.info(f"[GROQ] split into {len(chunks)} chunk(s)")

            tag = safe_part(os.path.splitext(os.path.basename(audio_path))[0], "audio")

            def send(indexed):
                i, chunk = indexed
                return self._send_chunk(chunk, f"{tag}-chunk-{i:03d}.mp3", "audio/mpeg")

            # map() keeps the input order, so the joined text follows the audio timeline.
            with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_CHUNKS, len(chunks))) as pool:
                replies = list(pool.map(send, enumerate(chunks)))

            full_text = "\n".join(r["text"] for r in replies if r["text"])
            return full_text, {"model": self.model, "chunks": len(chunks), "segments": self._timeline(chunks, replies)}

        finally:
            if tmp_dir and os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir, ignore_errors=True)
