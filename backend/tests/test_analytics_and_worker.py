from app import models
from app.services.analytics import persist_click_batch
from app.services.cache import cache
from app.worker import AnalyticsWorker


def test_analytics_stream_worker_idempotency_and_privacy(client, user_headers, db_session):
    res = client.post(
        "/api/urls",
        json={"long_url": "https://example.com/analytics", "custom_alias": "track-me"},
        headers=user_headers,
    )
    assert res.status_code == 201
    url_id = res.json()["id"]

    # Trigger 2 redirects with custom user agent & referer
    for ua in [
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1",
    ]:
        r = client.get(
            "/track-me",
            headers={"User-Agent": ua, "Referer": "https://news.ycombinator.com/"},
            follow_redirects=False,
        )
        assert r.status_code == 307

    # Run Redis Stream worker once to drain stream into PostgreSQL
    worker = AnalyticsWorker(consumer_name="test-worker")
    worker.ensure_consumer_group()
    processed = worker.run_once(block_ms=100, count=50)
    assert processed == 2

    # Verify DB state & privacy (no raw IP stored!)
    clicks = (
        db_session.query(models.ClickAnalytic)
        .filter(models.ClickAnalytic.url_map_id == url_id)
        .all()
    )
    assert len(clicks) == 2
    assert {c.device_category for c in clicks} == {"Desktop", "Mobile"}
    assert all(c.referrer_domain == "news.ycombinator.com" for c in clicks)
    assert all(len(c.visitor_hash) == 64 for c in clicks)

    # Idempotency check: replaying the exact same event_id does NOT double count
    replay_event = {
        "event_id": clicks[0].event_id,
        "url_map_id": str(url_id),
        "clicked_at": clicks[0].clicked_at.isoformat(),
        "visitor_hash": clicks[0].visitor_hash,
        "referrer_domain": clicks[0].referrer_domain,
        "device_category": clicks[0].device_category,
        "browser_category": clicks[0].browser_category,
        "os_category": clicks[0].os_category,
    }
    inserted_again = persist_click_batch(db_session, [replay_event])
    assert inserted_again == 0

    url_row = db_session.query(models.URLMap).filter(models.URLMap.id == url_id).first()
    db_session.refresh(url_row)
    assert url_row.click_count == 2

    # Verify analytics endpoints
    detail = client.get("/api/urls/track-me/analytics", headers=user_headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["total_clicks"] == 2
    assert body["unique_visitors"] >= 1
    assert len(body["referrers"]) == 1
    assert body["referrers"][0]["label"] == "news.ycombinator.com"

    overview = client.get("/api/analytics/overview", headers=user_headers)
    assert overview.status_code == 200
    assert overview.json()["total_clicks"] == 2


def test_worker_dlq_on_poison_event(client, user_headers):
    worker = AnalyticsWorker(consumer_name="dlq-worker")
    worker.ensure_consumer_group()
    # Non-existent url_map_id violates FK constraint -> fails and routes to DLQ after retries
    poison_fields = {
        "event_id": "poison-event-1",
        "url_map_id": "999999999",
        "clicked_at": "2026-12-29T00:00:00+00:00",
        "visitor_hash": "abc",
    }
    msg_id = worker.redis.xadd(worker.settings.ANALYTICS_STREAM_KEY, poison_fields)
    for _ in range(worker.settings.ANALYTICS_MAX_RETRIES):
        worker.process_messages([(msg_id, poison_fields)])

    assert worker.redis.xlen(worker.settings.ANALYTICS_DLQ_KEY) == 1


def test_analytics_fallback_when_redis_down(client, user_headers, db_session, monkeypatch):
    res = client.post(
        "/api/urls",
        json={"long_url": "https://example.com/fallback-analytics", "custom_alias": "fb-click"},
        headers=user_headers,
    )
    assert res.status_code == 201
    url_id = res.json()["id"]

    monkeypatch.setattr(cache, "get_client", lambda: None)
    r = client.get("/fb-click", follow_redirects=False)
    assert r.status_code == 307

    # BackgroundTasks in TestClient runs synchronously after response -> click persisted directly!
    db_session.expire_all()
    url_row = db_session.query(models.URLMap).filter(models.URLMap.id == url_id).first()
    assert url_row.click_count == 1
