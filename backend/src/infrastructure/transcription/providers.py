"""Registry of transcription providers: STT_PROVIDER picks one.

Adding another Whisper-compatible service = one builder here, its settings and one entry in ``_BUILDERS``.
"""
from backend.src.infrastructure.settings import Settings
from backend.src.infrastructure.transcription.whisper_api_transcriber import WhisperApiTranscriber


def _groq(s: Settings) -> WhisperApiTranscriber:
    return WhisperApiTranscriber(s.groq_api_key, s.groq_model, s.language, s.groq_transcription_url)


def _local(s: Settings) -> WhisperApiTranscriber:
    if not s.local_stt_url:
        raise ValueError("STT_PROVIDER=local needs LOCAL_STT_URL (…/v1/audio/transcriptions)")
    # One request at a time: a single GPU serves the model, and long audios need more than Groq's 300 s.
    return WhisperApiTranscriber(s.local_stt_api_key, s.local_stt_model, s.language, s.local_stt_url,
                                 name="local", requires_key=False, max_parallel=1, timeout_s=1200)


_BUILDERS = {"groq": _groq, "local": _local}


def build_transcriber(settings: Settings) -> WhisperApiTranscriber:
    builder = _BUILDERS.get(settings.stt_provider)
    if builder is None:
        raise ValueError(f"Unknown STT_PROVIDER '{settings.stt_provider}'. Available: {', '.join(_BUILDERS)}")
    return builder(settings)
