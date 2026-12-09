"""ChatPort adapter that streams answers from an OpenAI-compatible /chat/completions endpoint (SSE)."""
import json
import logging

import httpx

from backend.src.domain.ports import ChatPort
from backend.src.infrastructure.ai.chat_prompt import build_system_instruction

logger = logging.getLogger(__name__)


def _delta_of(data) -> str:
    return ((data.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""


class OpenAICompatibleChat(ChatPort):
    def __init__(self, api_key, model, api_url, transport=None, timeout=60, max_tokens=4096, temperature=0.4):
        self.api_key, self.model, self.api_url = api_key, model, api_url
        self.transport, self.timeout, self.max_tokens, self.temperature = transport, timeout, max_tokens, temperature

    async def stream(self, message, transcription, summaries, history):
        messages = [{"role": "system", "content": build_system_instruction(transcription, summaries)}]
        messages += [{"role": m.role, "content": m.content} for m in history]
        messages.append({"role": "user", "content": message})
        body = {"model": self.model, "messages": messages, "stream": True,
                "max_tokens": self.max_tokens, "temperature": self.temperature}
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                async with client.stream("POST", self.api_url, headers=headers, json=body) as resp:
                    if resp.status_code != 200:
                        yield f"[Error del proveedor de IA: {resp.status_code}]"
                        return
                    async for line in resp.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            text = _delta_of(json.loads(data_str))
                        except (ValueError, KeyError, IndexError, AttributeError):
                            logger.debug("Línea SSE no interpretable")
                            continue
                        if text:
                            yield text
        except Exception:
            # str(e) puede incluir la URL con la clave de API: no se expone al cliente.
            logger.exception("Fallo en el streaming del chat")
            yield "\n[Error: no se pudo completar la respuesta]"
