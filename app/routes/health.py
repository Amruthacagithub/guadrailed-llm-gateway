"""Liveness and readiness endpoints."""
from fastapi import APIRouter, Response, status

from app.models.schemas import HealthResponse, ReadyResponse
from app.services.rate_limiter import ping_redis

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Liveness probe. Intentionally has zero dependencies.

    If this endpoint is slow or failing, the process itself is broken --
    not a downstream dependency. Kubernetes/Railway/Render should restart
    the container based on this.
    """
    return HealthResponse()


@router.get("/ready", response_model=ReadyResponse)
async def ready(response: Response) -> ReadyResponse:
    """Readiness probe. Confirms the app can actually serve traffic.

    Checks Redis specifically because that's the one dependency that,
    if unreachable for an extended period, indicates something is wrong
    with the environment (as opposed to a single flaky request, which
    the rate limiter already fails open on).
    """
    redis_ok = await ping_redis()
    if not redis_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadyResponse(status="not_ready")
    return ReadyResponse()
