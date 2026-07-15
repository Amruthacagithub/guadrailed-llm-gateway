"""Shared pytest fixtures."""
import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    """Restrict the anyio pytest plugin to asyncio (skip trio, which we don't ship)."""
    return "asyncio"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        openrouter_api_key="test-key",
        redis_url="redis://localhost:6379/15",  
        daily_limit=3,
        request_timeout=5.0,
    )


@pytest.fixture
async def client():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
