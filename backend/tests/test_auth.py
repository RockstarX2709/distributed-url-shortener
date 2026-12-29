def test_register_login_and_me(client):
    reg = client.post(
        "/api/auth/register",
        json={"username": "tester1", "email": "Tester1@Example.com", "password": "Password123!"},
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["username"] == "tester1"
    assert data["email"] == "tester1@example.com"
    assert data["role"] == "user"
    assert "hashed_password" not in data

    # Duplicate username -> 409
    dup_user = client.post(
        "/api/auth/register",
        json={"username": "tester1", "email": "other@example.com", "password": "Password123!"},
    )
    assert dup_user.status_code == 409

    # Duplicate email (case-insensitive) -> 409
    dup_email = client.post(
        "/api/auth/register",
        json={"username": "tester2", "email": "tester1@example.com", "password": "Password123!"},
    )
    assert dup_email.status_code == 409

    # Login by username
    login_res = client.post(
        "/api/auth/login",
        json={"username": "tester1", "password": "Password123!"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]

    # Login by email
    login_email = client.post(
        "/api/auth/login",
        json={"username": "tester1@example.com", "password": "Password123!"},
    )
    assert login_email.status_code == 200

    # /api/auth/me
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "tester1"


def test_login_invalid_credentials_and_bad_jwt(client):
    bad_login = client.post(
        "/api/auth/login",
        json={"username": "nonexistent", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    bad_token = client.get(
        "/api/auth/me",
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert bad_token.status_code == 401
