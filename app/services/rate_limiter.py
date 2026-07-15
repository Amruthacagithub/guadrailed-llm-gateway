"""
Daily per-user rate limiting backed by Redis.

Design:
- One counter key per (user, day), e.g. "ratelimit:alice:2026-07-16".
- INCR is atomic, so concurrent requests from the same user can't race
  past the limit.
- We only set an expiry on the *first* increment (when the returned
  count is 1). Setting it unconditionally on every request would keep
  pushing the expiry forward and the key would never die.
- If Redis is unreachable, we fail OPEN: log a warning, skip limiting,
  and let the request through. A gateway that goes down because its
  rate limiter's Redis is unreachable is a worse outcome than a user
  getting a few extra requests.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import redis.asyncio as redis
from redis.exceptions import RedisError

from app.config import Settings
from app.services.redis_client import get_redis_client
from app.utils.logger import get_logger

logger = get_logger(__name__)

_SECONDS_IN_DAY = 24 * 60 * 60


@dataclass
class RateLimitResult:
    """Outcome of a rate-limit check."""

    allowed: bool
    redis_available: bool
    current_count: int
    limit: int
    retry_after_seconds: int = 0


def _key_for(user_id: str) -> str:
    """Build a per-user, per-UTC-day counter key."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"ratelimit:{user_id}:{today}"


def _seconds_until_midnight_utc() -> int:
    """How many seconds remain until the daily counter resets (UTC midnight)."""
    from datetime import timedelta

    now = datetime.now(timezone.utc)
    start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    midnight = start_of_today + timedelta(days=1)
    return max(int((midnight - now).total_seconds()), 1)


async def check_and_increment(
    user_id: str,
    settings: Settings,
    client: redis.Redis | None = None,
) -> RateLimitResult:
    """Atomically increment today's counter for `user_id` and check the limit.

    Returns a RateLimitResult describing whether the request is allowed.
    Never raises -- any Redis failure is treated as fail-open.
    """
    client = client or get_redis_client()
    key = _key_for(user_id)

    try:
        # INCR creates the key at 1 if it doesn't exist yet, atomically.
        current_count = await client.incr(key)

        if current_count == 1:
            # First request of the day for this user -- start the TTL now.
            # If this expire call fails transiently, the key would live
            # forever; we treat that as acceptable degraded behavior
            # rather than a reason to fail the request.
            await client.expire(key, _SECONDS_IN_DAY)

        if current_count > settings.daily_limit:
            ttl = await client.ttl(key)
            retry_after = ttl if ttl and ttl > 0 else _seconds_until_midnight_utc()
            return RateLimitResult(
                allowed=False,
                redis_available=True,
                current_count=current_count,
                limit=settings.daily_limit,
                retry_after_seconds=retry_after,
            )

        return RateLimitResult(
            allowed=True,
            redis_available=True,
            current_count=current_count,
            limit=settings.daily_limit,
        )

    except (RedisError, OSError, ConnectionError) as exc:
        logger.warning(
            "redis unavailable, rate limiting disabled for this request",
            extra={"user_id": user_id, "error": str(exc)},
        )
        return RateLimitResult(
            allowed=True,
            redis_available=False,
            current_count=-1,
            limit=settings.daily_limit,
        )


async def ping_redis(client: redis.Redis | None = None) -> bool:
    """Health check used by GET /ready. Returns True iff Redis responds."""
    client = client or get_redis_client()
    try:
        await client.ping()
        return True
    except (RedisError, OSError, ConnectionError) as exc:
        logger.warning("redis ping failed", extra={"error": str(exc)})
        return False
