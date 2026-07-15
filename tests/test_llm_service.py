"""Unit tests for LLMService's failure handling."""
import httpx
import pytest

from app.config import Settings
from app.services.llm_service import FALLBACK_MESSAGE, LLMService


@pytest.fixture
def settings() -> Settings:
    return Settings(openrouter_api_key="test-key", request_timeout=1.0)


@pytest.mark.anyio
async def test_stream_chat_yields_fallback_on_timeout(settings, monkeypatch):
    class TimingOutClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def stream(self, *args, **kwargs):
            raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(httpx, "AsyncClient", TimingOutClient)

    service = LLMService(settings)
    chunks = [chunk async for chunk in service.stream_chat("u1", "hi", "req-1")]

    assert chunks == [FALLBACK_MESSAGE]


def test_parse_sse_line_extracts_content():
    line = '{"choices": [{"delta": {"content": "hi"}}]}'
    result = LLMService._parse_sse_line(f"data: {line}")
    assert result == "hi"


def test_parse_sse_line_ignores_done_marker():
    assert LLMService._parse_sse_line("data: [DONE]") is None


def test_parse_sse_line_ignores_non_data_lines():
    assert LLMService._parse_sse_line(": keep-alive") is None
