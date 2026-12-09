"""Providers that speak the OpenAI chat-completions protocol, one adapter for every ai-keys.env block."""
from backend.src.infrastructure.ai.errors import ProviderConfigError
from backend.src.infrastructure.ai.openai_compatible.chat import OpenAICompatibleChat
from backend.src.infrastructure.ai.openai_compatible.summarizer import OpenAICompatibleSummarizer
from backend.src.infrastructure.settings import PROVIDER_PREFIXES, Settings

# Providers served by this adapter (name -> block prefix is PROVIDER_PREFIXES).
PROVIDER_NAMES = ("openrouter", "nvidia", "groq", "opencode", "kilo")


def _connection(name: str, settings: Settings):
    c = settings.provider(name)
    prefix = PROVIDER_PREFIXES[name]
    for value, variable in ((c.api_key, "API_KEY"), (c.api_url, "API_URL"), (c.model, "MODEL")):
        if not value:
            raise ProviderConfigError(f"Falta {prefix}_{variable} en la configuración del proveedor '{name}'")
    return c.api_key, c.model, c.api_url


def build_summarizer(name: str, settings: Settings) -> OpenAICompatibleSummarizer:
    return OpenAICompatibleSummarizer(*_connection(name, settings))


def build_chat(name: str, settings: Settings) -> OpenAICompatibleChat:
    return OpenAICompatibleChat(*_connection(name, settings))


__all__ = ["OpenAICompatibleChat", "OpenAICompatibleSummarizer", "PROVIDER_NAMES", "build_chat", "build_summarizer"]
