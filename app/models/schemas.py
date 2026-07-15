"""Pydantic models shared across routes and services."""
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """Incoming payload for POST /chat."""

    user_id: str = Field(..., min_length=1, max_length=128, description="Caller-supplied user identifier")
    message: str = Field(..., min_length=1, max_length=8000, description="User's chat message")


class HealthResponse(BaseModel):
    """Response body for GET /health."""

    status: str = "ok"


class ReadyResponse(BaseModel):
    """Response body for GET /ready."""

    status: str = "ready"


class ErrorResponse(BaseModel):
    """Standard shape for error responses across the API."""

    error: str
    detail: str | None = None
    request_id: str | None = None


class RateLimitResponse(BaseModel):
    """429 payload returned when a user exceeds their daily quota."""

    error: str = "rate_limit_exceeded"
    detail: str
    limit: int
    retry_after_seconds: int
