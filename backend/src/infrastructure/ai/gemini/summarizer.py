"""
Google Gemini AI summarizer implementation.
"""

import logging
import json
import requests
from backend.src.domain.ports import AISummarizerPort
from backend.src.infrastructure.ai.prompts import prompt_for
from backend.src.infrastructure.ai.gemini.api import gemini_headers, gemini_url

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-2.5-flash-lite"


class GeminiAISummarizer(AISummarizerPort):
    """Google Gemini AI summarizer."""

    def __init__(self, api_key: str = "", model: str = DEFAULT_MODEL, api_url: str = None,
                 max_tokens: int = 8192, temperature: float = 0.3, top_p: float = 1, timeout: float = 120):
        self.api_key = api_key
        self.model = model
        self.api_url = api_url
        self.max_tokens, self.temperature, self.top_p, self.timeout = max_tokens, temperature, top_p, timeout

    def get_agent(self, mode: str):
        """Not used — summarize() is called directly."""
        return None

    def summarize(self, text: str, mode: str) -> str:
        """Summarize text using Google Gemini AI."""
        prompt = prompt_for(mode)

        request_data = {
            # Rules as system instruction: better format adherence and the transcription cannot override them.
            "systemInstruction": {"parts": [{"text": prompt}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "topK": 1,
                "topP": self.top_p,
                "maxOutputTokens": self.max_tokens,
            }
        }

        response = requests.post(
            gemini_url(self.model, "generateContent", base_url=self.api_url),
            headers=gemini_headers(self.api_key),
            data=json.dumps(request_data),
            timeout=self.timeout,
        )

        if response.status_code != 200:
            logger.error(f"[Gemini API Error] {response.status_code} - {response.text}")
            raise Exception("Ha ocurrido un error interno al generar el resumen. Por favor, verifica la configuración de claves API de IA o vuelve a intentarlo más tarde.")

        result = response.json()
        summary = result.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")

        if not summary:
            raise Exception("Empty summary received from Gemini API")

        return summary.strip()
