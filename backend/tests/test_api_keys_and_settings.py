from app import models


def test_api_key_auth_creation_usage_and_revocation(client, user_headers, db_session):
    create_res = client.post(
        "/api/keys",
        json={"name": "CI Automation", "expires_in_days": 30},
        headers=user_headers,
    )
    assert create_res.status_code == 201
    payload = create_res.json()
    raw_key = payload["api_key"]
    assert raw_key.startswith("dus_")
    key_id = payload["id"]

    # Stored hashed in DB, never plaintext
    db_key = db_session.query(models.APIKey).filter(models.APIKey.id == key_id).first()
    assert db_key.key_hash != raw_key

    # List API keys does not expose plaintext or hash
    list_res = client.get("/api/keys", headers=user_headers)
    assert list_res.status_code == 200
    assert "api_key" not in list_res.json()[0]
    assert "key_hash" not in list_res.json()[0]

    # Authenticate URL creation via X-API-Key
    url_res = client.post(
        "/api/urls",
        json={"long_url": "https://example.com/via-key"},
        headers={"X-API-Key": raw_key},
    )
    assert url_res.status_code == 201

    # Revoke key -> subsequent use rejected with 401
    rev_res = client.delete(f"/api/keys/{key_id}", headers=user_headers)
    assert rev_res.status_code == 200

    rejected = client.get("/api/urls", headers={"X-API-Key": raw_key})
    assert rejected.status_code == 401


def test_user_settings_get_and_update(client, user_headers):
    get_res = client.get("/api/settings", headers=user_headers)
    assert get_res.status_code == 200
    assert get_res.json()["default_redirect_type"] == 307

    upd = client.patch(
        "/api/settings",
        json={"default_redirect_type": 302, "analytics_retention_days": 180},
        headers=user_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["default_redirect_type"] == 302
    assert upd.json()["analytics_retention_days"] == 180

    # Newly created URL inherits user's default redirect type
    url_res = client.post(
        "/api/urls",
        json={"long_url": "https://example.com/inherit-setting"},
        headers=user_headers,
    )
    assert url_res.status_code == 201
    assert url_res.json()["redirect_type"] == 302
