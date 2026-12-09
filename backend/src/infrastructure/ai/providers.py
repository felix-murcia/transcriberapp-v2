"""Registry of AI providers: USE_PROVIDER picks one, no other code names a vendor.

Adding a provider = a package under ``ai/`` with its summarizer and chat adapters,
plus one ``register_provider`` line in ``_register_builtin_providers``.
"""
from dataclasses import dataclass
from typing import Callable, Dict

from backend.src.domain.ports import AISummarizerPort, ChatPort
from backend.src.infrastructure.settings import Settings


class UnknownProviderError(ValueError):
    pass


@dataclass(frozen=True)
class AIProvider:
    name: str
    summarizer: Callable[[Settings], AISummarizerPort]
    chat: Callable[[Settings], ChatPort]


_PROVIDERS: Dict[str, AIProvider] = {}


def register_provider(provider: AIProvider) -> None:
    _PROVIDERS[provider.name.lower()] = provider


def unregister_provider(name: str) -> None:
    _PROVIDERS.pop(name.lower(), None)


def get_provider(name: str) -> AIProvider:
    key = (name or "").strip().lower()
    if key not in _PROVIDERS:
        available = ", ".join(sorted(_PROVIDERS))
        raise UnknownProviderError(f"Proveedor de IA desconocido: '{name}' (USE_PROVIDER). Disponibles: {available}")
    return _PROVIDERS[key]


def create_summarizer(settings: Settings) -> AISummarizerPort:
    return get_provider(settings.ai_provider).summarizer(settings)


def create_chat(settings: Settings) -> ChatPort:
    return get_provider(settings.ai_provider).chat(settings)


def _register_builtin_providers() -> None:
    from backend.src.infrastructure.ai.gemini import GeminiAISummarizer, GeminiChat

    register_provider(AIProvider(
        "gemini",
        summarizer=lambda s: GeminiAISummarizer(s.gemini_api_key, s.gemini_model),
        chat=lambda s: GeminiChat(api_key=s.gemini_api_key, model=s.gemini_model),
    ))


_register_builtin_providers()
