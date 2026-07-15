"""Unit tests for the Redis-backed rate limiter."""
from unittest.mock import AsyncMock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.config import Settings
from app.services.rate_limiter import check_and_increment


@pytest.fixture
def settings() -> Settings:
    return Settings(daily_limit=3)


def make_fake_redis(incr_sequence, ttl_value=86400):
    """Build a fake Redis client whose INCR returns values from `incr_sequence` in order."""
    fake = AsyncMock()
    fake.incr = AsyncMock(side_effect=incr_sequence)
    fake.expire = AsyncMock(return_value=True)
    fake.ttl = AsyncMock(return_value=ttl_value)
    return fake


@pytest.mark.anyio
async def test_allows_requests_under_limit(settings):
    fake_redis = make_fake_redis([1])
    result = await check_and_increment("user-a", settings, client=fake_redis)
    assert result.allowed is True
    assert result.redis_available is True
    assert result.current_count == 1


@pytest.mark.anyio
async def test_sets_expiry_only_on_first_increment(settings):
    fake_redis = make_fake_redis([1])
    await check_and_increment("user-a", settings, client=fake_redis)
    fake_redis.expire.assert_awaited_once()

    fake_redis_second = make_fake_redis([2])
    await check_and_increment("user-a", settings, client=fake_redis_second)
    fake_redis_second.expire.assert_not_awaited()


@pytest.mark.anyio
async def test_blocks_requests_over_limit(settings):
    fake_redis = make_fake_redis([4])  
    result = await check_and_increment("user-a", settings, client=fake_redis)
    assert result.allowed is False
    assert result.current_count == 4
    assert result.limit == 3
    assert result.retry_after_seconds > 0


@pytest.mark.anyio
async def test_fails_open_when_redis_unavailable(settings):
    fake_redis = AsyncMock()
    fake_redis.incr = AsyncMock(side_effect=RedisConnectionError("connection refused"))

    result = await check_and_increment("user-a", settings, client=fake_redis)

    assert result.allowed is True
    assert result.redis_available is False


@pytest.mark.anyio
async def test_concurrent_requests_use_atomic_incr(settings):
    """INCR is atomic in Redis itself; here we just assert we call INCR (not
    GET-then-SET, which would be a race condition) exactly once per request."""
    fake_redis = make_fake_redis([1, 2, 3])
    for _ in range(3):
        await check_and_increment("user-a", settings, client=fake_redis)
    assert fake_redis.incr.await_count == 3
    fake_redis.set.assert_not_called() if hasattr(fake_redis, "set") else None
