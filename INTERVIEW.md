# Interview Notes

Talking points for walking through this project out loud, plus answers
to the questions this kind of design tends to draw.

## How the Request Flows

1. A request hits `POST /chat` with `{user_id, message}`.
2. `RequestContextMiddleware` runs first: it generates a `request_id`,
   stamps it on `request.state`, starts a latency timer, and will log
   one structured JSON line when the response is done -- regardless of
   whether the route succeeds, throttles, or throws.
3. Pydantic validates the body against `ChatRequest`. Bad input never
   reaches business logic; it gets a `422` from a central handler.
4. `routes/chat.py` calls `rate_limiter.check_and_increment(user_id,
   settings)`. This does one atomic `INCR` against a per-user,
   per-UTC-day Redis key.
   - Over the limit -> `429` immediately, no LLM call is made.
   - Redis unreachable -> the limiter catches the exception itself and
     returns `allowed=True, redis_available=False`. The route doesn't
     need its own try/except for this; the failure mode is encoded in
     the return value.
5. If allowed, `LLMService.stream_chat()` opens a streaming POST to
   OpenRouter with a 20-second `httpx` timeout and yields text chunks
   as they arrive.
6. `StreamingResponse` forwards each chunk to the client as it's
   produced -- the client starts seeing text well before the full
   completion finishes.
7. On timeout or a non-200 from OpenRouter, `LLMService` yields a single
   fallback string instead of raising. The client always gets a `200`
   with *some* text; it never sees a raw provider error.
8. Back in the middleware, the access log line is emitted with
   `request_id`, `user_id`, `latency_ms`, `estimated_tokens`,
   `throttled`, `redis_available`, and `status_code`.

## Why Redis

It's the standard tool for a shared counter that needs to be atomic
across multiple app instances. A rate limiter backed by in-process
memory only works if you have exactly one process -- the moment you
scale horizontally, each instance has its own counter and the limit
becomes "N times the real limit," where N is the instance count. Redis
gives every instance a single source of truth, and `INCR` is O(1) and
atomic without needing application-level locking.

## Why Fail-Open

Because the rate limiter is a secondary concern relative to the
product's actual job (serving LLM responses). If Redis blips for 30
seconds, the choice is: (a) every user gets `429`s or `500`s for 30
seconds because a support system is down, or (b) rate limiting is
briefly disabled and the product keeps working. For an LLM gateway
where the expensive resource is the *provider* call, not Redis itself,
(b) is the better failure mode -- worst case is a short window of
unmetered usage, not a full outage.

The counter-argument (and a fair one): fail-open is a real cost control
risk if Redis outages are frequent or long, or if the LLM calls are
very expensive. A fintech billing system would likely fail *closed*.
The right choice depends on which failure is more expensive: a temporary
outage, or a temporary loss of metering. Worth saying this explicitly
in an interview -- it's a trade-off, not a universally correct answer.

## Why StreamingResponse

LLM completions can take several seconds to generate in full. If the
gateway buffers the whole response before replying, the user stares at
nothing for that entire time. Streaming forwards each token the moment
it's available, so perceived latency drops to roughly the time-to-first-
token instead of time-to-last-token. It also means a slow completion
doesn't need a proportionally larger buffer in the gateway's memory.

## Why FastAPI

Async-native, so a single worker process can hold many concurrent
streaming connections open without blocking on I/O -- exactly the
access pattern this gateway has (waiting on Redis, waiting on an
upstream HTTP stream). Built-in Pydantic validation removes a whole
category of "did the client send garbage" bugs for free, and
`StreamingResponse` is a first-class primitive rather than something
bolted on.

## Why Async

Every external call this gateway makes -- Redis, OpenRouter -- is I/O,
not CPU work. A synchronous framework would need a thread (or worker
process) per in-flight request to get any concurrency, which doesn't
scale well for long-lived streaming connections. `async`/`await` lets
one event loop juggle many concurrent streams cheaply.

## Why Middleware

Request ID generation and access logging need to happen for *every*
request, including ones that error out before reaching route code.
Putting this in a route decorator or inside each handler means it's
easy to forget on a new endpoint, and it wouldn't fire for requests
that fail validation before the handler even runs. Middleware wraps
the entire request lifecycle once, in one place.

## Why Request IDs

Once you have more than a handful of requests per second, "which log
lines belong to which request" stops being obvious from timestamps
alone -- especially with async code, where log lines from concurrent
requests interleave. A request ID threaded through every log line for
a given request (and returned in the response header) makes it
possible to grep one request's entire lifecycle out of a shared log
stream, and to correlate a client-reported error with server-side logs.

## Common Interviewer Questions and Answers

**Q: What happens if two requests from the same user arrive at the
exact same millisecond?**
A: Redis's `INCR` is atomic at the server level -- Redis is
single-threaded for command execution, so two concurrent `INCR`s on the
same key are serialized internally and always return distinct,
sequential values. There's no read-modify-write window for a race to
occur, unlike a naive `GET` then `SET`.

**Q: Why not use a sliding window or token bucket instead of a fixed
daily counter?**
A: A fixed daily counter is simpler to reason about and matches the
stated requirement ("20 requests per user per day") exactly. Sliding
window / token bucket algorithms are better if you want smoother rate
limiting (no "reset cliff" at midnight), but they add complexity
(sorted sets or Lua scripts) that isn't justified unless the product
actually needs that smoothing.

**Q: How would you scale this to multiple instances?**
A: It mostly already works -- Redis is the shared state, so any number
of stateless FastAPI instances behind a load balancer can share the
same counters. The one thing to watch is the Redis connection itself
becoming a bottleneck at very high scale, at which point you'd look at
Redis Cluster or a managed Redis with higher throughput.

**Q: What would you change to reduce the OpenRouter bill?**
A: Add token-aware limiting (currently every request costs the same "1"
against quota regardless of message length), and a circuit breaker so
that during a sustained provider outage the gateway stops sending
requests (and burning timeouts) entirely rather than retrying every
call for the full 20 seconds.

**Q: Why 20-second timeout specifically?**
A: It's the value specified in the assignment; in practice you'd tune
it based on the model's actual p99 generation time plus network
latency, balanced against how long a caller is willing to wait before
they'd rather see the fallback message.

## Curveball Questions and How to Answer Them

**Q: Your rate limiter fails open. Doesn't that mean I can bypass it by
just... taking down Redis?**
A: Correct, and that's an explicit, documented trade-off, not an
oversight. If an attacker can take down your Redis instance, rate
limiting bypass is very likely not the worst thing they can do to you.
For a system where metering *must* be enforced even during outages
(e.g. billing-critical, not just abuse-prevention), you'd fail closed
instead, or fail open with a conservative in-memory fallback limiter as
a second line of defense.

**Q: What if OpenRouter starts returning valid 200 responses but with
garbage/empty content?**
A: Right now that's not distinguished from a normal successful
response -- the gateway forwards whatever the provider sends. Detecting
"technically 200 but semantically broken" would need response-content
validation, which isn't in scope here but would be a reasonable
follow-up: e.g. treating an empty completion as a soft failure and
falling back.

**Q: Your daily limit resets at UTC midnight for everyone. Is that
fair to users in different timezones?**
A: Not perfectly -- a user in UTC+14 effectively gets their quota reset
mid-afternoon local time, while a UTC-12 user gets it near midday too,
just on the other side. Making resets timezone-aware per user is
possible (store the user's timezone, compute their local midnight) but
adds real complexity for a benefit that's mostly cosmetic; most rate
limiters (GitHub's API, for example) use a fixed reference clock for
exactly this reason.

**Q: How do you know the `estimated_tokens` field in your logs is
accurate?**
A: It isn't, deliberately -- it's a `len(text) // 4` heuristic, noted
as such in the code. It's there so log dashboards have a rough cost
signal to sort/filter by, not as a billing source of truth. Getting
exact token counts would mean running the provider's actual tokenizer,
which is more setup than a logging heuristic warrants.

**Q: Why didn't you implement authentication?**
A: It was out of scope for the assignment, and `user_id` is explicitly
taken as a caller-supplied field. In a real deployment I'd replace that
with an identity derived from a verified session or JWT so a client
can't spoof another user's `user_id` to either frame them for rate-limit
abuse or, worse, ride on a `user_id` that hasn't hit its limit yet.
