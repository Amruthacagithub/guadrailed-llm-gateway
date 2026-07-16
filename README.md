# Guardrailed LLM Gateway

A production-oriented FastAPI service that acts as a gateway in front of an LLM. It streams responses to clients while enforcing per-user daily request limits, gracefully handling failures, and exposing health and readiness endpoints.

This project was built as part of the Praxy Software Engineer Intern take-home assignment.

---

# Features

- ✅ Streaming chat responses
- ✅ Per-user daily rate limiting using Redis
- ✅ Atomic request counting (safe under concurrent requests)
- ✅ Fail-open behavior if Redis becomes unavailable
- ✅ Graceful timeout and fallback when the LLM fails
- ✅ Health and readiness endpoints
- ✅ Structured JSON logging
- ✅ Dockerized deployment

---

# Architecture

```
                 Client
                    │
                    ▼
            FastAPI (/chat)
                    │
                    ▼
        Request Validation
          (Pydantic Model)
                    │
                    ▼
        Redis Daily Rate Limit
                    │
        ┌───────────┴───────────┐
        │                       │
        ▼                       ▼
   Over Limit              Within Limit
     HTTP 429                    │
                                 ▼
                     OpenRouter Streaming API
                                 │
                     ┌───────────┴────────────┐
                     │                        │
                     ▼                        ▼
              Stream Tokens          Timeout / Error
                     │                        │
                     ▼                        ▼
              Client Response     Friendly Fallback Message
                                 │
                                 ▼
                     Structured JSON Logging
```

---

# Request Flow

Every request follows the same pipeline:

1. FastAPI receives the request.
2. Input is validated using Pydantic.
3. Redis checks and increments the user's daily request counter.
4. If the limit is exceeded, the service immediately returns HTTP 429.
5. Otherwise, the request is forwarded to OpenRouter.
6. Generated tokens are streamed directly to the client.
7. If the LLM times out or fails, a friendly fallback message is returned.
8. Structured logs are written containing request latency, estimated tokens, and throttling information.

---

# Project Structure

```
app/
│
├── api/
│   └── routes.py
│
├── services/
│   ├── llm_service.py
│   └── rate_limiter.py
│
├── utils/
│   └── logger.py
│
├── config.py
├── dependencies.py
└── main.py

Dockerfile
docker-compose.yml
requirements.txt
README.md
```

---

# Tech Stack

- FastAPI
- Python
- Redis
- OpenRouter
- HTTPX
- Docker
- Uvicorn

---

# Environment Variables

Create a `.env` file.

```env
OPENROUTER_API_KEY=YOUR_API_KEY

OPENROUTER_MODEL=deepseek/deepseek-chat-v3-0324

OPENROUTER_BASE_URL=https://openrouter.ai/api/v1/chat/completions

REDIS_URL=redis://redis:6379

DAILY_LIMIT=20

REQUEST_TIMEOUT=20
```

---

# Running Locally

## Clone

```bash
git clone https://github.com/Amruthacagithub/guadrailed-llm-gateway
cd project
```

---

## Create virtual environment

```bash
python -m venv venv
source venv/bin/activate
```

---

## Install dependencies

```bash
pip install -r requirements.txt
```

---

## Start Redis

Using Docker

```bash
docker compose up redis
```

---

## Run FastAPI

```bash
uvicorn app.main:app --reload
```

Open

```
http://localhost:8000/docs
```

---

# Running with Docker

```bash
docker compose up --build
```

---

# API Endpoints

## POST /chat

Streams a response from the LLM.

Request

```json
{
    "user_id":"amrutha",
    "message":"Hello"
}
```

Behavior

- Checks Redis daily budget.
- Rejects over-budget users with HTTP 429.
- Streams LLM tokens.
- Returns a friendly fallback if the LLM fails.

---

## GET /health

Liveness probe.

Example

```json
{
    "status":"ok"
}
```

---

## GET /ready

Readiness probe.

Checks Redis connectivity.

Example

```json
{
    "status":"ready"
}
```

---

# Why FastAPI?

FastAPI was chosen because it provides:

- Native asynchronous programming
- Efficient streaming support
- Automatic request validation
- Interactive Swagger documentation
- High performance for I/O-bound applications

---

# Decisions & Trade-offs

## Streaming

Instead of waiting for the full LLM completion, responses are streamed token-by-token to reduce time-to-first-byte and improve user experience.

---

## Redis Rate Limiting

Redis provides atomic increment operations, allowing concurrent requests from the same user without race conditions.

The rate limiter tracks:

```
user_id + current_date
```

Example

```
amrutha:2026-07-16
```

---

## Fail Open

If Redis becomes unavailable, the service continues serving requests instead of returning HTTP 500.

Reason:

Availability is prioritized over temporarily disabling rate limiting.

---

## Graceful LLM Failure

Instead of exposing upstream exceptions or hanging indefinitely, users receive a short fallback message.

This keeps the API predictable and user-friendly.

---

## Structured Logging

Each request records:

- Request ID
- User ID
- Latency
- Estimated token count
- Throttling status

These logs make debugging and monitoring significantly easier.

---

# What I Deliberately Left Out

Given the time constraints, I intentionally excluded:

- Authentication / Authorization
- Conversation history
- Token-based billing
- Multiple LLM providers
- Retry policies
- Circuit breakers
- Metrics dashboards
- Kubernetes deployment
- Persistent databases

These are valuable production features but were outside the assignment scope.

---

# What I Would Do With 10× More Time

If this service were to evolve further, I would add:

- JWT authentication
- Multi-provider LLM failover
- Circuit breakers
- Exponential backoff retries
- Token-based rate limiting
- Prometheus metrics
- Grafana dashboards
- OpenTelemetry tracing
- Conversation persistence
- Load testing
- Chaos testing
- CI/CD pipeline
- Kubernetes deployment

---

# Three Failure Modes I'm Most Concerned About

## 1. Redis Failure

Without Redis, rate limiting cannot be enforced.

Current behavior:

- Log warning
- Fail open
- Continue serving requests

---

## 2. LLM Provider Failure

The provider may timeout or become unavailable.

Current behavior:

- Friendly fallback message
- No stack traces
- No hanging requests

---

## 3. Sudden Traffic Spikes

A large number of concurrent requests could increase latency and infrastructure costs.

Future improvements:

- Queueing
- Autoscaling
- Circuit breakers
- Token-aware budgeting

---

# Testing

The following scenarios were verified.

✅ Streaming responses

✅ Daily rate limiting

✅ Concurrent Redis updates

✅ Redis fail-open behavior

✅ LLM timeout handling

✅ Graceful fallback responses

✅ Health endpoint

✅ Readiness endpoint

✅ Structured logging

✅ Docker deployment

---

# Deployment

Live URL

```
https://guadrailed-llm-gateway.onrender.com/
```

GitHub Repository

```
https://github.com/Amruthacagithub/guadrailed-llm-gateway
```

Loom Walkthrough

```
https://www.loom.com/share/0ab7d1f475c9457e9d9b4a908a60397f?t=245
https://www.loom.com/share/629c4435c3ce4330a951921630d1292e 
https://www.loom.com/share/45889980bc5643c99e78e5a2c7b62572               
```

---

# Conclusion

This project demonstrates a production-oriented LLM gateway focused on reliability, graceful degradation, observability, and low-latency streaming.

Rather than maximizing features, the implementation prioritizes resilience, predictable behavior under failure, and clean operational practices—qualities that are critical for real-world AI applications.

```
Client → FastAPI → Redis → OpenRouter → Streaming Response → Logs
```
