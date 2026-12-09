"""Google Gemini provider: summarizer, chat and REST helpers live here and nowhere else."""
from backend.src.infrastructure.ai.gemini.chat import GeminiChat
from backend.src.infrastructure.ai.gemini.summarizer import DEFAULT_MODEL, GeminiAISummarizer
from backend.src.infrastructure.settings import Settings


def _given(**values):
    """Only the parameters the GEMINI_* block sets; the rest keeps the adapter's default."""
    return {k: v for k, v in values.items() if v is not None}


# GEMINI_API_URL / GEMINI_RESPONSE_FORMAT are not applied: ai-keys.env points the URL at the
# OpenAI-compatible endpoint, while these adapters speak Gemini's native REST API.


def build_summarizer(settings: Settings) -> GeminiAISummarizer:
    c = settings.provider("gemini")
    return GeminiAISummarizer(c.api_key, c.model or DEFAULT_MODEL, **_given(
        max_tokens=c.max_tokens, temperature=c.temperature, top_p=c.top_p, timeout=c.timeout))


def build_chat(settings: Settings) -> GeminiChat:
    c = settings.provider("gemini")
    return GeminiChat(c.api_key, c.model or DEFAULT_MODEL, **_given(
        max_tokens=c.max_tokens, temperature=c.temperature, timeout=c.timeout))


__all__ = ["GeminiAISummarizer", "GeminiChat", "build_summarizer", "build_chat"]
