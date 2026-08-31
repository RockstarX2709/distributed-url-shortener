import pytest
from datetime import datetime, timedelta
from app.models.models import UserRole

@pytest.mark.asyncio
async def test_auth_register_and_login(client):
    # 1. Register User
    reg_resp = await client.post(
        "/api/v1/auth/register",
        json={"email": "newuser@test.com", "password": "securepassword123"}
    )
    assert reg_resp.status_code == 201
    data = reg_resp.json()
    assert "access_token" in data
    assert data["user"]["email"] == "newuser@test.com"
    assert data["user"]["role"] == "USER"

    # 2. Login User
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "newuser@test.com", "password": "securepassword123"}
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    # 3. Get Current User Profile
    me_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "newuser@test.com"

@pytest.mark.asyncio
async def test_shorten_url_auto_code(client, user_token):
    resp = await client.post(
        "/api/v1/urls",
        json={"url": "https://fastapi.tiangolo.com/"},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert resp.status_code == 201
    data = resp.json()
    assert len(data["short_code"]) == 7
    assert data["original_url"] == "https://fastapi.tiangolo.com/"
    assert data["click_count"] == 0

@pytest.mark.asyncio
async def test_custom_alias_and_conflict(client, user_token):
    # 1. Create with custom alias
    resp1 = await client.post(
        "/api/v1/urls",
        json={"url": "https://python.org", "custom_alias": "python-docs"},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert resp1.status_code == 201
    assert resp1.json()["short_code"] == "python-docs"

    # 2. Duplicate alias conflict
    resp2 = await client.post(
        "/api/v1/urls",
        json={"url": "https://docs.python.org", "custom_alias": "python-docs"},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert resp2.status_code == 409

    # 3. Reserved alias rejection
    resp3 = await client.post(
        "/api/v1/urls",
        json={"url": "https://google.com", "custom_alias": "api"},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert resp3.status_code == 400

@pytest.mark.asyncio
async def test_redirect_and_analytics(client, user_token):
    # 1. Shorten URL
    resp = await client.post(
        "/api/v1/urls",
        json={"url": "https://github.com/fastapi/fastapi", "custom_alias": "gh-fastapi"},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert resp.status_code == 201

    # 2. Perform Redirect
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": "https://twitter.com/devnews"
    }
    red_resp = await client.get("/gh-fastapi", headers=headers, follow_redirects=False)
    assert red_resp.status_code == 307
    assert red_resp.headers["location"] == "https://github.com/fastapi/fastapi"

    # 3. Fetch Analytics
    analytics_resp = await client.get("/api/v1/urls/gh-fastapi/analytics")
    assert analytics_resp.status_code == 200
    analytics = analytics_resp.json()
    assert analytics["short_code"] == "gh-fastapi"
    assert analytics["total_clicks"] >= 1
    assert len(analytics["timeseries"]) > 0

@pytest.mark.asyncio
async def test_link_expiration(client, user_token):
    # Create expired link
    past_time = (datetime.utcnow() - timedelta(hours=1)).isoformat()
    resp = await client.post(
        "/api/v1/urls",
        json={"url": "https://expired.example.com", "custom_alias": "expired-link", "expires_at": past_time},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert resp.status_code == 201

    # Redirect should return 410 Gone
    red_resp = await client.get("/expired-link", follow_redirects=False)
    assert red_resp.status_code == 410

@pytest.mark.asyncio
async def test_admin_rbac_and_stats(client, user_token, admin_token):
    # 1. Standard user cannot access admin stats
    user_admin_resp = await client.get(
        "/api/v1/admin/stats",
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert user_admin_resp.status_code == 403

    # 2. Admin can access admin stats
    admin_resp = await client.get(
        "/api/v1/admin/stats",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert admin_resp.status_code == 200
    stats = admin_resp.json()
    assert "total_users" in stats
    assert "total_urls" in stats

    # 3. Admin can list and revoke URLs
    create_resp = await client.post(
        "/api/v1/urls",
        json={"url": "https://malicious.example.com", "custom_alias": "bad-link"},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert create_resp.status_code == 201

    revoke_resp = await client.delete(
        "/api/v1/admin/urls/bad-link",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert revoke_resp.status_code == 204

    # Verify link is deleted
    get_resp = await client.get("/api/v1/urls/bad-link")
    assert get_resp.status_code == 404
