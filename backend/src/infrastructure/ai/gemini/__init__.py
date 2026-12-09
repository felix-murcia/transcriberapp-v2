"""Google Gemini provider: summarizer, chat and REST helpers live here and nowhere else."""
from backend.src.infrastructure.ai.gemini.chat import GeminiChat
from backend.src.infrastructure.ai.gemini.summarizer import DEFAULT_MODEL, GeminiAISummarizer
from backend.src.infrastructure.settings import Settings


# GEMINI_API_URL / GEMINI_RESPONSE_FORMAT are not applied (nor any *_TIMEOUT / *_MAX_TOKENS / *_TEMPERATURE / *_TOP_P: the adapters fix them): ai-keys.env points the URL at the
# OpenAI-compatible endpoint, while these adapters speak Gemini's native REST API.


def build_summarizer(settings: Settings) -> GeminiAISummarizer:
    c = settings.provider("gemini")
    return GeminiAISummarizer(c.api_key, c.model or DEFAULT_MODEL)


def build_chat(settings: Settings) -> GeminiChat:
    c = settings.provider("gemini")
    return GeminiChat(c.api_key, c.model or DEFAULT_MODEL)


__all__ = ["GeminiAISummarizer", "GeminiChat", "build_summarizer", "build_chat"]
