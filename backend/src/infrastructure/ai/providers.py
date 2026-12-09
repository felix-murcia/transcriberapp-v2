"""Registry of AI providers: AI_PROVIDER (or USE_PROVIDER) picks one, no other code names a vendor.

Adding a provider = a package under ``ai/`` with its summarizer and chat adapters,
plus one ``register_provider`` line in ``_register_builtin_providers``.
"""
from dataclasses import dataclass
from typing import Callable, Dict

from backend.src.domain.ports import AISummarizerPort, ChatPort
from backend.src.infrastructure.ai.errors import ProviderConfigError  # noqa: F401  (re-exported)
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
        raise UnknownProviderError(f"Proveedor de IA desconocido: '{name}' (AI_PROVIDER / USE_PROVIDER). Disponibles: {available}")
    return _PROVIDERS[key]


def create_summarizer(settings: Settings) -> AISummarizerPort:
    return get_provider(settings.ai_provider).summarizer(settings)


def create_chat(settings: Settings) -> ChatPort:
    return get_provider(settings.ai_provider).chat(settings)


def _register_builtin_providers() -> None:
    from backend.src.infrastructure.ai import gemini

    register_provider(AIProvider("gemini", summarizer=gemini.build_summarizer, chat=gemini.build_chat))

    from backend.src.infrastructure.ai import openai_compatible

    for name in openai_compatible.PROVIDER_NAMES:
        register_provider(AIProvider(
            name,
            summarizer=lambda s, n=name: openai_compatible.build_summarizer(n, s),
            chat=lambda s, n=name: openai_compatible.build_chat(n, s),
        ))


_register_builtin_providers()
