"""Proveedores con API compatible con OpenAI (openrouter, nvidia, groq, opencode, kilo): un adaptador, varios bloques."""
import asyncio
import json
from unittest.mock import Mock, patch

import httpx
import pytest

from backend.src.domain.entities import ConversationMessage
from backend.src.infrastructure.ai import providers
from backend.src.infrastructure.ai.chat_prompt import build_system_instruction
from backend.src.infrastructure.ai.openai_compatible import OpenAICompatibleChat, OpenAICompatibleSummarizer
from backend.src.infrastructure.ai.prompts import prompt_for
from backend.src.infrastructure.settings import Settings

NAMES = ["openrouter", "nvidia", "groq", "opencode", "kilo"]
OK = {"choices": [{"message": {"content": " resumen "}}]}


def env_for(name, **extra):
    prefix = {"kilo": "KILOCODE"}.get(name, name.upper())
    env = {"AI_PROVIDER": name, f"{prefix}_API_KEY": "SECRET", f"{prefix}_API_URL": f"https://{name}.test/v1/chat/completions"}
    env[f"{prefix}_MODEL" if name != "groq" else "GROQ_MODEL_LLM"] = f"{name}-model"
    env.update(extra)
    return env


def collect(async_iter):
    async def run():
        return [chunk async for chunk in async_iter]
    return asyncio.run(run())


@pytest.mark.parametrize("name", NAMES)
def test_each_provider_is_registered_and_built_from_its_own_block(name):
    s = Settings.from_env(env_for(name))

    summarizer, chat = providers.create_summarizer(s), providers.create_chat(s)

    assert isinstance(summarizer, OpenAICompatibleSummarizer) and isinstance(chat, OpenAICompatibleChat)
    for adapter in (summarizer, chat):
        assert (adapter.api_key, adapter.api_url, adapter.model) == (
            "SECRET", f"https://{name}.test/v1/chat/completions", f"{name}-model")


def test_groq_model_comes_from_groq_model_llm_not_the_transcription_model():
    s = Settings.from_env(env_for("groq", GROQ_TTS_MODEL="whisper-x"))

    assert s.provider("groq").model == "groq-model" and s.groq_model == "whisper-x"


@pytest.mark.parametrize("missing", ["API_URL", "MODEL"])
def test_an_incomplete_block_fails_naming_the_missing_variable(missing):
    env = env_for("openrouter")
    del env[f"OPENROUTER_{missing}"]

    with pytest.raises(providers.ProviderConfigError, match=f"OPENROUTER_{missing}"):
        providers.create_summarizer(Settings.from_env(env))


def test_a_missing_key_is_reported_too():
    env = env_for("nvidia")
    del env["NVIDIA_API_KEY"]

    with pytest.raises(providers.ProviderConfigError, match="NVIDIA_API_KEY"):
        providers.create_chat(Settings.from_env(env))


def post(mode="tecnico", text="hola", response=None):
    s = Settings.from_env(env_for("openrouter"))
    with patch("requests.post", return_value=response or Mock(status_code=200, json=lambda: OK)) as mocked:
        out = providers.create_summarizer(s).summarize(text, mode)
    return out, mocked


def test_summary_request_follows_the_chat_completions_contract():
    out, mocked = post("tecnico", "hola mundo")

    call = mocked.call_args
    body = json.loads(call.kwargs["data"])
    assert out == "resumen"
    assert call.args[0] == "https://openrouter.test/v1/chat/completions"
    assert call.kwargs["headers"]["Authorization"] == "Bearer SECRET"
    assert body["model"] == "openrouter-model"
    assert body["messages"] == [{"role": "system", "content": prompt_for("tecnico")},
                                {"role": "user", "content": "hola mundo"}]
    assert (body["max_tokens"], body["temperature"], call.kwargs["timeout"]) == (8192, 0.3, 120)
    assert "response_format" not in body


def test_summary_http_errors_raise_a_generic_message_without_the_details():
    with pytest.raises(Exception) as exc:
        post(response=Mock(status_code=402, text="secret internals"))

    assert "secret internals" not in str(exc.value) and "resumen" in str(exc.value)


def test_an_empty_summary_is_an_error():
    with pytest.raises(Exception, match="vac"):
        post(response=Mock(status_code=200, json=lambda: {"choices": [{"message": {"content": ""}}]}))


def sse(*texts):
    lines = [f'data: {json.dumps({"choices": [{"delta": {"content": t}}]})}' for t in texts]
    return "\n".join(lines + ["data: [DONE]"]).encode()


def chat(handler):
    adapter = providers.create_chat(Settings.from_env(env_for("kilo")))
    adapter.transport = httpx.MockTransport(handler)
    return adapter


def test_chat_streams_deltas_with_the_key_in_a_header_only():
    seen = {}

    def handler(request):
        seen.update(url=str(request.url), headers=request.headers, body=json.loads(request.content))
        return httpx.Response(200, content=sse("Ho", "la"))

    out = collect(chat(handler).stream("pregunta", "TRANS", {"tecnico": "RESUMEN"}, [ConversationMessage("assistant", "prev")]))

    assert out == ["Ho", "la"]
    assert "SECRET" not in seen["url"] and seen["headers"]["authorization"] == "Bearer SECRET"
    body = seen["body"]
    assert body["stream"] is True and body["model"] == "kilo-model"
    assert body["messages"][1:] == [{"role": "assistant", "content": "prev"}, {"role": "user", "content": "pregunta"}]
    assert body["messages"][0]["role"] == "system" and "TRANS" in body["messages"][0]["content"]
    assert (body["max_tokens"], body["temperature"]) == (4096, 0.4)


def test_chat_reports_http_errors_without_details():
    out = collect(chat(lambda r: httpx.Response(500, text="secret internals")).stream("q", "", {}, []))

    assert out == ["[Error del proveedor de IA: 500]"]


def test_chat_hides_transport_exceptions():
    def boom(request):
        raise httpx.ConnectError("https://x/?key=SECRET")

    out = collect(chat(boom).stream("q", "", {}, []))

    assert out == ["\n[Error: no se pudo completar la respuesta]"]


def test_the_chat_prompt_is_shared_by_every_provider():
    assert "TRANS" in build_system_instruction("TRANS", {"tecnico": "RESUMEN"})
