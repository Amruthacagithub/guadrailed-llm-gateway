"""
Redis connection management.

A single module-level pool is created lazily and reused across the app's
lifetime. We deliberately keep this thin -- callers (rate_limiter, /ready)
are responsible for handling connection failures, this module just hands
out clients.
"""
from __future__ import annotations

import redis.asyncio as redis

from app.config import get_settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

_pool: redis.ConnectionPool | None = None


def get_redis_pool() -> redis.ConnectionPool:
    """Return the process-wide Redis connection pool, creating it on first use."""
    global _pool
    if _pool is None:
        settings = get_settings()
        _pool = redis.ConnectionPool.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
    return _pool


def get_redis_client() -> redis.Redis:
    """Return a Redis client bound to the shared pool.

    redis-py clients are cheap and safe to create per-call when backed by
    a pool, so we don't bother caching the client itself.
    """
    return redis.Redis(connection_pool=get_redis_pool())


async def close_redis_pool() -> None:
    """Disconnect the pool on application shutdown."""
    global _pool
    if _pool is not None:
        await _pool.disconnect()
        _pool = None
        logger.info("redis pool closed")
