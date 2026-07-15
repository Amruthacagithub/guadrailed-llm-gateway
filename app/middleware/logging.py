"""
Request ID + structured access logging middleware.

Every request gets a UUID4 request_id, stamped onto request.state so
route handlers can attach it to their own log lines, and echoed back as
an X-Request-ID response header for client-side correlation.
"""
from __future__ import annotations

import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.utils.logger import get_logger

logger = get_logger("app.access")

REQUEST_ID_HEADER = "X-Request-ID"


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attaches a request ID and logs one structured line per request."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        request.state.throttled = False
        request.state.redis_available = True
        request.state.estimated_tokens = 0
        request.state.user_id = None

        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.exception(
                "unhandled exception",
                extra={
                    "request_id": request_id,
                    "user_id": getattr(request.state, "user_id", None),
                    "latency_ms": latency_ms,
                    "path": request.url.path,
                },
            )
            raise

        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers[REQUEST_ID_HEADER] = request_id

        logger.info(
            "request completed",
            extra={
                "request_id": request_id,
                "user_id": getattr(request.state, "user_id", None),
                "latency_ms": latency_ms,
                "estimated_tokens": getattr(request.state, "estimated_tokens", 0),
                "throttled": getattr(request.state, "throttled", False),
                "redis_available": getattr(request.state, "redis_available", True),
                "status_code": response.status_code,
                "path": request.url.path,
                "method": request.method,
            },
        )
        return response
