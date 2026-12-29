import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

# Configure isolated test environment BEFORE importing app modules
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault(
    "DATABASE_URL",
    os.getenv("TEST_DATABASE_URL", "postgresql://rohith@localhost:5432/url_shortener_test"),
)
os.environ.setdefault("REDIS_URL", os.getenv("TEST_REDIS_URL", "redis://localhost:6379/15"))
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
os.environ.setdefault("ADMIN_SEED_ENABLED", "true")

from app import models  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.main import app, seed_admin_user  # noqa: E402
from app.middleware.rate_limit import reset_fallback_rate_limiter  # noqa: E402
from app.services.cache import cache  # noqa: E402
from app.services.metrics import metrics  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(
                text("CREATE SEQUENCE IF NOT EXISTS short_code_id_seq START WITH 1000000 INCREMENT BY 1")
            )
    models.Base.metadata.drop_all(bind=engine)
    models.Base.metadata.create_all(bind=engine)
    yield
    models.Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def clean_state():
    # Clean database tables
    db = SessionLocal()
    try:
        for table in reversed(models.Base.metadata.sorted_tables):
            db.execute(table.delete())
        db.commit()
    finally:
        db.close()

    seed_admin_user()

    # Clean Redis test DB
    cache.force_reconnect()
    r = cache.get_client()
    if r is not None:
        try:
            r.flushdb()
        except Exception:
            pass

    metrics.reset()
    reset_fallback_rate_limiter()
    get_settings.cache_clear()
    yield


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def register_and_login(client: TestClient, username: str, email: str, password: str = "StrongPass123!"):
    reg = client.post(
        "/api/auth/register",
        json={"username": username, "email": email, "password": password},
    )
    assert reg.status_code == 201, reg.text
    login = client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def user_headers(client: TestClient):
    return register_and_login(client, "alice_dev", "alice@example.com")


@pytest.fixture()
def other_user_headers(client: TestClient):
    return register_and_login(client, "bob_dev", "bob@example.com")


@pytest.fixture()
def admin_headers(client: TestClient):
    settings = get_settings()
    login = client.post(
        "/api/auth/login",
        json={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}
