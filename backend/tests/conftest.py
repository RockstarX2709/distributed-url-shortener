import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool
from app.core.config import settings
from app.db import database
from app.main import app
from app.models.models import User, UserRole
from app.core.security import get_password_hash, create_access_token

test_engine = create_async_engine(
    "sqlite+aiosqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    echo=False
)

TestAsyncSessionLocal = async_sessionmaker(
    bind=test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
)

# Override database sessionmaker and get_db
database.AsyncSessionLocal = TestAsyncSessionLocal

async def override_get_db():
    async with TestAsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()

app.dependency_overrides[database.get_db] = override_get_db

@pytest.fixture(autouse=True)
async def setup_db():
    async with test_engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(database.Base.metadata.drop_all)

@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

@pytest.fixture
async def test_user():
    async with TestAsyncSessionLocal() as db:
        user = User(
            email="user@test.com",
            hashed_password=get_password_hash("password123"),
            role=UserRole.USER,
            is_active=True
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return user

@pytest.fixture
def user_token(test_user):
    return create_access_token(subject=test_user.id, role=test_user.role.value)

@pytest.fixture
async def test_admin():
    async with TestAsyncSessionLocal() as db:
        admin = User(
            email="admin@test.com",
            hashed_password=get_password_hash("adminpass123"),
            role=UserRole.ADMIN,
            is_active=True
        )
        db.add(admin)
        await db.commit()
        await db.refresh(admin)
        return admin

@pytest.fixture
def admin_token(test_admin):
    return create_access_token(subject=test_admin.id, role=test_admin.role.value)
