"""ChatPort adapter that streams answers from Gemini over SSE."""
import json
import logging

import httpx

from backend.src.domain.ports import ChatPort
from backend.src.infrastructure.ai.gemini.api import gemini_headers, gemini_url
from backend.src.infrastructure.ai.prompts import label_for

logger = logging.getLogger(__name__)

SYSTEM_PREAMBLE = [
    "Eres un asistente experto en análisis de contenido de audio.",
    "Tu función es responder preguntas sobre una transcripción y los resúmenes que se han generado a partir de ella.",
    "",
    "REGLAS ESTRICTAS:",
    "- Responde SIEMPRE basándote exclusivamente en el contenido proporcionado a continuación.",
    "- Si el usuario pregunta por un modo concreto (técnico, ejecutivo, bullet, etc.), trabaja con ese resumen específico.",
    "- Si pregunta por la transcripción, trabaja con el texto original.",
    "- Si la pregunta es ambigua, usa todos los contextos disponibles y aclara de cuál extraes la respuesta.",
    "- No inventes ni añadas información que no esté en el contexto.",
    "- Sé preciso, directo y útil. Evita respuestas vagas o genéricas.",
    "- Responde en el mismo idioma que el usuario.",
    "",
    "═" * 60,
    "CONTENIDO DE REFERENCIA",
    "═" * 60,
]


def build_system_instruction(transcription, summaries) -> str:
    parts = list(SYSTEM_PREAMBLE)
    if transcription:
        parts += ["", "TRANSCRIPCIÓN COMPLETA:", "─" * 40, transcription]
    if summaries:
        parts += ["", "RESÚMENES GENERADOS:", "─" * 40]
        for mode, summary in summaries.items():
            if summary:
                parts += [f"\n## {label_for(mode)}:", summary]
    parts += ["", "═" * 60]
    return "\n".join(parts)


def _text_of(data) -> str:
    return data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")


class GeminiChat(ChatPort):
    def __init__(self, api_key, model, transport=None, timeout=60, api_url=None, max_tokens=4096, temperature=0.4):
        self.api_key, self.model, self.transport, self.timeout = api_key, model, transport, timeout
        self.api_url, self.max_tokens, self.temperature = api_url, max_tokens, temperature

    async def stream(self, message, transcription, summaries, history):
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in history
        ]
        contents.append({"role": "user", "parts": [{"text": message}]})
        body = {
            "systemInstruction": {"parts": [{"text": build_system_instruction(transcription, summaries)}]},
            "contents": contents,
            "generationConfig": {"temperature": self.temperature, "maxOutputTokens": self.max_tokens},
        }
        url = gemini_url(self.model, "streamGenerateContent", sse=True, base_url=self.api_url)
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                async with client.stream("POST", url, headers=gemini_headers(self.api_key), json=body) as resp:
                    if resp.status_code != 200:
                        yield f"[Error Gemini: {resp.status_code}]"
                        return
                    async for line in resp.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            text = _text_of(json.loads(data_str))
                        except (ValueError, KeyError, IndexError, AttributeError):
                            logger.debug("Línea SSE de Gemini no interpretable")
                            continue
                        if text:
                            yield text
        except Exception:
            # str(e) puede incluir la URL con la clave de API: no se expone al cliente.
            logger.exception("Fallo en el streaming del chat")
            yield "\n[Error: no se pudo completar la respuesta]"
