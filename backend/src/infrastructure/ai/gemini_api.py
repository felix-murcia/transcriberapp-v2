"""Shared pieces of the Gemini REST API (endpoint and authentication)."""

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


def gemini_url(model: str, method: str, sse: bool = False) -> str:
    """Endpoint URL; the API key is sent in a header so it never ends up in URLs or logs."""
    url = f"{GEMINI_BASE_URL}/{model}:{method}"
    return f"{url}?alt=sse" if sse else url


def gemini_headers(api_key: str) -> dict:
    return {"Content-Type": "application/json", "x-goog-api-key": api_key}
