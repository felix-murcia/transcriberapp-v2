"""Chat goes through a port: use case (rules) + Gemini adapter (HTTP) (C3/M5)."""
import asyncio
import json

import httpx
import pytest

from backend.src.application.chat import MAX_HISTORY_MESSAGES, ChatService
from backend.src.domain.entities import ConversationMessage, TranscriptionRecord
from backend.src.domain.exceptions import InvalidRequestError, JobNotFoundError
from backend.src.domain.ports import ChatPort
from backend.src.infrastructure.ai.gemini.chat import GeminiChat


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


class StubHistory:
    def __init__(self, record=None):
        self.record = record

    def get(self, owner, job_id):
        self.asked = (owner, job_id)
        if self.record is None:
            raise JobNotFoundError(job_id)
        return self.record


def record(transcription="TRANS", summaries=None, summary_output=None, mode="resumen"):
    return TranscriptionRecord(
        job_id="j1", audio_filename="a.mp3", mode=mode, status="completed", transcription_text=transcription,
        summaries={"tecnico": "RES"} if summaries is None else summaries, summary_output=summary_output)


def service(chat=None, rec=None):
    chat = chat or FakeChat()
    return chat, ChatService(chat, StubHistory(rec or record()))


def ask(svc, message="hi", history=(), with_transcription=False):
    return collect(svc.stream("owner", "j1", message, list(history), with_transcription))


def test_service_streams_what_the_port_yields():
    chat, svc = service()
    assert ask(svc) == ["ho", "la"]


def test_context_comes_from_the_stored_job_not_from_the_client():
    history = StubHistory(record())
    chat = FakeChat()
    collect(ChatService(chat, history).stream("owner", "j1", "hi", [], False))
    assert history.asked == ("owner", "j1")
    assert chat.calls[0][2] == {"tecnico": "RES"}


def test_the_transcription_is_left_out_by_default_and_summaries_go_in():
    chat, svc = service()
    ask(svc)
    assert chat.calls[0][1] == "" and chat.calls[0][2] == {"tecnico": "RES"}


def test_the_transcription_is_sent_on_demand():
    chat, svc = service()
    ask(svc, with_transcription=True)
    assert chat.calls[0][1] == "TRANS"


def test_without_summaries_the_transcription_is_sent_anyway():
    chat, svc = service(rec=record(summaries={}))
    ask(svc)
    assert chat.calls[0][1] == "TRANS" and chat.calls[0][2] == {}


def test_a_legacy_single_summary_is_used_when_the_map_is_empty():
    chat, svc = service(rec=record(summaries={}, summary_output="OLD", mode="ejecutivo"))
    ask(svc)
    assert chat.calls[0][1] == "" and chat.calls[0][2] == {"ejecutivo": "OLD"}


def test_an_unknown_job_is_reported():
    with pytest.raises(JobNotFoundError):
        ChatService(FakeChat(), StubHistory(None)).stream("owner", "nope", "hi", [], False)


def test_service_rejects_blank_message():
    with pytest.raises(InvalidRequestError):
        service()[1].stream("owner", "j1", "", [], False)


def test_service_drops_the_last_history_entry_because_it_is_the_current_message():
    chat, svc = service()
    history = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}, {"role": "user", "content": "now"}]
    ask(svc, "now", history)
    assert chat.calls[0][3] == [ConversationMessage("user", "a"), ConversationMessage("assistant", "b")]


def test_only_the_most_recent_messages_are_kept():
    chat, svc = service()
    history = [{"role": "user", "content": str(n)} for n in range(MAX_HISTORY_MESSAGES + 8)]
    ask(svc, "now", history)
    sent = chat.calls[0][3]
    assert len(sent) == MAX_HISTORY_MESSAGES
    assert sent[-1].content == str(MAX_HISTORY_MESSAGES + 6)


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
