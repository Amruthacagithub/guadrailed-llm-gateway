"""POST /chat -- the gateway's main endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.config import Settings, get_settings
from app.models.schemas import ChatRequest, RateLimitResponse
from app.services.llm_service import LLMService, estimate_tokens
from app.services.rate_limiter import check_and_increment
from app.utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["chat"])


def get_llm_service(settings: Settings = Depends(get_settings)) -> LLMService:
    """DI hook so tests can swap in a fake LLMService without patching internals."""
    return LLMService(settings)


@router.post("/chat")
async def chat(
    payload: ChatRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    llm_service: LLMService = Depends(get_llm_service),
):
    """Stream a chat completion for the caller, subject to the daily rate limit.

    Flow:
    1. Check + increment the caller's daily counter in Redis (fail-open
       if Redis is down).
    2. If over the limit, return 429 immediately -- no LLM call is made.
    3. Otherwise, stream tokens back as they arrive from OpenRouter.
    """
    request.state.user_id = payload.user_id
    request_id = getattr(request.state, "request_id", "unknown")

    rate_result = await check_and_increment(payload.user_id, settings)
    request.state.redis_available = rate_result.redis_available

    if not rate_result.allowed:
        request.state.throttled = True
        logger.info(
            "request throttled",
            extra={
                "request_id": request_id,
                "user_id": payload.user_id,
                "current_count": rate_result.current_count,
                "limit": rate_result.limit,
            },
        )
        body = RateLimitResponse(
            detail=f"Daily limit of {rate_result.limit} requests reached. Try again tomorrow.",
            limit=rate_result.limit,
            retry_after_seconds=rate_result.retry_after_seconds,
        )
        return JSONResponse(
            status_code=429,
            content=body.model_dump(),
            headers={"Retry-After": str(rate_result.retry_after_seconds)},
        )

    request.state.estimated_tokens = estimate_tokens(payload.message)

    token_stream = llm_service.stream_chat(
        user_id=payload.user_id, message=payload.message, request_id=request_id
    )
    return StreamingResponse(token_stream, media_type="text/plain")
