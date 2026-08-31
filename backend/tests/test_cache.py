import pytest
import time
from app.services.cache_service import cache_service

@pytest.mark.asyncio
async def test_cache_set_and_get():
    await cache_service.set_url("testcode", "https://example.com", ttl_seconds=10)
    val = await cache_service.get_url("testcode")
    assert val == "https://example.com"

@pytest.mark.asyncio
async def test_cache_delete():
    await cache_service.set_url("delcode", "https://delete.me", ttl_seconds=10)
    assert await cache_service.get_url("delcode") == "https://delete.me"
    
    await cache_service.delete_url("delcode")
    assert await cache_service.get_url("delcode") is None

@pytest.mark.asyncio
async def test_cache_atomic_increment():
    c1 = await cache_service.increment_click("incr_code")
    c2 = await cache_service.increment_click("incr_code")
    assert c2 == c1 + 1

@pytest.mark.asyncio
async def test_rate_limiter():
    client_ip = "192.168.1.100"
    limit = 3
    window = 1

    # First 3 requests allowed
    assert await cache_service.check_rate_limit(client_ip, limit=limit, window_seconds=window) is True
    assert await cache_service.check_rate_limit(client_ip, limit=limit, window_seconds=window) is True
    assert await cache_service.check_rate_limit(client_ip, limit=limit, window_seconds=window) is True

    # 4th request within window blocked
    assert await cache_service.check_rate_limit(client_ip, limit=limit, window_seconds=window) is False
