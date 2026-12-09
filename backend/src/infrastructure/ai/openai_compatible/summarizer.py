"""Summarizer for providers exposing an OpenAI-compatible /chat/completions endpoint."""
import json
import logging

import requests

from backend.src.domain.ports import AISummarizerPort
from backend.src.infrastructure.ai.prompts import prompt_for

logger = logging.getLogger(__name__)


class OpenAICompatibleSummarizer(AISummarizerPort):
    def __init__(self, api_key: str, model: str, api_url: str, max_tokens: int = 8192,
                 temperature: float = 0.3, timeout: float = 120):
        self.api_key, self.model, self.api_url = api_key, model, api_url
        self.max_tokens, self.temperature, self.timeout = max_tokens, temperature, timeout

    def get_agent(self, mode: str):
        """Not used — summarize() is called directly."""
        return None

    def summarize(self, text: str, mode: str) -> str:
        body = {
            "model": self.model,
            # Rules as system message: the transcription cannot override them.
            "messages": [{"role": "system", "content": prompt_for(mode)}, {"role": "user", "content": text}],
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
        }
        response = requests.post(
            self.api_url,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
            data=json.dumps(body),
            timeout=self.timeout,
        )
        if response.status_code != 200:
            logger.error(f"[AI provider error] {self.api_url} {response.status_code} - {response.text}")
            raise Exception("Ha ocurrido un error interno al generar el resumen. Por favor, verifica la configuración de claves API de IA o vuelve a intentarlo más tarde.")
        choices = response.json().get("choices") or [{}]
        summary = (choices[0].get("message") or {}).get("content") or ""
        if not summary.strip():
            raise Exception("El proveedor de IA devolvió un resumen vacío")
        return summary.strip()
