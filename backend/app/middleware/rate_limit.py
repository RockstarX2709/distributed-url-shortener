"""Distributed Redis rate limiter with graceful in-memory fallback."""

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

from fastapi import HTTPException, Request, Response, status
from redis.exceptions import RedisError

from app.config import get_settings
from app.services.cache import cache
from app.services.metrics import metrics


class InMemoryWindowLimiter:
    """Fallback per-process sliding window limiter used when Redis is unavailable."""

    def __init__(self) -> None:
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int = 60) -> Tuple[bool, int, int]:
        now = time.time()
        cutoff = now - window_seconds
        with self._lock:
            q = self._buckets[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                reset = max(1, int(q[0] + window_seconds - now))
                return False, 0, reset
            q.append(now)
            remaining = max(0, limit - len(q))
            return True, remaining, window_seconds

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_fallback_limiter = InMemoryWindowLimiter()


def get_client_ip(request: Request) -> str:
    settings = get_settings()
    if settings.TRUST_PROXY_HEADERS:
        xff = request.headers.get("x-forwarded-for")
        if xff:
            return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def check_rate_limit(bucket: str, identifier: str, limit: int, window_seconds: int = 60) -> Tuple[bool, int, int]:
    """Check distributed rate limit via Redis atomic counter, falling back to local memory."""
    now = int(time.time())
    window_slot = now // window_seconds
    reset_in = window_seconds - (now % window_seconds)
    redis_key = f"rl:{bucket}:{identifier}:{window_slot}"

    client = cache.get_client()
    if client is not None:
        try:
            pipe = client.pipeline()
            pipe.incr(redis_key)
            pipe.expire(redis_key, window_seconds + 2)
            count, _ = pipe.execute()
            count = int(count)
            remaining = max(0, limit - count)
            return count <= limit, remaining, reset_in
        except (RedisError, OSError):
            pass

    return _fallback_limiter.check(f"{bucket}:{identifier}", limit, window_seconds)


def reset_fallback_rate_limiter() -> None:
    _fallback_limiter.reset()


def rate_limit(bucket: str):
    """FastAPI dependency enforcing per-bucket rate limits."""

    def _dependency(request: Request, response: Response) -> None:
        settings = get_settings()
        if not settings.RATE_LIMIT_ENABLED:
            return

        limits = {
            "auth": settings.RATE_LIMIT_AUTH_PER_MIN,
            "write": settings.RATE_LIMIT_WRITE_PER_MIN,
            "read": settings.RATE_LIMIT_READ_PER_MIN,
            "redirect": settings.RATE_LIMIT_REDIRECT_PER_MIN,
        }
        limit = limits.get(bucket, settings.RATE_LIMIT_READ_PER_MIN)
        identifier = get_client_ip(request)

        allowed, remaining, reset_in = check_rate_limit(bucket, identifier, limit)
        rl_headers = {
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": str(remaining),
            "X-RateLimit-Reset": str(reset_in),
        }
        request.state.rate_limit_headers = rl_headers
        for hk, hv in rl_headers.items():
            response.headers[hk] = hv

        if not allowed:
            metrics.inc("rate_limited_429")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please retry later.",
                headers={
                    "Retry-After": str(reset_in),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(reset_in),
                },
            )

    return _dependency
