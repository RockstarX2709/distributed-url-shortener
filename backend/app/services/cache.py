"""Resilient Redis cache-aside client with circuit breaker, stampede lock, and HyperLogLog."""

import json
import time
import uuid
from typing import Any, Dict, Optional

import redis
from redis.exceptions import RedisError

from app.config import get_settings
from app.logging_config import logger
from app.services.metrics import metrics

NEGATIVE_SENTINEL = "__NOT_FOUND__"


class ResilientRedisCache:
    """Cache-aside Redis wrapper with automatic circuit breaker and PostgreSQL fallback."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._pool: Optional[redis.ConnectionPool] = None
        self._client: Optional[redis.Redis] = None
        self._circuit_open_until: float = 0.0
        self._last_error: Optional[str] = None
        self._init_client()

    def _init_client(self) -> None:
        try:
            self._pool = redis.ConnectionPool.from_url(
                self._settings.REDIS_URL,
                socket_timeout=self._settings.REDIS_SOCKET_TIMEOUT,
                socket_connect_timeout=self._settings.REDIS_CONNECT_TIMEOUT,
                health_check_interval=30,
                decode_responses=True,
                max_connections=100,
            )
            self._client = redis.Redis(connection_pool=self._pool)
        except Exception as exc:
            self._last_error = str(exc)
            self._client = None

    def get_client(self) -> Optional[redis.Redis]:
        """Return active Redis client unless circuit breaker is currently open."""
        now = time.monotonic()
        if now < self._circuit_open_until:
            return None
        if self._client is None:
            self._init_client()
        return self._client

    def _trip_circuit(self, exc: Exception) -> None:
        self._last_error = str(exc)
        self._circuit_open_until = time.monotonic() + self._settings.REDIS_CIRCUIT_BREAKER_SECONDS
        metrics.inc("cache_errors")
        logger.warning(
            "Redis unavailable; circuit breaker opened",
            extra={"extra_fields": {"error": str(exc)}},
        )

    def force_reconnect(self) -> None:
        self._circuit_open_until = 0.0
        self._init_client()

    @staticmethod
    def _url_key(short_code: str) -> str:
        return f"url:v1:{short_code}"

    @staticmethod
    def _lock_key(short_code: str) -> str:
        return f"lock:url:{short_code}"

    @staticmethod
    def _uv_key(short_code: str) -> str:
        return f"hll:uv:{short_code}"

    def get_url_record(self, short_code: str) -> tuple[Optional[Dict[str, Any]], str]:
        """Look up short_code in Redis.

        Returns (record, status) where status is one of:
        - 'hit': valid cached URL record
        - 'negative_hit': cached 404 sentinel
        - 'miss': not in cache
        - 'error': Redis unavailable (fallback to DB)
        """
        client = self.get_client()
        if client is None:
            metrics.inc("cache_errors")
            return None, "error"

        start = time.perf_counter()
        try:
            raw = client.get(self._url_key(short_code))
            metrics.observe_latency("cache_lookup_ms", (time.perf_counter() - start) * 1000)
            if raw is None:
                metrics.inc("cache_misses")
                return None, "miss"
            if raw == NEGATIVE_SENTINEL:
                metrics.inc("cache_negative_hits")
                return None, "negative_hit"
            metrics.inc("cache_hits")
            return json.loads(raw), "hit"
        except (RedisError, json.JSONDecodeError, OSError) as exc:
            metrics.observe_latency("cache_lookup_ms", (time.perf_counter() - start) * 1000)
            self._trip_circuit(exc)
            return None, "error"

    def set_url_record(
        self, short_code: str, record: Dict[str, Any], ttl_seconds: Optional[int] = None
    ) -> bool:
        client = self.get_client()
        if client is None:
            return False
        ttl = ttl_seconds if ttl_seconds is not None else self._settings.REDIS_CACHE_TTL_SECONDS
        ttl = max(1, min(ttl, self._settings.REDIS_CACHE_TTL_SECONDS))
        try:
            client.set(self._url_key(short_code), json.dumps(record), ex=ttl)
            return True
        except (RedisError, OSError) as exc:
            self._trip_circuit(exc)
            return False

    def set_negative_cache(self, short_code: str) -> bool:
        client = self.get_client()
        if client is None:
            return False
        try:
            client.set(
                self._url_key(short_code),
                NEGATIVE_SENTINEL,
                ex=self._settings.REDIS_NEGATIVE_TTL_SECONDS,
            )
            return True
        except (RedisError, OSError) as exc:
            self._trip_circuit(exc)
            return False

    def invalidate_url(self, short_code: str) -> bool:
        client = self.get_client()
        if client is None:
            return False
        try:
            client.delete(self._url_key(short_code))
            return True
        except (RedisError, OSError) as exc:
            self._trip_circuit(exc)
            return False

    def acquire_lock(self, short_code: str) -> Optional[str]:
        """Acquire a short-lived stampede-prevention lock; returns token or None."""
        client = self.get_client()
        if client is None:
            return None
        token = uuid.uuid4().hex
        try:
            acquired = client.set(
                self._lock_key(short_code),
                token,
                nx=True,
                ex=self._settings.REDIS_LOCK_TTL_SECONDS,
            )
            return token if acquired else None
        except (RedisError, OSError):
            return None

    def release_lock(self, short_code: str, token: Optional[str]) -> None:
        if not token:
            return
        client = self.get_client()
        if client is None:
            return
        lua = (
            "if redis.call('get', KEYS[1]) == ARGV[1] then "
            "return redis.call('del', KEYS[1]) else return 0 end"
        )
        try:
            client.eval(lua, 1, self._lock_key(short_code), token)
        except (RedisError, OSError):
            pass

    def record_unique_visitor(self, short_code: str, visitor_hash: str) -> None:
        """Approximate unique visitor tracking using Redis HyperLogLog (O(1), 12KB max)."""
        client = self.get_client()
        if client is None:
            return
        try:
            client.pfadd(self._uv_key(short_code), visitor_hash)
        except (RedisError, OSError):
            pass

    def get_unique_visitor_count(self, short_code: str) -> Optional[int]:
        client = self.get_client()
        if client is None:
            return None
        try:
            return int(client.pfcount(self._uv_key(short_code)))
        except (RedisError, OSError):
            return None

    def check_health(self) -> Dict[str, Any]:
        now = time.monotonic()
        circuit_open = now < self._circuit_open_until
        start = time.perf_counter()
        try:
            if self._client is None:
                self._init_client()
            assert self._client is not None
            self._client.ping()
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            self._circuit_open_until = 0.0
            self._last_error = None
            return {
                "status": "healthy",
                "latency_ms": latency_ms,
                "circuit_breaker": "closed",
            }
        except Exception as exc:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return {
                "status": "degraded",
                "latency_ms": latency_ms,
                "circuit_breaker": "open" if circuit_open else "tripped",
                "error": str(exc),
                "fallback": "postgresql",
            }


cache = ResilientRedisCache()
