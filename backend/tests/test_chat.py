"""Chat goes through a port: use case (rules) + Gemini adapter (HTTP) (C3/M5)."""
import asyncio
import json

import httpx
import pytest

from backend.src.application.chat import ChatService
from backend.src.domain.entities import ConversationMessage
from backend.src.domain.exceptions import InvalidRequestError
from backend.src.domain.ports import ChatPort
from backend.src.infrastructure.ai.gemini_chat import GeminiChat


def collect(async_iter):
    async def run():
        return [chunk async for chunk in async_iter]
    return asyncio.run(run())


class FakeChat(ChatPort):
    def __init__(self):
        self.calls = []

    async def stream(self, message, transcription, summaries, history):
        self.calls.append((message, transcription, summaries, history))
        yield "ho"
        yield "la"


def test_service_streams_what_the_port_yields():
    chat = FakeChat()
    assert collect(ChatService(chat).stream("hi", "T", {"resumen": "R"}, [])) == ["ho", "la"]
    assert chat.calls[0][:3] == ("hi", "T", {"resumen": "R"})


def test_service_rejects_blank_message():
    with pytest.raises(InvalidRequestError):
        ChatService(FakeChat()).stream("", "T", {}, [])


def test_service_drops_the_last_history_entry_because_it_is_the_current_message():
    chat = FakeChat()
    history = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}, {"role": "user", "content": "now"}]
    collect(ChatService(chat).stream("now", "", {}, history))
    assert chat.calls[0][3] == [ConversationMessage("user", "a"), ConversationMessage("assistant", "b")]


def sse(*texts):
    lines = [f'data: {json.dumps({"candidates": [{"content": {"parts": [{"text": t}]}}]})}' for t in texts]
    return "\n".join(lines + ["data: [DONE]"]).encode()


def gemini(handler):
    return GeminiChat(api_key="SECRET", model="m", transport=httpx.MockTransport(handler))


def test_gemini_chat_streams_text_and_keeps_key_out_of_url():
    seen = {}

    def handler(request):
        seen["url"], seen["headers"], seen["body"] = str(request.url), request.headers, json.loads(request.content)
        return httpx.Response(200, content=sse("Ho", "la"))

    out = collect(gemini(handler).stream("pregunta", "TRANS", {"tecnico": "RESUMEN"}, [ConversationMessage("assistant", "prev")]))
    assert out == ["Ho", "la"]
    assert "SECRET" not in seen["url"] and seen["headers"]["x-goog-api-key"] == "SECRET"
    body = seen["body"]
    assert body["contents"] == [
        {"role": "model", "parts": [{"text": "prev"}]},
        {"role": "user", "parts": [{"text": "pregunta"}]},
    ]
    system = body["systemInstruction"]["parts"][0]["text"]
    assert "TRANS" in system and "RESUMEN" in system and "Análisis técnico" in system


def test_gemini_chat_reports_http_errors_without_details():
    out = collect(gemini(lambda r: httpx.Response(500, text="secret internals")).stream("q", "", {}, []))
    assert out == ["[Error Gemini: 500]"]


def test_gemini_chat_hides_transport_exceptions():
    def boom(request):
        raise httpx.ConnectError("https://x/?key=SECRET")

    out = collect(gemini(boom).stream("q", "", {}, []))
    assert out == ["\n[Error: no se pudo completar la respuesta]"]
    assert "SECRET" not in "".join(out)
