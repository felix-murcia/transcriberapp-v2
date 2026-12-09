"""Application configuration, read once from the environment and injected into adapters."""
import os
from dataclasses import dataclass
from typing import Mapping, Optional

MB = 1024 * 1024


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "whisper-large-v3"
    language: str = "es"
    app_base_dir: str = "/app"
    uploads_temp_dir: str = "/tmp/audios_chunks"
    max_upload_mb: float = 500
    max_chunk_mb: float = 8

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * MB)

    @property
    def max_chunk_bytes(self) -> int:
        return int(self.max_chunk_mb * MB)

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "Settings":
        env = os.environ if env is None else env
        d = cls()
        return cls(
            gemini_api_key=env.get("GEMINI_API_KEY", d.gemini_api_key),
            gemini_model=env.get("USE_MODEL", d.gemini_model),
            groq_api_key=env.get("GROQ_API_KEY", d.groq_api_key),
            groq_model=env.get("GROQ_TTS_MODEL", d.groq_model),
            language=env.get("LANGUAGE", d.language),
            app_base_dir=env.get("APP_BASE_DIR", d.app_base_dir),
            uploads_temp_dir=env.get("UPLOADS_TEMP_DIR", d.uploads_temp_dir),
            max_upload_mb=float(env.get("MAX_UPLOAD_MB", d.max_upload_mb)),
            max_chunk_mb=float(env.get("MAX_CHUNK_MB", d.max_chunk_mb)),
        )
