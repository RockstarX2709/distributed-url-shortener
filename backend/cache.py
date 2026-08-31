import os
import redis
from typing import Optional

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Setup redis client with safety handling if connection fails
r_client = None
try:
    r_client = redis.Redis.from_url(REDIS_URL, socket_connect_timeout=2, decode_responses=True)
    # Ping test
    r_client.ping()
except Exception as e:
    print(f"Warning: Redis cache not available ({e}). Running URL Shortener with direct DB persistent fallback.")
    r_client = None

def get_url(short_code: str) -> Optional[str]:
    """Retrieve long URL from Redis cache. Falls back to None on cache miss or connection error."""
    if not r_client:
        return None
    try:
        return r_client.get(f"url:{short_code}")
    except Exception as e:
        print(f"Redis cache read error: {e}")
        return None

def set_url(short_code: str, long_url: str, expire_seconds: Optional[int] = None) -> bool:
    """Cache short-to-long URL mapping in Redis."""
    if not r_client:
        return False
    try:
        if expire_seconds:
            return r_client.set(f"url:{short_code}", long_url, ex=expire_seconds)
        else:
            return r_client.set(f"url:{short_code}", long_url)
    except Exception as e:
        print(f"Redis cache write error: {e}")
        return False

def invalidate_url(short_code: str) -> bool:
    """Invalidate cached short code mapping."""
    if not r_client:
        return False
    try:
        return bool(r_client.delete(f"url:{short_code}"))
    except Exception as e:
        print(f"Redis cache delete error: {e}")
        return False
