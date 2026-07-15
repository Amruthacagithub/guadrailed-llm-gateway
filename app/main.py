"""FastAPI application entrypoint."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.middleware.logging import RequestContextMiddleware
from app.models.schemas import ErrorResponse
from app.routes import chat, health
from app.services.redis_client import close_redis_pool, get_redis_client
from app.utils.logger import configure_logging, get_logger

configure_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown hooks.

    We don't hard-fail startup if Redis is unreachable -- the rate
    limiter fails open, so the gateway should still boot and serve
    traffic (just without rate limiting) if Redis is temporarily down.
    """
    settings = get_settings()
    logger.info(
        "starting up",
        extra={"app_name": settings.app_name, "environment": settings.environment},
    )
    try:
        client = get_redis_client()
        await client.ping()
        logger.info("redis connection verified at startup")
    except Exception as exc:  
        logger.warning("redis unreachable at startup, continuing anyway", extra={"error": str(exc)})

    yield

    logger.info("shutting down")
    await close_redis_pool()


def create_app() -> FastAPI:
    """Application factory. Keeps import-time side effects out of module scope."""
    app = FastAPI(
        title="Guardrailed LLM Gateway",
        description="A rate-limited, fail-open streaming gateway in front of an LLM provider.",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(RequestContextMiddleware)

    app.include_router(health.router)
    app.include_router(chat.router)

    register_exception_handlers(app)
    return app


def register_exception_handlers(app: FastAPI) -> None:
    """Centralized exception handling so route code stays free of try/except noise."""

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=ErrorResponse(
                error="validation_error",
                detail="The request body did not match the expected schema.",
                request_id=request_id,
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.exception("unhandled exception in route", extra={"request_id": request_id})
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error="internal_error",
                detail="Something went wrong on our end.",
                request_id=request_id,
            ).model_dump(),
        )


app = create_app()
