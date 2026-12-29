from datetime import datetime, timedelta, timezone

from app import models
from app.services.cache import cache
from app.services.metrics import metrics


def test_redirect_cache_hit_miss_invalidation_and_statuses(client, user_headers):
    # Create permanent 301 link
    res = client.post(
        "/api/urls",
        json={
            "long_url": "https://example.com/v1",
            "custom_alias": "cache-test",
            "redirect_type": 301,
        },
        headers=user_headers,
    )
    assert res.status_code == 201

    # 1. Cache Hit immediately after creation
    r1 = client.get("/cache-test", follow_redirects=False)
    assert r1.status_code == 301
    assert r1.headers["location"] == "https://example.com/v1"
    assert metrics.snapshot()["cache"]["hits"] >= 1

    # 2. Clear Redis -> Cache Miss -> DB populates cache -> next request is Cache Hit
    cache.invalidate_url("cache-test")
    before_misses = metrics.snapshot()["cache"]["misses"]
    r2 = client.get("/cache-test", follow_redirects=False)
    assert r2.status_code == 301
    assert metrics.snapshot()["cache"]["misses"] == before_misses + 1

    before_hits = metrics.snapshot()["cache"]["hits"]
    r3 = client.get("/cache-test", follow_redirects=False)
    assert r3.status_code == 301
    assert metrics.snapshot()["cache"]["hits"] == before_hits + 1

    # 3. Update URL -> cache must not serve stale v1
    upd = client.patch(
        "/api/urls/cache-test",
        json={"long_url": "https://example.com/v2", "redirect_type": 307},
        headers=user_headers,
    )
    assert upd.status_code == 200
    r4 = client.get("/cache-test", follow_redirects=False)
    assert r4.status_code == 307
    assert r4.headers["location"] == "https://example.com/v2"

    # 4. Disable URL -> returns 410
    dis = client.patch(
        "/api/urls/cache-test/status",
        json={"is_active": False},
        headers=user_headers,
    )
    assert dis.status_code == 200
    r5 = client.get("/cache-test", follow_redirects=False)
    assert r5.status_code == 410

    # 5. Re-enable then delete -> returns 404
    client.patch("/api/urls/cache-test/status", json={"is_active": True}, headers=user_headers)
    assert client.get("/cache-test", follow_redirects=False).status_code == 307
    del_res = client.delete("/api/urls/cache-test", headers=user_headers)
    assert del_res.status_code == 200
    assert client.get("/cache-test", follow_redirects=False).status_code == 404


def test_expired_url_returns_410_and_invalidates_cache(client, user_headers, db_session):
    res = client.post(
        "/api/urls",
        json={"long_url": "https://example.com/exp", "custom_alias": "exp-link"},
        headers=user_headers,
    )
    assert res.status_code == 201

    # Force expiration in past in DB and also inject stale expired record in cache
    row = db_session.query(models.URLMap).filter(models.URLMap.short_code == "exp-link").first()
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db_session.commit()

    cache.set_url_record(
        "exp-link",
        {
            "url_map_id": row.id,
            "long_url": row.long_url,
            "redirect_type": 307,
            "is_active": True,
            "expires_at": row.expires_at.isoformat(),
        },
        ttl_seconds=60,
    )

    r = client.get("/exp-link", follow_redirects=False)
    assert r.status_code == 410


def test_redis_outage_falls_back_gracefully_to_postgresql(client, user_headers, monkeypatch):
    res = client.post(
        "/api/urls",
        json={"long_url": "https://example.com/resilient", "custom_alias": "fallback-ok"},
        headers=user_headers,
    )
    assert res.status_code == 201

    # Simulate total Redis outage
    monkeypatch.setattr(cache, "get_client", lambda: None)

    r = client.get("/fallback-ok", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "https://example.com/resilient"

    snap = metrics.snapshot()
    assert snap["cache"]["errors"] >= 1
    assert snap["cache"]["db_fallbacks"] >= 1
