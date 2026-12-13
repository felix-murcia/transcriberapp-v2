"""Application configuration, read once from the environment and injected into adapters."""
import os
from dataclasses import dataclass, field
from typing import Mapping, Optional

MB = 1024 * 1024

# Variable prefix of each provider block in ai-keys.env (<PREFIX>_API_KEY, <PREFIX>_MODEL, ...).
PROVIDER_PREFIXES = {
    "gemini": "GEMINI", "groq": "GROQ", "openrouter": "OPENROUTER",
    "nvidia": "NVIDIA", "opencode": "OPENCODE", "kilo": "KILOCODE",
}


# Fixed by the application, whatever ai-keys.env says. <PREFIX>_TIMEOUT, <PREFIX>_MAX_TOKENS, <PREFIX>_TEMPERATURE and <PREFIX>_TOP_P are not read for
# any provider (the adapters own realistic values: long audios and summaries need far more than LLM-call defaults),
# and Gemini's response format would force JSON on Markdown summaries.
IGNORED_VARIABLES = frozenset({"GEMINI_RESPONSE_FORMAT"})


# Providers whose model variable does not follow <PREFIX>_MODEL (GROQ_TTS_MODEL is the transcription model).
MODEL_VARIABLES = {"groq": "GROQ_MODEL_LLM"}


def _text(env: Mapping[str, str], name: str) -> Optional[str]:
    """Value of ``name``; blank counts as unset (the template ships every variable empty)."""
    if name in IGNORED_VARIABLES:
        return None
    value = (env.get(name) or "").strip()
    return value or None


@dataclass(frozen=True)
class ProviderConfig:
    """Standard parameters of an AI provider block; ``None`` means "use the adapter's default".

    Timeouts, token limits, temperature and top_p are deliberately absent: the application fixes them."""
    api_key: str = ""
    api_url: Optional[str] = None
    model: Optional[str] = None
    response_format: Optional[str] = None

    @classmethod
    def from_env(cls, prefix: str, env: Mapping[str, str], model_variable: Optional[str] = None) -> "ProviderConfig":
        return cls(
            api_key=_text(env, f"{prefix}_API_KEY") or "",
            api_url=_text(env, f"{prefix}_API_URL"),
            model=_text(env, model_variable or f"{prefix}_MODEL"),
            response_format=_text(env, f"{prefix}_RESPONSE_FORMAT"),
        )


def _optional_bool(value: Optional[str]) -> Optional[bool]:
    text = (value or "").strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return None


@dataclass(frozen=True)
class Settings:
    ai_provider: str = "gemini"
    providers: Mapping[str, ProviderConfig] = field(default_factory=dict)
    stt_provider: str = "groq"
    local_stt_url: str = ""
    local_stt_model: str = "whisper-1"
    local_stt_api_key: str = ""
    groq_api_key: str = ""
    groq_model: str = "whisper-large-v3"
    groq_transcription_url: str = "https://api.groq.com/openai/v1/audio/transcriptions"
    language: str = "es"
    diarization_enabled: Optional[bool] = None  # None = automatic: on when the models are installed
    diarization_segmentation_model: str = "/app/models/segmentation.onnx"
    diarization_embedding_model: str = "/app/models/embedding.onnx"
    diarization_threshold: float = 0.7  # 0.5 split a single speaker into two on a 10-minute sample
    diarization_threads: int = 4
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

    def provider(self, name: str) -> ProviderConfig:
        return self.providers.get((name or "").strip().lower(), ProviderConfig())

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
            # AI_PROVIDER takes precedence over the older USE_PROVIDER.
            ai_provider=_text(env, "AI_PROVIDER") or _text(env, "USE_PROVIDER") or d.ai_provider,
            providers={name: ProviderConfig.from_env(prefix, env, MODEL_VARIABLES.get(name))
                       for name, prefix in PROVIDER_PREFIXES.items()},
            stt_provider=(_text(env, "STT_PROVIDER") or d.stt_provider).lower(),
            local_stt_url=_text(env, "LOCAL_STT_URL") or d.local_stt_url,
            local_stt_model=_text(env, "LOCAL_STT_MODEL") or d.local_stt_model,
            local_stt_api_key=_text(env, "LOCAL_STT_API_KEY") or d.local_stt_api_key,
            groq_api_key=env.get("GROQ_API_KEY", d.groq_api_key),
            groq_model=env.get("GROQ_TTS_MODEL", d.groq_model),
            groq_transcription_url=_text(env, "GROQ_API_URL_TTS") or d.groq_transcription_url,
            language=env.get("LANGUAGE", d.language),
            diarization_enabled=_optional_bool(env.get("DIARIZATION_ENABLED")),
            diarization_segmentation_model=env.get("DIARIZATION_SEGMENTATION_MODEL", d.diarization_segmentation_model),
            diarization_embedding_model=env.get("DIARIZATION_EMBEDDING_MODEL", d.diarization_embedding_model),
            diarization_threshold=float(env.get("DIARIZATION_THRESHOLD", d.diarization_threshold)),
            diarization_threads=int(env.get("DIARIZATION_THREADS", d.diarization_threads)),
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
