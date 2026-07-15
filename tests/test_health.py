"""Tests for /health and /ready."""
from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.anyio
async def test_health_returns_ok(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.anyio
async def test_ready_returns_ready_when_redis_up(client):
    with patch("app.routes.health.ping_redis", new=AsyncMock(return_value=True)):
        response = await client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


@pytest.mark.anyio
async def test_ready_returns_503_when_redis_down(client):
    with patch("app.routes.health.ping_redis", new=AsyncMock(return_value=False)):
        response = await client.get("/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
