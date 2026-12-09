"""Application configuration, read once from the environment and injected into adapters."""
import os
from dataclasses import dataclass
from typing import Mapping, Optional

MB = 1024 * 1024


@dataclass(frozen=True)
class Settings:
    ai_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "whisper-large-v3"
    language: str = "es"
    app_base_dir: str = "/app"
    uploads_temp_dir: str = "/tmp/audios_chunks"
    max_upload_mb: float = 500
    max_chunk_mb: float = 8
    max_concurrent_jobs: int = 2
    database_url: str = "sqlite:///./local.db"
    use_sql_job_status: bool = False
    cors_allowed_origins: tuple = ()
    log_level: str = "INFO"
    session_secret: str = ""
    oauth2_url: str = "http://localhost:8080"
    oauth2_internal_url: str = "http://localhost:8080"
    oauth2_client_id: str = "transcriberapp"
    oauth2_client_secret: str = ""
    oauth2_redirect_uri: str = "http://localhost:8002/oauth/callback"
    oauth2_token_endpoint: str = "/oauth2/token"
    oauth2_userinfo_endpoint: str = "/userinfo"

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
            ai_provider=env.get("USE_PROVIDER", d.ai_provider),
            gemini_api_key=env.get("GEMINI_API_KEY", d.gemini_api_key),
            gemini_model=env.get("USE_MODEL", d.gemini_model),
            groq_api_key=env.get("GROQ_API_KEY", d.groq_api_key),
            groq_model=env.get("GROQ_TTS_MODEL", d.groq_model),
            language=env.get("LANGUAGE", d.language),
            app_base_dir=env.get("APP_BASE_DIR", d.app_base_dir),
            uploads_temp_dir=env.get("UPLOADS_TEMP_DIR", d.uploads_temp_dir),
            max_upload_mb=float(env.get("MAX_UPLOAD_MB", d.max_upload_mb)),
            max_chunk_mb=float(env.get("MAX_CHUNK_MB", d.max_chunk_mb)),
            max_concurrent_jobs=int(env.get("MAX_CONCURRENT_JOBS", d.max_concurrent_jobs)),
            database_url=env.get("POSTGRES_URL") or env.get("DATABASE_URL") or d.database_url,
            use_sql_job_status=bool(env.get("DATABASE_URL")) or env.get("ENVIRONMENT") == "production",
            cors_allowed_origins=tuple(o.strip() for o in env.get("CORS_ALLOWED_ORIGINS", "").split(",") if o.strip()),
            log_level=env.get("LOG_LEVEL", d.log_level),
            session_secret=env.get("SESSION_SECRET", d.session_secret),
            oauth2_url=env.get("PUBLIC_OAUTH2_URL", d.oauth2_url).rstrip("/"),
            oauth2_internal_url=env.get("OAUTH2_URL", d.oauth2_internal_url).rstrip("/"),
            oauth2_client_id=env.get("OAUTH2_CLIENT_ID", d.oauth2_client_id),
            oauth2_client_secret=env.get("OAUTH2_CLIENT_SECRET", d.oauth2_client_secret),
            oauth2_redirect_uri=env.get("PUBLIC_REDIRECT_URI", d.oauth2_redirect_uri),
            oauth2_token_endpoint=env.get("OAUTH2_TOKEN_ENDPOINT", d.oauth2_token_endpoint),
            oauth2_userinfo_endpoint=env.get("OAUTH2_USERINFO_ENDPOINT", d.oauth2_userinfo_endpoint),
        )
