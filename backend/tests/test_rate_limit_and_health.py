from app.config import get_settings


def test_health_and_observability_endpoints(client, admin_headers):
    h = client.get("/api/health")
    assert h.status_code == 200
    body = h.json()
    assert body["dependencies"]["database"]["status"] == "healthy"
    assert body["dependencies"]["redis"]["status"] == "healthy"

    assert client.get("/api/health/live").status_code == 200
    assert client.get("/api/health/ready").status_code == 200

    m_json = client.get("/api/metrics")
    assert m_json.status_code == 200
    assert "cache" in m_json.json()

    m_prom = client.get("/metrics")
    assert m_prom.status_code == 200
    assert "url_shortener_cache_hit_ratio" in m_prom.text

    admin_analytics = client.get("/api/admin/analytics", headers=admin_headers)
    assert admin_analytics.status_code == 200
    assert admin_analytics.json()["system_status"] == "Operational"


def test_rate_limiting_enforced(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_PER_MIN", 3)

    for _ in range(3):
        res = client.post(
            "/api/auth/login",
            json={"username": "missing", "password": "wrong"},
        )
        assert res.status_code == 401
        assert "X-RateLimit-Limit" in res.headers

    blocked = client.post(
        "/api/auth/login",
        json={"username": "missing", "password": "wrong"},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
