import json
import time
import logging
from typing import Optional, Dict, Any
import redis.asyncio as redis
from app.core.config import settings

logger = logging.getLogger(__name__)

class CacheService:
    def __init__(self):
        self.redis_client: Optional[redis.Redis] = None
        self._fallback_cache: Dict[str, tuple[str, float]] = {} # (value, expire_at)
        self._fallback_counters: Dict[str, int] = {}
        self._fallback_rate_limits: Dict[str, list[float]] = {}

    async def connect(self):
        if settings.REDIS_ENABLED:
            try:
                self.redis_client = redis.from_url(
                    settings.REDIS_URL, 
                    decode_responses=True,
                    socket_connect_timeout=2.0
                )
                await self.redis_client.ping()
                logger.info("[CacheService] Connected to Redis successfully.")
            except Exception as e:
                logger.warning(f"[CacheService] Redis connection failed, using in-memory fallback cache: {e}")
                self.redis_client = None

    async def disconnect(self):
        if self.redis_client:
            await self.redis_client.close()

    async def is_healthy(self) -> bool:
        if not self.redis_client:
            return False
        try:
            return await self.redis_client.ping()
        except Exception:
            return False

    async def get_url(self, short_code: str) -> Optional[str]:
        """Sub-millisecond lookup for cached destination URL"""
        key = f"url:{short_code}"
        if self.redis_client:
            try:
                return await self.redis_client.get(key)
            except Exception as e:
                logger.error(f"[CacheService] Redis get error: {e}")

        # Fallback
        if key in self._fallback_cache:
            val, expire_at = self._fallback_cache[key]
            if expire_at == 0 or expire_at > time.time():
                return val
            else:
                del self._fallback_cache[key]
        return None

    async def set_url(self, short_code: str, original_url: str, ttl_seconds: int = settings.DEFAULT_CACHE_TTL_SECONDS) -> bool:
        """Stores short code -> original_url mapping with TTL"""
        key = f"url:{short_code}"
        if self.redis_client:
            try:
                if ttl_seconds > 0:
                    await self.redis_client.set(key, original_url, ex=ttl_seconds)
                else:
                    await self.redis_client.set(key, original_url)
                return True
            except Exception as e:
                logger.error(f"[CacheService] Redis set error: {e}")

        # Fallback
        expire_at = time.time() + ttl_seconds if ttl_seconds > 0 else 0
        self._fallback_cache[key] = (original_url, expire_at)
        return True

    async def delete_url(self, short_code: str) -> bool:
        """Invalidates cache on URL update or deletion"""
        key = f"url:{short_code}"
        if self.redis_client:
            try:
                await self.redis_client.delete(key)
                return True
            except Exception as e:
                logger.error(f"[CacheService] Redis delete error: {e}")

        self._fallback_cache.pop(key, None)
        return True

    async def increment_click(self, short_code: str) -> int:
        """Atomic Redis counter increment"""
        key = f"clicks:{short_code}"
        if self.redis_client:
            try:
                return await self.redis_client.incr(key)
            except Exception as e:
                logger.error(f"[CacheService] Redis incr error: {e}")

        current = self._fallback_counters.get(key, 0) + 1
        self._fallback_counters[key] = current
        return current

    async def check_rate_limit(self, identifier: str, limit: int = settings.RATE_LIMIT_PER_MINUTE, window_seconds: int = 60) -> bool:
        """
        Sliding-window rate limiter. Returns True if allowed, False if limit exceeded.
        """
        now = time.time()
        key = f"ratelimit:{identifier}"

        if self.redis_client:
            try:
                # Use sorted set for sliding window
                pipe = self.redis_client.pipeline()
                pipe.zremrangebyscore(key, 0, now - window_seconds)
                pipe.zadd(key, {str(now): now})
                pipe.zcard(key)
                pipe.expire(key, window_seconds)
                results = await pipe.execute()
                current_count = results[2]
                return current_count <= limit
            except Exception as e:
                logger.error(f"[CacheService] Rate limit error: {e}")

        # Fallback in-memory sliding window
        window_start = now - window_seconds
        timestamps = self._fallback_rate_limits.get(key, [])
        valid_timestamps = [t for t in timestamps if t > window_start]
        valid_timestamps.append(now)
        self._fallback_rate_limits[key] = valid_timestamps
        return len(valid_timestamps) <= limit

cache_service = CacheService()
