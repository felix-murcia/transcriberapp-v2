"""ChatPort adapter that streams answers from Gemini over SSE."""
import json
import logging

import httpx

from backend.src.domain.ports import ChatPort
from backend.src.infrastructure.ai.gemini.api import gemini_headers, gemini_url
from backend.src.infrastructure.ai.chat_prompt import build_system_instruction  # noqa: F401  (re-exported)

logger = logging.getLogger(__name__)

def _text_of(data) -> str:
    return data.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")


class GeminiChat(ChatPort):
    def __init__(self, api_key, model, transport=None, timeout=60, max_tokens=4096, temperature=0.4):
        self.api_key, self.model, self.transport, self.timeout = api_key, model, transport, timeout
        self.max_tokens, self.temperature = max_tokens, temperature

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
        url = gemini_url(self.model, "streamGenerateContent", sse=True)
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
