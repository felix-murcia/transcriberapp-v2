"""Shared pieces of the Gemini REST API (endpoint and authentication)."""

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


def models_base(url: str = None) -> str:
    """Accepts a base ('…/v1beta', '…/v1beta/models') or a full model endpoint and returns '…/models'."""
    if not url:
        return GEMINI_BASE_URL
    url = url.strip().rstrip("/")
    head, found, _ = url.partition("/models")
    return head + "/models" if found else url + "/models"


def gemini_url(model: str, method: str, sse: bool = False, base_url: str = None) -> str:
    """Endpoint URL; the API key is sent in a header so it never ends up in URLs or logs."""
    url = f"{models_base(base_url)}/{model}:{method}"
    return f"{url}?alt=sse" if sse else url


def gemini_headers(api_key: str) -> dict:
    return {"Content-Type": "application/json", "x-goog-api-key": api_key}
