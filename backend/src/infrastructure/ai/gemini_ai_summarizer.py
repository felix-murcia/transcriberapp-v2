"""
Google Gemini AI summarizer implementation.
"""

import logging
import json
import requests
from backend.src.domain.ports import AISummarizerPort
from backend.src.infrastructure.ai.prompts import prompt_for
from backend.src.infrastructure.ai.gemini_api import gemini_headers, gemini_url

logger = logging.getLogger(__name__)


class GeminiAISummarizer(AISummarizerPort):
    """Google Gemini AI summarizer."""

    def __init__(self, api_key: str = "", model: str = "gemini-2.5-flash-lite"):
        self.api_key = api_key
        self.model = model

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
                "temperature": 0.3,
                "topK": 1,
                "topP": 1,
                "maxOutputTokens": 8192,
            }
        }

        response = requests.post(
            gemini_url(self.model, "generateContent"),
            headers=gemini_headers(self.api_key),
            data=json.dumps(request_data),
            timeout=120,
        )

        if response.status_code != 200:
            logger.error(f"[Gemini API Error] {response.status_code} - {response.text}")
            raise Exception("Ha ocurrido un error interno al generar el resumen. Por favor, verifica la configuración de claves API de IA o vuelve a intentarlo más tarde.")

        result = response.json()
        summary = result.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")

        if not summary:
            raise Exception("Empty summary received from Gemini API")

        return summary.strip()
