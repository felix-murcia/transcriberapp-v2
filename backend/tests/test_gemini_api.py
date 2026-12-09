"""The Gemini API key travels in a header, never in the URL (M5)."""
from unittest.mock import Mock, patch

from backend.src.infrastructure.ai.gemini.api import gemini_headers, gemini_url
from backend.src.infrastructure.ai.gemini import GeminiAISummarizer


def test_url_has_no_key_and_targets_model_method():
    url = gemini_url("gemini-x", "generateContent")
    assert url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-x:generateContent"
    assert "key" not in url


def test_stream_url_adds_only_sse_flag():
    assert gemini_url("m", "streamGenerateContent", sse=True).endswith(":streamGenerateContent?alt=sse")


def test_headers_carry_the_key():
    assert gemini_headers("SECRET")["x-goog-api-key"] == "SECRET"


def test_summarizer_sends_key_in_header_not_url():
    ok = Mock(status_code=200)
    ok.json.return_value = {"candidates": [{"content": {"parts": [{"text": "resumen"}]}}]}
    with patch("requests.post", return_value=ok) as post:
        GeminiAISummarizer(api_key="SECRET").summarize("hola", "resumen")
    assert "SECRET" not in post.call_args[0][0]
    assert post.call_args[1]["headers"]["x-goog-api-key"] == "SECRET"
