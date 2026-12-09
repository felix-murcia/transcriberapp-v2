"""Summarizer request shape: rules travel as systemInstruction, the transcription as user content."""
import json
from unittest.mock import Mock, patch

from backend.src.infrastructure.ai.gemini_ai_summarizer import GeminiAISummarizer
from backend.src.infrastructure.ai.prompts import prompt_for

OK = {"candidates": [{"content": {"parts": [{"text": " resumen "}]}}]}


def call(mode="tecnico", text="hola mundo"):
    with patch("requests.post", return_value=Mock(status_code=200, json=lambda: OK)) as post:
        out = GeminiAISummarizer(api_key="k").summarize(text, mode)
    return out, json.loads(post.call_args.kwargs["data"])


def test_prompt_is_sent_as_system_instruction():
    _, body = call("tecnico")
    assert body["systemInstruction"]["parts"][0]["text"] == prompt_for("tecnico")


def test_user_content_is_only_the_transcription():
    out, body = call(text="hola mundo")
    assert body["contents"] == [{"role": "user", "parts": [{"text": "hola mundo"}]}]
    assert out == "resumen"
