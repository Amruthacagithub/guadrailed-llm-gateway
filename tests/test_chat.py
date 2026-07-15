"""Integration-style tests for POST /chat covering failure modes."""
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, patch

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.services.llm_service import FALLBACK_MESSAGE
from app.services.rate_limiter import RateLimitResult


@pytest.mark.anyio
async def test_chat_streams_response_when_under_limit(client):
    async def fake_stream(*args, **kwargs) -> AsyncIterator[str]:
        yield "Hello"
        yield " world"

    allowed_result = RateLimitResult(allowed=True, redis_available=True, current_count=1, limit=20)

    with patch("app.routes.chat.check_and_increment", new=AsyncMock(return_value=allowed_result)), \
         patch("app.services.llm_service.LLMService.stream_chat", new=fake_stream):
        response = await client.post("/chat", json={"user_id": "u1", "message": "hi"})

    assert response.status_code == 200
    assert response.text == "Hello world"


@pytest.mark.anyio
async def test_chat_returns_429_when_over_daily_limit(client):
    blocked_result = RateLimitResult(
        allowed=False, redis_available=True, current_count=21, limit=20, retry_after_seconds=3600
    )
    with patch("app.routes.chat.check_and_increment", new=AsyncMock(return_value=blocked_result)):
        response = await client.post("/chat", json={"user_id": "u1", "message": "hi"})

    assert response.status_code == 429
    body = response.json()
    assert body["error"] == "rate_limit_exceeded"
    assert body["limit"] == 20
    assert "Retry-After" in response.headers


@pytest.mark.anyio
async def test_chat_fails_open_when_redis_unavailable(client):
    """If Redis is down, check_and_increment itself already fails open and
    returns allowed=True -- this test confirms the route trusts that result
    rather than independently trying to talk to Redis."""

    async def fake_stream(*args, **kwargs) -> AsyncIterator[str]:
        yield "ok despite redis being down"

    fail_open_result = RateLimitResult(allowed=True, redis_available=False, current_count=-1, limit=20)

    with patch("app.routes.chat.check_and_increment", new=AsyncMock(return_value=fail_open_result)), \
         patch("app.services.llm_service.LLMService.stream_chat", new=fake_stream):
        response = await client.post("/chat", json={"user_id": "u1", "message": "hi"})

    assert response.status_code == 200
    assert response.text == "ok despite redis being down"


@pytest.mark.anyio
async def test_chat_streams_fallback_message_on_llm_timeout(client):
    async def timeout_stream(*args, **kwargs) -> AsyncIterator[str]:
        yield FALLBACK_MESSAGE

    allowed_result = RateLimitResult(allowed=True, redis_available=True, current_count=1, limit=20)

    with patch("app.routes.chat.check_and_increment", new=AsyncMock(return_value=allowed_result)), \
         patch("app.services.llm_service.LLMService.stream_chat", new=timeout_stream):
        response = await client.post("/chat", json={"user_id": "u1", "message": "hi"})

    assert response.status_code == 200
    assert FALLBACK_MESSAGE in response.text


@pytest.mark.anyio
async def test_chat_rejects_invalid_payload(client):
    response = await client.post("/chat", json={"user_id": "", "message": ""})
    assert response.status_code == 422
